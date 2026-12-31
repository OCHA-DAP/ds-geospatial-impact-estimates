"""What is in a provider's file: its layers, its columns, and what kind of file it is.

``read_file`` opens a local file that ``hdx.download`` has already verified, and returns one
``Layer`` per layer. A layer carries facts only: nothing here decides what a column means. A file
that cannot be read at all raises ``UnreadableFile`` with a reason written for the provider.
``frames`` opens a file the same way and returns its rows instead, in degrees, for the generic
step: so it refuses exactly what ``read_file`` refuses.

The kind of a layer follows fixed rules (``kind_of``). The rule that tells grid cells from
buildings is the share of shapes whose area is within 5% of the median area: on the files
inspected on 2026-12-07 that share was 0.91 to 1.00 for grid cells and 0.04 to 0.06 for buildings
and districts.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import zipfile
import zlib
import zoneinfo
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import BinaryIO

import geopandas as gpd
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pyogrio
import shapely
from pyproj import CRS
from pyproj.exceptions import CRSError
from shapely.errors import GEOSException

from gie.delivery import hdx
from gie.delivery.text import value_text

KINDS = ("building_polygons", "points", "cells", "areas", "table", "raster", "other")
BUILDING_MAX_M2 = 3000.0  # a median shape below this is building-sized
FEW_SHAPES = 50  # at most this many large shapes is "a few large areas"
CELL_TOLERANCE = 0.05  # a shape within 5% of the median area counts as "the same size"
CELL_SHARE = 0.8  # cells when at least this share of the shapes is the same size
CELL_MIN_ROWS = 20
FEW_VALUES = 12  # a column with at most this many distinct values lists them
MAX_VALUE_CHARS = 200  # ...and only when each of them is at most this long
ID_LIKE = re.compile(
    r"^([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{32})$", re.I
)

# The formats read as shapes: the extension, and the one GDAL driver that may read it. GDAL picks
# a driver from a file's CONTENT, not from its name, and some drivers read other files or other
# machines (a "virtual" file is a pointer to data elsewhere). So a file is handed to GDAL only
# when its first bytes are what its extension promises (`starts_like`), and what GDAL then says
# it read it with has to be the driver named here. A format whose first bytes cannot tell it
# from a pointer file (KML is XML, like the pointer) is not read.
DRIVER = {
    ".gpkg": "GPKG",
    ".geojson": "GeoJSON",
    ".json": "GeoJSON",
    ".shp": "ESRI Shapefile",
    ".fgb": "FlatGeobuf",
}
VECTOR = set(DRIVER)
ALLOWED_DRIVERS = frozenset(DRIVER.values())
FIRST_BYTES = 65536  # how much of a file is looked at before GDAL is given it
GEOJSON_TYPE = re.compile(
    rb'"type"\s*:\s*"(FeatureCollection|Feature|GeometryCollection|Point|MultiPoint|LineString'
    rb'|MultiLineString|Polygon|MultiPolygon)"'
)
TABLE = {".csv"}
RASTER = {".tif", ".tiff"}
SEPARATORS = (",", ";", "\t", "|")
# Parquet is read with pyarrow and never by GDAL (GDAL here has no Parquet driver). A Parquet
# file starts and ends with PAR1; one whose footer is encrypted ends with PARE instead.
PARQUET = {".parquet"}
PARQUET_MAGIC = b"PAR1"
# A few kilobytes of Parquet can unpack to gigabytes, and its footer states encoded sizes only,
# so the rows are decoded a batch at a time and refused once they pass this many bytes.
MAX_DECODED_BYTES = hdx.MAX_BYTES
PARQUET_BATCH_ROWS = 8192
# GeoParquet's "geo" metadata is checked here before anything uses it. A coordinate system in
# it is nested about 8 deep.
GEO_MAX_BYTES = 2**20
GEO_MAX_DEPTH = 32
DAMAGED = "could not be read: the Parquet file is damaged or incomplete"
UNSUPPORTED = (
    "could not be read: it uses a Parquet feature this reader does not have, such as a "
    "compression method"
)
NOT_ITS_TYPE = (
    "could not be read: a column holds values that do not fit its type, such as text that is "
    "not valid UTF-8 or a time of day past 24 hours"
)
OUT_OF_RANGE = (
    "could not be read: a column holds a value that cannot be converted, such as a date after "
    "the year 9999"
)
NESTED = "its GeoParquet metadata is nested too deeply"
# A shapefile is several files; GDAL reads these beside the .shp. The size guard on zip members
# covers what gets parsed (vector, table, Parquet, these). An image is only recognised by its
# first bytes, and a legitimate one is often larger than the guard once unpacked.
SHAPEFILE_PARTS = {".shx", ".dbf", ".prj", ".cpg", ".qix", ".sbn", ".sbx"}
TIFF_FIRST_BYTES = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")  # TIFF and BigTIFF
# What a zip can raise when one member cannot be unpacked: a password, a compression method
# Python does not read, a failed checksum, damaged or missing compressed bytes.
ZIP_MEMBER_ERRORS = (RuntimeError, NotImplementedError, zipfile.BadZipFile, zlib.error, EOFError)
LONGITUDE = re.compile(r"^(lon|lng|long|longitude|x|centroid_x|lon_.*|.*_lon)$", re.I)
LATITUDE = re.compile(r"^(lat|latitude|y|centroid_y|lat_.*|.*_lat)$", re.I)
DEGREES = "EPSG:4326 (taken from the longitude and latitude columns)"

_PYOGRIO_ERRORS = (
    pyogrio.errors.DataSourceError,
    pyogrio.errors.DataLayerError,
    pyogrio.errors.FeatureError,
    pyogrio.errors.FieldError,
    pyogrio.errors.GeometryError,
    pyogrio.errors.CRSError,
)


class UnreadableFile(ValueError):
    """The file cannot be read. The message is written for the provider."""


@dataclass(frozen=True)
class Column:
    name: str
    dtype: str
    missing: int
    distinct: int
    values: dict[str, int] | None  # value (as text) -> rows, when distinct <= FEW_VALUES
    range: tuple[float, float] | None  # numeric columns with more distinct values
    unique: bool  # no missing value and no repeat
    id_like_share: float  # share of the values shaped like a reference-building id


@dataclass(frozen=True)
class Layer:
    name: str
    driver: str
    crs: str | None
    rows: int
    extent: tuple[float, float, float, float] | None  # west, south, east, north, in degrees
    geometry: dict[str, int]  # shape type -> rows; {} for a table
    columns: tuple[Column, ...]
    kind: str  # one of KINDS
    kind_rule: str
    shapes: dict[str, float | int]  # counts of missing, empty, invalid and duplicate shapes; sizes


@dataclass(frozen=True)
class Frame:
    """The rows of one layer, named as its ``Layer`` is. Shapes are in EPSG:4326: a vector
    layer's own, or points from the longitude and latitude columns the facts use, with no shape
    where a row has no coordinates. A table without coordinates is a plain DataFrame; a raster,
    which is only recognised, has no frame."""

    name: str
    driver: str
    frame: pd.DataFrame | None
    member: str | None = None  # the zip member the layer came from; None outside a zip


@dataclass(frozen=True)
class Member:
    """A layer and where in the file it sits: ``member`` is the path of the zip member it came
    from, and None when the file is not a zip. Two members of one zip can hold layers of the
    same name, so a layer is told apart by both."""

    member: str | None
    layer: Layer


# A layer's facts, with what makes its rows on demand: ``read_file`` never pays for the rows.
_Pair = tuple[Layer, Callable[[], "pd.DataFrame | None"]]


def drivers_to_skip() -> list[str]:
    """Every vector driver GDAL has here, except the few this reader uses. The command line gives
    this list to the reading process as GDAL_SKIP, so that there a file's content cannot choose
    any other driver at all."""
    return sorted(set(pyogrio.list_drivers()) - ALLOWED_DRIVERS)


def starts_like(suffix: str, head: bytes) -> bool:
    """True when a file's first bytes are what its extension promises."""
    if suffix == ".gpkg":
        return head.startswith(b"SQLite format 3\x00")
    if suffix == ".shp":
        return head[:4] == b"\x00\x00\x27\x0a"
    if suffix == ".fgb":
        return head[:3] == b"fgb" and head[4:7] == b"fgb"
    if suffix in (".geojson", ".json"):
        text = head.removeprefix(b"\xef\xbb\xbf").lstrip()
        is_geojson = text.startswith(b"{") and GEOJSON_TYPE.search(head) is not None
        return is_geojson and b"gdal_streamed_alg" not in head
    return False


