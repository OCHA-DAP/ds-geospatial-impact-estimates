"""What is in a provider's file: its layers, its columns, and what kind of file it is.

``read_file`` opens a local file that ``hdx.download`` has already verified, and returns one
``Layer`` per layer. A layer carries facts only: nothing here decides what a column means. A file
that cannot be read at all raises ``UnreadableFile`` with a reason written for the provider.

The kind of a layer follows fixed rules (``kind_of``). The rule that tells grid cells from
buildings is the share of shapes whose area is within 5% of the median area: on the files
inspected on 2026-12-07 that share was 0.91 to 1.00 for grid cells and 0.04 to 0.06 for buildings
and districts.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio

from gie.delivery import hdx

KINDS = ("building_polygons", "points", "cells", "areas", "table", "raster", "other")
BUILDING_MAX_M2 = 3000.0  # a median shape below this is building-sized
FEW_SHAPES = 50  # at most this many large shapes is "a few large areas"
CELL_TOLERANCE = 0.05  # a shape within 5% of the median area counts as "the same size"
CELL_SHARE = 0.8  # cells when at least this share of the shapes is the same size
CELL_MIN_ROWS = 20
FEW_VALUES = 12  # a column with at most this many distinct values lists them
ID_LIKE = re.compile(
    r"^([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{32})$", re.I
)

VECTOR = {".gpkg", ".geojson", ".json", ".shp", ".fgb", ".parquet", ".kml"}
TABLE = {".csv"}
RASTER = {".tif", ".tiff"}
# A shapefile is several files; GDAL reads these beside the .shp. The size guard on zip members
# covers what gets parsed (vector, table, these). An image is only recognised by its first bytes,
# and a legitimate one is often larger than the guard once unpacked.
SHAPEFILE_PARTS = {".shx", ".dbf", ".prj", ".cpg", ".qix", ".sbn", ".sbx"}
TIFF_FIRST_BYTES = (b"II*\x00", b"MM\x00*")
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


def value_text(value: object) -> str:
    """The one way a column's value is written as text, here and wherever a provider's marked
    values are matched against rows. A whole number is written without a decimal point."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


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
        columns.append(
            Column(
                name=str(name),
                dtype=str(series.dtype),
                missing=int(len(series) - len(present)),
                distinct=distinct,
                values={str(k): int(v) for k, v in counts.items()} if few else None,
                range=(float(present.min()), float(present.max())) if numeric and not few else None,
                unique=len(series) > 0 and len(present) == len(series) and distinct == len(series),
                id_like_share=0.0
                if numeric or distinct == 0
                else float(as_text.astype(str).str.match(ID_LIKE).mean()),
            )
        )
    return tuple(columns)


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
    return "other", "a mix of shapes: " + ", ".join(sorted(shape_types))


def _table_layer(table: pd.DataFrame, name: str, driver: str) -> Layer:
    """A layer with no shapes. One longitude and one latitude column make it points."""
    if len(table) == 0:
        raise UnreadableFile("the file holds no rows")

    def degrees(pattern: re.Pattern, limit: float) -> list[str]:
        return [
            str(c)
            for c in table.columns
            if pattern.match(str(c))
            and pd.api.types.is_numeric_dtype(table[c])
            and table[c].dropna().between(-limit, limit).all()
        ]

    lon, lat = degrees(LONGITUDE, 180.0), degrees(LATITUDE, 90.0)
    columns = profile(table)
    if len(lon) == 1 and len(lat) == 1:
        both = table[[lon[0], lat[0]]].dropna()
        if len(both):
            extent = (
                float(both[lon[0]].min()),
                float(both[lat[0]].min()),
                float(both[lon[0]].max()),
                float(both[lat[0]].max()),
            )
            rule = f"points from the columns {lon[0]} and {lat[0]}, taken as degrees"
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
    if len(table) == 0:
        raise UnreadableFile("the file holds no rows")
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
    west, south, east, north = (float(v) for v in usable.to_crs(4326).total_bounds)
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


def _read_vector(source: str) -> tuple[Layer, ...]:
    """Every layer of a vector file. ``source`` is a path GDAL understands."""
    try:
        names = [str(row[0]) for row in pyogrio.list_layers(source)]
        if not names:
            raise UnreadableFile("the file holds no layer")
        out = []
        for name in names:
            driver = str(pyogrio.read_info(source, layer=name)["driver"])
            out.append(_vector_layer(pyogrio.read_dataframe(source, layer=name), name, driver))
        return tuple(out)
    except _PYOGRIO_ERRORS as e:
        raise UnreadableFile(f"could not be read: {e}") from e


def _read_table(source, name: str) -> tuple[Layer, ...]:
    try:
        table = pd.read_csv(source, low_memory=False)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as e:
        raise UnreadableFile(f"could not be read as a table: {e}") from e
    return (_table_layer(table, name, "CSV"),)


def _raster(first_bytes: bytes, name: str) -> tuple[Layer, ...]:
    if first_bytes[:4] not in TIFF_FIRST_BYTES:
        raise UnreadableFile(f"{name} is named as a TIFF image and does not start like one")
    rule = "a TIFF image, by its first bytes"
    return (Layer(name, "GTiff", None, 0, None, {}, (), "raster", rule, {}),)


def _read_zip(path: Path, max_member_bytes: int) -> tuple[Layer, ...]:
    """The readable members of a zip, read in place. The zip is never unpacked."""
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
            parsed = PurePosixPath(m.filename).suffix.lower() in VECTOR | TABLE | SHAPEFILE_PARTS
            if parsed and m.file_size > max_member_bytes:
                raise UnreadableFile(
                    f"the zip holds a member larger than the {max_member_bytes} bytes "
                    "this reader takes"
                )
        suffixes = sorted({PurePosixPath(m.filename).suffix.lower() for m in members})
        layers: list[Layer] = []
        for m in members:
            suffix = PurePosixPath(m.filename).suffix.lower()
            if suffix in VECTOR:
                layers += _read_vector(f"/vsizip/{path}/{m.filename}")
            elif suffix in TABLE:
                with archive.open(m) as handle:
                    layers += _read_table(handle, PurePosixPath(m.filename).name)
            elif suffix in RASTER:
                with archive.open(m) as handle:
                    layers += _raster(handle.read(4), PurePosixPath(m.filename).name)
        if not layers:
            raise UnreadableFile(
                f"the zip holds nothing this reader can read ({', '.join(suffixes) or 'no files'})"
            )
        return tuple(layers)


def read_file(path: Path, *, max_member_bytes: int = hdx.MAX_BYTES) -> tuple[Layer, ...]:
    """The layers of a local file, by its extension. Zips are read in place."""
    suffix = path.suffix.lower()
    if suffix == ".zip":
        return _read_zip(path, max_member_bytes)
    if suffix in VECTOR:
        return _read_vector(str(path))
    if suffix in TABLE:
        return _read_table(path, path.name)
    if suffix in RASTER:
        with open(path, "rb") as handle:
            return _raster(handle.read(4), path.name)
    raise UnreadableFile(f"no reader for {suffix or 'files without an extension'} files")