def profile(table: pd.DataFrame) -> tuple[Column, ...]:
    """One ``Column`` per column: what a form needs to offer it as a choice."""
    columns = []
    for name in table.columns:
        series = table[name]
        present = series[~series.isna()]
        numeric = pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)
        as_text = present.map(value_text)
        counts = as_text.value_counts()
        distinct = int(counts.size)
        few = distinct <= FEW_VALUES
        listed = few and all(len(str(k)) <= MAX_VALUE_CHARS for k in counts.index)
        columns.append(
            Column(
                name=str(name),
                dtype=str(series.dtype),
                missing=int(len(series) - len(present)),
                distinct=distinct,
                values={str(k): int(v) for k, v in counts.items()} if listed else None,
                range=_range(present) if numeric and not few else None,
                unique=len(series) > 0 and len(present) == len(series) and distinct == len(series),
                id_like_share=0.0
                if numeric or distinct == 0
                else float(as_text.astype(str).str.match(ID_LIKE).mean()),
            )
        )
    return tuple(columns)


def _range(numbers: pd.Series) -> tuple[float, float] | None:
    """The smallest and largest finite value. Infinity is not a number a threshold can be set
    against, and it cannot be stored in JSON."""
    finite = numbers[np.isfinite(numbers.astype("float64"))]
    return (float(finite.min()), float(finite.max())) if len(finite) else None


def kind_of(shape_types: set[str], rows: int, areas_m2: np.ndarray | None) -> tuple[str, str]:
    """(kind, the rule that gave it) for a layer whose usable shapes have these types, this
    count and, for polygons, these areas."""
    if not shape_types:
        return "table", "no shapes"
    if shape_types <= {"Point", "MultiPoint"}:
        return "points", "every shape is a point"
    if shape_types <= {"Polygon", "MultiPolygon"} and areas_m2 is not None and areas_m2.size:
        median = float(np.median(areas_m2))
        same = float(np.mean(np.abs(areas_m2 - median) <= CELL_TOLERANCE * median))
        if rows <= FEW_SHAPES and median >= BUILDING_MAX_M2:
            return (
                "areas",
                f"{rows} large shape(s), median {median:,.0f} m2: an area, not buildings",
            )
        if rows >= CELL_MIN_ROWS and same >= CELL_SHARE:
            return "cells", f"{same:.0%} of the shapes are one size (median {median:,.0f} m2)"
        if median < BUILDING_MAX_M2:
            return "building_polygons", f"building-sized polygons (median {median:,.0f} m2)"
        return "areas", f"large polygons (median {median:,.0f} m2): blocks or districts"
    names = ", ".join(sorted(shape_types))
    if shape_types & {"Point", "MultiPoint", "Polygon", "MultiPolygon"}:
        return "other", f"a mix of shapes: {names}"
    return "other", f"{names} shapes, which are neither points nor outlines of buildings"


def _lonlat(table: pd.DataFrame) -> tuple[str, str] | None:
    """The longitude and the latitude column that make a table points: exactly one of each, in
    degrees, and at least one row with both."""

    def degrees(pattern: re.Pattern, limit: float) -> list[str]:
        return [
            str(c)
            for c in table.columns
            if pattern.match(str(c))
            and pd.api.types.is_numeric_dtype(table[c])
            and table[c].dropna().between(-limit, limit).all()
        ]

    lon, lat = degrees(LONGITUDE, 180.0), degrees(LATITUDE, 90.0)
    if len(lon) == 1 and len(lat) == 1 and len(table[[lon[0], lat[0]]].dropna()):
        return lon[0], lat[0]
    return None


def _table_layer(table: pd.DataFrame, name: str, driver: str) -> Layer:
    """A layer with no shapes. One longitude and one latitude column make it points."""
    if len(table) == 0:
        raise UnreadableFile("the file holds no rows")
    columns = profile(table)
    found = _lonlat(table)
    if found:
        lon, lat = found
        both = table[[lon, lat]].dropna()
        extent = (
            float(both[lon].min()),
            float(both[lat].min()),
            float(both[lon].max()),
            float(both[lat].max()),
        )
        rule = f"points from the columns {lon} and {lat}, taken as degrees"
        shapes = {"missing": int(len(table) - len(both))}
        return Layer(
            name,
            driver,
            DEGREES,
            len(table),
            extent,
            {"Point": len(both)},
            columns,
            "points",
            rule,
            shapes,
        )
    return Layer(
        name,
        driver,
        None,
        len(table),
        None,
        {},
        columns,
        "table",
        "no shapes and no coordinates",
        {},
    )


def _vector_layer(table: pd.DataFrame, name: str, driver: str) -> Layer:
    if len(table) == 0:  # an empty layer; the file is refused only when every layer is empty
        return Layer(name, driver, None, 0, None, {}, (), "table", "an empty layer", {})
    if not isinstance(table, gpd.GeoDataFrame):
        return _table_layer(table, name, driver)
    shapes = table.geometry
    attributes = pd.DataFrame(table.drop(columns=shapes.name))
    missing = shapes.isna()
    empty = ~missing & shapes.is_empty
    present = shapes[~(missing | empty)]
    if present.empty:  # rows without a single shape: a table
        return _table_layer(attributes, name, driver)
    if table.crs is None:
        raise UnreadableFile(
            "the file states no coordinate system, so its shapes cannot be placed on a map"
        )
    valid = present.is_valid
    usable = present[valid]
    if usable.empty:
        raise UnreadableFile("none of the file's shapes is valid")
    bounds = [float(v) for v in usable.to_crs(4326).total_bounds]
    fits = all(np.isfinite(bounds)) and -180 <= bounds[0] <= bounds[2] <= 180
    if not (fits and -90 <= bounds[1] <= bounds[3] <= 90):
        raise UnreadableFile(
            f"the coordinates do not fit the coordinate system the file states "
            f"({table.crs.to_string()}): the file may be in another one"
        )
    types = {str(k): int(v) for k, v in present.geom_type.value_counts().items()}
    counts: dict[str, float | int] = {
        "missing": int(missing.sum()),
        "empty": int(empty.sum()),
        "invalid": int((~valid).sum()),
        "duplicate": int(usable.to_wkb().duplicated().sum()),
    }
    areas = None
    if set(types) <= {"Polygon", "MultiPolygon"}:
        areas = usable.to_crs(usable.estimate_utm_crs()).area.to_numpy()
        median = float(np.median(areas))
        counts["median_m2"] = round(median, 1)
        counts["same_size_share"] = round(
            float(np.mean(np.abs(areas - median) <= CELL_TOLERANCE * median)), 4
        )
    kind, rule = kind_of(set(types), len(usable), areas)
    west, south, east, north = bounds
    return Layer(
        name=name,
        driver=driver,
        crs=table.crs.to_string(),
        rows=len(table),
        extent=(round(west, 6), round(south, 6), round(east, 6), round(north, 6)),
        geometry=types,
        columns=profile(attributes),
        kind=kind,
        kind_rule=rule,
        shapes=counts,
    )


def _table_frame(table: pd.DataFrame) -> pd.DataFrame:
    """The rows of a table, as ``_table_layer`` describes them: points from the longitude and
    latitude columns when it found them (no shape where a row lacks either), else the table."""
    found = _lonlat(table)
    if not found:
        return table
    lon, lat = found
    both = (table[lon].notna() & table[lat].notna()).to_numpy()
    xy = shapely.points(table[lon].to_numpy("float64"), table[lat].to_numpy("float64"))
    shapes = gpd.GeoSeries(np.where(both, xy, None), index=table.index, crs="EPSG:4326")
    return gpd.GeoDataFrame(table, geometry=shapes)


def _vector_frame(table: pd.DataFrame) -> pd.DataFrame:
    """The rows of a vector layer, as ``_vector_layer`` describes them, with shapes in degrees.
    It is only called after that layer's facts were taken, so its refusals have run."""
    if len(table) == 0:
        return table
    if not isinstance(table, gpd.GeoDataFrame):
        return _table_frame(table)
    shapes = table.geometry
    if (shapes.isna() | shapes.is_empty).all():
        return _table_frame(pd.DataFrame(table.drop(columns=shapes.name)))
    return table.to_crs(4326)


def _vector_pair(table: pd.DataFrame, name: str, driver: str) -> _Pair:
    return _vector_layer(table, name, driver), lambda: _vector_frame(table)


def _table_pair(table: pd.DataFrame, name: str, driver: str) -> _Pair:
    return _table_layer(table, name, driver), lambda: _table_frame(table)


def _read_vector(source: str, name: str, head: bytes) -> tuple[_Pair, ...]:
    """Every layer of a vector file. ``source`` is a path GDAL understands, ``name`` the file's
    own name and ``head`` its first bytes."""
    suffix = PurePosixPath(name).suffix.lower()
    if not starts_like(suffix, head):
        raise UnreadableFile(f"{name} is named {suffix} and does not start like such a file")
    try:
        names = [str(row[0]) for row in pyogrio.list_layers(source)]
        if not names:
            raise UnreadableFile("the file holds no layer")
        out = []
        for layer in names:
            driver = str(pyogrio.read_info(source, layer=layer)["driver"])
            if driver != DRIVER[suffix]:
                raise UnreadableFile(f"{name} reads as {driver}, not as {DRIVER[suffix]}")
            out.append(_vector_pair(pyogrio.read_dataframe(source, layer=layer), layer, driver))
    except _PYOGRIO_ERRORS as e:
        raise UnreadableFile(f"could not be read: {e}") from e
    if not any(layer.rows for layer, _ in out):
        raise UnreadableFile("the file holds no rows")
    return tuple(out)


def _read_table(data: bytes, name: str) -> tuple[_Pair, ...]:
    """A table from the bytes of a CSV. The separator is the one of ``SEPARATORS`` that the
    first line holds most often."""
    first_line = data[:FIRST_BYTES].split(b"\n", 1)[0].decode("utf-8", errors="replace")
    separator = max(SEPARATORS, key=first_line.count)
    try:
        table = pd.read_csv(io.BytesIO(data), sep=separator, low_memory=False)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as e:
        raise UnreadableFile(f"could not be read as a table: {e}") from e
    return (_table_pair(table, name, "CSV"),)


def _as_a_csv_gives_them(table: pd.DataFrame) -> pd.DataFrame:
    """Parquet columns as a CSV's would be: a category column becomes its values (pandas would
    list categories that no row has), and decimals become numbers (so a score can take a
    threshold). ``profile`` lists every other type a CSV never has (bytes, lists, records,
    times with a time zone) as text."""
    for name in table.columns:
        series = table[name]
        if isinstance(series.dtype, pd.CategoricalDtype):
            table[name] = np.asarray(series)
        elif series.dtype == object and pd.api.types.infer_dtype(series, skipna=True) == "decimal":
            table[name] = series.astype("float64")
    return table


def _refuse_shapes_without_metadata(table: pd.DataFrame) -> None:
    """A plain Parquet file whose column of bytes holds shapes (WKB) states no coordinate system,
    so its shapes cannot be placed. Say that, rather than call the file a table."""
    for name in table.columns:
        if table[name].dtype != object:
            continue
        values = table[name].dropna()
        if not len(values) or pd.api.types.infer_dtype(values, skipna=True) != "bytes":
            continue
        sample = shapely.from_wkb(values.head(5).to_numpy(), on_invalid="ignore")
        if all(shape is not None for shape in sample):
            raise UnreadableFile(
                f"the column {name} holds shapes, but the file has no GeoParquet 'geo' metadata, "
                "so it states no coordinate system and its shapes cannot be placed on a map. "
                "Save it as GeoParquet or as a GeoPackage"
            )


@contextlib.contextmanager
def _decoding():
    """A failure pyarrow reports about the file's own bytes becomes a refusal, with a plain
    reason. A failure of this machine is raised: an OSError that carries an errno (the disk, not
    the file; the file is handed to pyarrow as a Python file, so the errno survives) or running
    out of memory, which is not caught at all."""
    try:
        yield
    except OSError as e:
        if e.errno is not None:
            raise
        raise UnreadableFile(DAMAGED) from e
    except pa.ArrowNotImplementedError as e:
        raise UnreadableFile(UNSUPPORTED) from e
    except (pa.ArrowInvalid, pa.ArrowTypeError) as e:
        raise UnreadableFile(DAMAGED) from e


def _forget_pandas_extension_types() -> None:
    """pandas registers two Arrow extension types, period and interval, that rebuild themselves
    from metadata in the file, and a provider's metadata can crash them. Without them, such a
    column reads as the values stored in it."""
    import pandas.core.arrays.arrow.extension_types  # noqa: F401  (registers them, once)

    for name in ("pandas.period", "pandas.interval"):
        with contextlib.suppress(KeyError):  # forgotten already
            pa.unregister_extension_type(name)


def _depth(value: object) -> int:
    """How deeply a parsed JSON value nests, counted without recursion."""
    deepest, stack = 0, [(value, 1)]
    while stack:
        item, depth = stack.pop()
        deepest = max(deepest, depth)
        if isinstance(item, dict):
            stack += [(v, depth + 1) for v in item.values()]
        elif isinstance(item, list):
            stack += [(v, depth + 1) for v in item]
    return deepest


def _geo(schema: pa.Schema) -> tuple[str, CRS]:
    """The column that holds the shapes and their coordinate system, from GeoParquet's "geo"
    metadata. It is checked here because geopandas trusts it. Only WKB shapes are read."""
    raw = schema.metadata[b"geo"]
    if len(raw) > GEO_MAX_BYTES:
        raise UnreadableFile(f"its GeoParquet metadata is larger than {GEO_MAX_BYTES:,} bytes")
    try:
        geo = json.loads(raw)
    except RecursionError as e:
        raise UnreadableFile(NESTED) from e
    except ValueError as e:  # not JSON, or not UTF-8
        raise UnreadableFile("its GeoParquet metadata is not valid JSON") from e
    if _depth(geo) > GEO_MAX_DEPTH:
        raise UnreadableFile(NESTED)
    if not isinstance(geo, dict):
        raise UnreadableFile("its GeoParquet metadata is not a JSON object")
    column = geo.get("primary_column")
    if not isinstance(column, str) or column not in schema.names:
        raise UnreadableFile(
            "its GeoParquet metadata does not name a column of the file as the one with the shapes"
        )
    about = geo.get("columns")
    about = about.get(column) if isinstance(about, dict) else None
    if not isinstance(about, dict):
        raise UnreadableFile(f"its GeoParquet metadata does not describe the column {column}")
    encoding = about.get("encoding")
    if not (isinstance(encoding, str) and encoding.upper() == "WKB"):
        raise UnreadableFile(
            f"the shapes are stored in the encoding {str(encoding)[:40]!r}, which this reader "
            "does not read yet: store them as WKB, GeoParquet's usual encoding"
        )
    stored = schema.field(column).type
    if not (
        pa.types.is_binary(stored)
        or pa.types.is_large_binary(stored)
        or pa.types.is_binary_view(stored)
    ):
        raise UnreadableFile(
            f"the column {column} is said to hold shapes as WKB, but it holds {stored} values"
        )
    if "crs" not in about:  # GeoParquet: no "crs" means longitude and latitude in degrees
        return column, CRS.from_user_input("OGC:CRS84")
    if about["crs"] is None:
        raise UnreadableFile(
            "the file states no coordinate system, so its shapes cannot be placed on a map"
        )
    try:
        return column, CRS.from_user_input(about["crs"])
    except CRSError as e:
        raise UnreadableFile("the coordinate system the file states cannot be understood") from e


def _decoded(file: pq.ParquetFile, max_decoded_bytes: int) -> pa.Table:
    """The file's rows, decoded a batch at a time and refused as soon as they pass the budget."""
    batches, total = [], 0
    for batch in file.iter_batches(batch_size=PARQUET_BATCH_ROWS):
        total += batch.get_total_buffer_size()
        if total > max_decoded_bytes:
            raise UnreadableFile(
                f"the file unpacks to more than {max_decoded_bytes / 2**20:,.0f} MB of data"
            )
        batches.append(batch)
    return pa.Table.from_batches(batches) if batches else file.schema_arrow.empty_table()


def _frame(table: pa.Table) -> pd.DataFrame:
    """The table in pandas. The file's "pandas" metadata is the provider's, and pandas trusts
    it, so it is never applied."""
    try:
        table.validate(full=True)
    except pa.ArrowInvalid as e:
        raise UnreadableFile(NOT_ITS_TYPE) from e
    try:
        return table.to_pandas(ignore_metadata=True)
    except zoneinfo.ZoneInfoNotFoundError as e:
        if not zoneinfo.available_timezones():  # no time-zone database here: this machine's fault
            raise
        raise UnreadableFile(
            "could not be read: a column states a time zone that does not exist"
        ) from e
    except ValueError as e:  # Python's dates and times stop at the year 9999
        raise UnreadableFile(OUT_OF_RANGE) from e


def _read_parquet(handle: BinaryIO, name: str, max_decoded_bytes: int) -> tuple[_Pair, ...]:
    """A Parquet file, read with pyarrow from an open file. With GeoParquet's "geo" metadata its
    shapes take the path every vector layer takes; without it, the file is a table, read like a
    CSV. The rows are decoded only after the footer and the metadata have been checked."""
    head = handle.read(4)
    size = handle.seek(0, io.SEEK_END)
    handle.seek(max(size - 4, 0))
    tail = handle.read(4)
    handle.seek(0)
    if not head.startswith(PARQUET_MAGIC):
        raise UnreadableFile(f"{name} is named .parquet and does not start like such a file")
    if tail.endswith(b"PARE"):
        raise UnreadableFile(
            f"{name} is an encrypted Parquet file: it cannot be read without its key"
        )
    if not tail.endswith(PARQUET_MAGIC):
        raise UnreadableFile(
            f"{name} is named .parquet and does not end like such a file: it may be cut short"
        )
    _forget_pandas_extension_types()
    with _decoding():
        file = pq.ParquetFile(handle)
        schema = file.schema_arrow
    repeated = [n for n, count in Counter(schema.names).items() if count > 1]
    if repeated:
        raise UnreadableFile(f"more than one column is named {', '.join(repeated)}")
    geo = _geo(schema) if b"geo" in (schema.metadata or {}) else None
    with _decoding():
        table = _decoded(file, max_decoded_bytes)
    frame = _as_a_csv_gives_them(_frame(table))
    if geo is None:
        _refuse_shapes_without_metadata(frame)
        return (_table_pair(frame, name, "Parquet"),)
    column, crs = geo
    try:
        shapes = shapely.from_wkb(frame.pop(column).to_numpy())
    except GEOSException as e:
        raise UnreadableFile(
            f"the column {column} is said to hold shapes as WKB, and some are not WKB"
        ) from e
    shapes = gpd.GeoSeries(shapes, index=frame.index, crs=crs, name=column)
    pair = _vector_pair(
        gpd.GeoDataFrame(frame, geometry=shapes), PurePosixPath(name).stem, "Parquet"
    )
    if not pair[0].rows:
        raise UnreadableFile("the file holds no rows")
    return (pair,)


def _raster(first_bytes: bytes, name: str) -> tuple[_Pair, ...]:
    if first_bytes[:4] not in TIFF_FIRST_BYTES:
        raise UnreadableFile(f"{name} is named as a TIFF image and does not start like one")
    rule = "a TIFF image, by its first bytes"
    return ((Layer(name, "GTiff", None, 0, None, {}, (), "raster", rule, {}), lambda: None),)


def _is_mac_extra(member: str) -> bool:
    """What Finder adds to a zip beside the real files: a "._" twin of each, under __MACOSX."""
    path = PurePosixPath(member)
    return "__MACOSX" in path.parts or path.name.startswith("._")


def _zip_parts(
    path: Path, max_member_bytes: int, max_decoded_bytes: int
) -> tuple[tuple[str, tuple[_Pair, ...]], ...]:
    """The readable members of a zip, read in place: each member's path in the zip, with its
    layers. The zip is never unpacked."""
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise UnreadableFile(f"could not be read as a zip: {e}") from e
    with archive:
        members = [m for m in archive.infolist() if not m.is_dir()]
        for m in members:
            if (
                m.filename.startswith("/")
                or "\\" in m.filename
                or ".." in PurePosixPath(m.filename).parts
            ):
                raise UnreadableFile(f"the zip holds a member with an unsafe name: {m.filename!r}")
        members = [m for m in members if not _is_mac_extra(m.filename)]
        for m in members:
            suffix = PurePosixPath(m.filename).suffix.lower()
            parsed = suffix in VECTOR | TABLE | PARQUET | SHAPEFILE_PARTS
            if parsed and m.file_size > max_member_bytes:
                raise UnreadableFile(
                    f"the zip holds a member larger than the {max_member_bytes} bytes "
                    "this reader takes"
                )
        suffixes = sorted({PurePosixPath(m.filename).suffix.lower() for m in members})
        parts: list[tuple[str, tuple[_Pair, ...]]] = []
        for m in members:
            name = PurePosixPath(m.filename).name
            suffix = PurePosixPath(m.filename).suffix.lower()
            if suffix not in VECTOR | TABLE | PARQUET | RASTER:
                continue
            whole = suffix in TABLE | PARQUET
            try:  # only the unpacking is guarded here; what the bytes hold is judged below
                with archive.open(m) as handle:
                    data = handle.read() if whole else handle.read(FIRST_BYTES)
            except ZIP_MEMBER_ERRORS as e:
                raise UnreadableFile(f"{name} could not be read from the zip: {e}") from e
            if suffix in VECTOR:
                pairs = _read_vector(f"/vsizip/{path}/{m.filename}", name, data)
            elif suffix in TABLE:
                pairs = _read_table(data, name)
            elif suffix in PARQUET:
                pairs = _read_parquet(io.BytesIO(data), name, max_decoded_bytes)
            else:
                pairs = _raster(data, name)
            parts.append((m.filename, pairs))
        if not parts:
            raise UnreadableFile(
                f"the zip holds nothing this reader can read ({', '.join(suffixes) or 'no files'})"
            )
        return tuple(parts)


def _read_zip(path: Path, max_member_bytes: int, max_decoded_bytes: int) -> tuple[_Pair, ...]:
    parts = _zip_parts(path, max_member_bytes, max_decoded_bytes)
    return tuple(pair for _, pairs in parts for pair in pairs)


def read_file(
    path: Path,
    *,
    max_member_bytes: int = hdx.MAX_BYTES,
    max_decoded_bytes: int = MAX_DECODED_BYTES,
) -> tuple[Layer, ...]:
    """The layers of a local file, by its extension. Zips are read in place."""
    return tuple(layer for layer, _ in _open(path, max_member_bytes, max_decoded_bytes))


def members(
    path: Path,
    *,
    max_member_bytes: int = hdx.MAX_BYTES,
    max_decoded_bytes: int = MAX_DECODED_BYTES,
) -> tuple[Member, ...]:
    """The layers of a local file, each with where in the file it sits. Opened and checked
    exactly as ``read_file`` opens and checks it, and in the same order."""
    if path.suffix.lower() == ".zip":
        parts = _zip_parts(path, max_member_bytes, max_decoded_bytes)
        return tuple(Member(member, layer) for member, pairs in parts for layer, _ in pairs)
    opened = _open(path, max_member_bytes, max_decoded_bytes)
    return tuple(Member(None, layer) for layer, _ in opened)


def frames(
    path: Path,
    *,
    max_member_bytes: int = hdx.MAX_BYTES,
    max_decoded_bytes: int = MAX_DECODED_BYTES,
) -> tuple[Frame, ...]:
    """The rows of each layer of a local file, opened and checked exactly as ``read_file`` opens
    and checks it."""
    if path.suffix.lower() == ".zip":
        parts = _zip_parts(path, max_member_bytes, max_decoded_bytes)
        return tuple(
            Frame(layer.name, layer.driver, rows(), member)
            for member, pairs in parts
            for layer, rows in pairs
        )
    return tuple(
        Frame(layer.name, layer.driver, rows())
        for layer, rows in _open(path, max_member_bytes, max_decoded_bytes)
    )


def _open(path: Path, max_member_bytes: int, max_decoded_bytes: int) -> tuple[_Pair, ...]:
    suffix = path.suffix.lower()
    if suffix == ".zip":
        return _read_zip(path, max_member_bytes, max_decoded_bytes)
    if suffix in VECTOR:
        with open(path, "rb") as handle:
            head = handle.read(FIRST_BYTES)
        return _read_vector(str(path), path.name, head)
    if suffix in TABLE:
        return _read_table(path.read_bytes(), path.name)
    if suffix in PARQUET:
        with open(path, "rb") as handle:
            return _read_parquet(handle, path.name, max_decoded_bytes)
    if suffix in RASTER:
        with open(path, "rb") as handle:
            return _raster(handle.read(4), path.name)
    raise UnreadableFile(f"no reader for {suffix or 'files without an extension'} files")
