"""Builders for the small files the delivery tests read. Every file is made here, under the
test's own temporary folder: no provider's file is in the repository."""

from __future__ import annotations

import hashlib
import shutil
import warnings
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point, Polygon, box

from gie.delivery import hdx

UTM = "EPSG:32619"  # the zone of the Venezuelan coast, in metres
X0, Y0 = 730_000.0, 1_160_000.0  # a corner near Caracas, in that zone


def _square(x: float, y: float, area_m2: float) -> Polygon:
    side = area_m2**0.5
    return box(x, y, x + side, y + side)


def _lonlat_frame(n: int, blank: int) -> pd.DataFrame:
    """n rows with a longitude and a latitude; the first `blank` rows have neither."""
    return pd.DataFrame(
        {
            "longitude": [None if i < blank else -66.93 + 0.001 * i for i in range(n)],
            "latitude": [None if i < blank else 10.49 + 0.001 * i for i in range(n)],
            "damaged": [i % 2 for i in range(n)],
        }
    )


class Make:
    """Writes small files under one folder and returns their paths."""

    def __init__(self, folder: Path):
        self.folder = folder

    def path(self, name: str) -> Path:
        p = self.folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def sha256(self, name: str) -> str:
        return hashlib.sha256(self.path(name).read_bytes()).hexdigest()

    def buildings(self, name, n=60, crs=UTM, columns=None, missing=0, invalid=0) -> Path:
        """n squares of varied size, 40 to 400 m2, on a 30 m grid. The first `missing` have no
        shape; the next `invalid` are bow ties, which no library accepts as valid."""
        shapes = []
        for i in range(n):
            x, y = X0 + 30 * (i % 10), Y0 + 30 * (i // 10)
            if i < missing:
                shapes.append(None)
            elif i < missing + invalid:
                shapes.append(Polygon([(x, y), (x + 10, y + 10), (x + 10, y), (x, y + 10)]))
            else:
                shapes.append(_square(x, y, 40 + (i * 37) % 361))
        data = {"row": list(range(n)), **(columns or {})}
        gdf = gpd.GeoDataFrame(data, geometry=shapes, crs=crs)
        path = self.path(name)
        with warnings.catch_warnings():
            if crs is None:  # writing a file with no coordinate system is the point of that case
                warnings.simplefilter("ignore", UserWarning)
            gdf.to_file(path, **({"geometry_type": "Polygon"} if n == 0 else {}))
        return path

    def cells(self, name, n=100, bigger=5) -> Path:
        """n equal squares of 1,850 m2 and `bigger` shapes ten times that size."""
        shapes = [_square(X0 + 50 * (i % 10), Y0 + 50 * (i // 10), 1850.0) for i in range(n)]
        shapes += [_square(X0 + 200 * j, Y0 - 500, 18500.0) for j in range(bigger)]
        path = self.path(name)
        gpd.GeoDataFrame({"votes": list(range(len(shapes)))}, geometry=shapes, crs=UTM).to_file(
            path
        )
        return path

    def area(self, name, km=5.0, around="buildings") -> Path:
        """One square of km by km, in degrees. "buildings" puts it over the `buildings`
        builder's extent; "elsewhere" puts it 100 km to the east."""
        x = X0 - 1000 * km / 2 + (0 if around == "buildings" else 100_000)
        square = gpd.GeoSeries(
            [box(x, Y0 - 1000 * km / 2, x + 1000 * km, Y0 + 1000 * km / 2)], crs=UTM
        )
        path = self.path(name)
        gpd.GeoDataFrame({"name": ["analysed"]}, geometry=square.to_crs("EPSG:4326")).to_file(path)
        return path

    def points(self, name, n=40) -> Path:
        shapes = [Point(-66.93 + 0.001 * (i % 8), 10.49 + 0.001 * (i // 8)) for i in range(n)]
        path = self.path(name)
        gpd.GeoDataFrame(
            {"damage": ["destroyed", "major"] * (n // 2)}, geometry=shapes, crs="EPSG:4326"
        ).to_file(path)
        return path

    def lonlat_csv(self, name, n=30, blank=0) -> Path:
        """n rows with a longitude and a latitude; the first `blank` rows have neither."""
        path = self.path(name)
        _lonlat_frame(n, blank).to_csv(path, index=False)
        return path

    def lonlat_parquet(self, name, n=30, blank=0) -> Path:
        """The table `lonlat_csv` writes, as a Parquet file with no "geo" metadata."""
        path = self.path(name)
        _lonlat_frame(n, blank).to_parquet(path, index=False)
        return path

    def geoparquet(self, name, source: Path) -> Path:
        """The shapes and columns of `source`, a file another builder made, as GeoParquet."""
        path = self.path(name)
        gpd.read_file(source).to_parquet(path)
        return path

    def parquet(self, name, columns=(), metadata=None, n=30) -> Path:
        """n rows with a longitude and a latitude, then `columns`: (name or pyarrow field,
        values) pairs, so that two columns can share a name and a field can carry metadata of
        its own. `metadata` sets the file's schema metadata, such as "pandas" or "geo"."""
        import pyarrow as pa
        import pyarrow.parquet as pq

        pairs = [
            ("longitude", [-66.93 + 0.001 * i for i in range(n)]),
            ("latitude", [10.49 + 0.001 * i for i in range(n)]),
            *columns,
        ]
        arrays = [v if isinstance(v, pa.Array) else pa.array(v) for _, v in pairs]
        fields = [
            k if isinstance(k, pa.Field) else pa.field(k, a.type)
            for (k, _), a in zip(pairs, arrays, strict=True)
        ]
        table = pa.Table.from_arrays(arrays, schema=pa.schema(fields, metadata=metadata))
        path = self.path(name)
        pq.write_table(table, path)
        return path

    def points_geoparquet(self, name, geo, shapes=None) -> Path:
        """`parquet`'s points, also as WKB in a column "geometry", with this "geo" metadata: a
        dict, or text written as it is. `shapes` replaces the column's values."""
        import json

        import pyarrow as pa
        import shapely

        if shapes is None:
            points = [Point(-66.93 + 0.001 * i, 10.49 + 0.001 * i) for i in range(30)]
            shapes = pa.array(list(shapely.to_wkb(points)), pa.binary())
        text = geo if isinstance(geo, str) else json.dumps(geo)
        return self.parquet(name, [("geometry", shapes)], metadata={"geo": text})

    def wkb_parquet(self, name, n=30) -> Path:
        """Points stored as WKB bytes in a Parquet file with no "geo" metadata."""
        import pyarrow as pa
        import pyarrow.parquet as pq
        import shapely

        shapes = shapely.to_wkb([Point(-66.93 + 0.001 * i, 10.49) for i in range(n)])
        table = pa.table(
            {"geometry": pa.array(list(shapes), pa.binary()), "damaged": [i % 2 for i in range(n)]}
        )
        path = self.path(name)
        pq.write_table(table, path)
        return path

    def odd_parquet(self, name, n=30) -> Path:
        """Points from a longitude and a latitude, beside column types a CSV never has: bytes
        that are not shapes, lists, records, decimals, times with a time zone, and categories
        one of which no row has."""
        import datetime
        import decimal

        import pyarrow as pa
        import pyarrow.parquet as pq

        utc = datetime.UTC
        table = pa.table(
            {
                "longitude": [-66.93 + 0.001 * i for i in range(n)],
                "latitude": [10.49 + 0.001 * i for i in range(n)],
                "blob": pa.array([bytes([i % 3]) * 4 for i in range(n)], pa.binary()),
                "tags": pa.array([[i, i + 1] for i in range(n)], pa.list_(pa.int64())),
                "where": pa.array([{"street": f"s{i % 2}", "number": i} for i in range(n)]),
                "damage_score": pa.array(
                    [decimal.Decimal(i) / 100 for i in range(n)], pa.decimal128(6, 2)
                ),
                "seen": pa.array(
                    [datetime.datetime(2026, 6, 25, i % 24, tzinfo=utc) for i in range(n)],
                    pa.timestamp("us", tz="UTC"),
                ),
                "grade": pa.DictionaryArray.from_arrays(
                    pa.array([i % 2 for i in range(n)], pa.int32()),
                    pa.array(["destroyed", "damaged", "unused"]),
                ),
            }
        )
        path = self.path(name)
        pq.write_table(table, path)
        return path

    def plain_csv(self, name) -> Path:
        path = self.path(name)
        pd.DataFrame({"district": ["north", "south", "east"], "total": [12, 30, 7]}).to_csv(
            path, index=False
        )
        return path

    def shapefile_zip(self, name, n=60) -> Path:
        """A zip with the parts of one shapefile at its top level."""
        parts = self.path(f"_parts_{Path(name).stem}/buildings.shp")
        gpd.read_file(self.buildings(f"_src_{Path(name).stem}.gpkg", n=n)).to_file(parts)
        path = self.path(name)
        with zipfile.ZipFile(path, "w") as z:
            for part in sorted(parts.parent.iterdir()):
                z.write(part, part.name)
        return path

    def tif_zip(self, name) -> Path:
        """A zip as satellite products often come: one image, a note and a preview picture."""
        path = self.path(name)
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("scene.tif", b"II*\x00" + b"\x00" * 64)
            z.writestr("readme.txt", b"about this product")
            z.writestr("preview.png", b"\x89PNG\r\n\x1a\n")
        return path

    def zip_with_member(self, name, member, data: bytes) -> Path:
        path = self.path(name)
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(member, data)
        return path

    def decoy_csv(self, name="elsewhere/decoy.csv") -> Path:
        """A file that is NOT the delivery: a pointer file would make the reader open it."""
        path = self.path(name)
        path.write_text("secret,longitude,latitude\nDECOY,-66.9,10.5\n")
        return path

    def pointer(self, name, target: Path) -> Path:
        """A file named like a delivery whose content tells GDAL to read another file."""
        path = self.path(name)
        path.write_text(
            f'<OGRVRTDataSource><OGRVRTLayer name="{target.stem}">'
            f"<SrcDataSource>{target}</SrcDataSource></OGRVRTLayer></OGRVRTDataSource>"
        )
        return path

    def lines(self, name, n=30) -> Path:
        from shapely.geometry import LineString

        shapes = [LineString([(X0 + 30 * i, Y0), (X0 + 30 * i + 20, Y0 + 20)]) for i in range(n)]
        path = self.path(name)
        gpd.GeoDataFrame({"row": list(range(n))}, geometry=shapes, crs=UTM).to_file(path)
        return path

    def points_in_metres_labelled_degrees(self, name, n=30) -> Path:
        shapes = [Point(X0 + 30 * i, Y0) for i in range(n)]
        path = self.path(name)
        gpd.GeoDataFrame({"row": list(range(n))}, geometry=shapes, crs="EPSG:4326").to_file(path)
        return path

    def two_layers_one_empty(self, name) -> Path:
        path = self.buildings(name, n=40)
        empty = gpd.GeoDataFrame({"row": []}, geometry=[], crs=UTM)
        empty.to_file(path, layer="nothing_yet", geometry_type="Polygon", mode="a")
        return path

    def with_area_layer(self, name, n=60) -> Path:
        """A GeoPackage as some providers bundle it: the buildings in one layer, named as the
        file is, and the analysed area in a second layer named "aoi"."""
        path = self.buildings(name, n=n, columns={"damaged": [0, 1] * (n // 2)})
        area = gpd.read_file(self.area(f"_aoi_{Path(name).stem}.geojson"))
        area.to_file(path, layer="aoi", mode="a")
        return path

    def zip_of(self, name, members: dict[str, Path]) -> Path:
        """A zip holding these files, each under the member path given for it."""
        path = self.path(name)
        with zipfile.ZipFile(path, "w") as z:
            for member, source in members.items():
                z.write(source, member)
        return path

    def shapefile_parts(self, stem, n=60) -> dict[str, Path]:
        """The parts of one shapefile of buildings, by file name (buildings.shp, .dbf, ...)."""
        shp = self.path(f"_parts_{stem}/buildings.shp")
        gpd.read_file(self.buildings(f"_src_{stem}.gpkg", n=n)).to_file(shp)
        return {part.name: part for part in sorted(shp.parent.iterdir())}

    def mac_zip(self, name) -> Path:
        """A shapefile zipped the way Finder does it: every part has a "._" twin under __MACOSX."""
        plain = self.shapefile_zip(f"_plain_{name}")
        path = self.path(name)
        with zipfile.ZipFile(plain) as src, zipfile.ZipFile(path, "w") as z:
            for member in src.namelist():
                z.writestr(member, src.read(member))
                z.writestr(f"__MACOSX/._{member}", b"\x00\x05\x16\x07Mac OS X        ")
            z.writestr("._buildings.shp", b"\x00\x05\x16\x07Mac OS X        ")
        return path

    def semicolon_csv(self, name, n=30) -> Path:
        path = self.path(name)
        rows = [f"{-66.93 + 0.001 * i};{10.49 + 0.001 * i};{i % 2}" for i in range(n)]
        path.write_text("longitude;latitude;damaged\n" + "\n".join(rows) + "\n")
        return path

    def csv_zip(self, name, damage="none") -> Path:
        """A zip holding one CSV, stored unpacked, then damaged in the way named: "encrypted"
        (the flag that says a password is needed), "deflate64" (a compression method Python
        cannot read) or "crc" (a changed byte, so the checksum of the member fails)."""
        path = self.path(name)
        body = b"longitude,latitude,damaged\n" + b"-66.9,10.5,1\n" * 20
        with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
            z.writestr("points.csv", body)
        raw = bytearray(path.read_bytes())
        local, central = raw.find(b"PK\x03\x04"), raw.find(b"PK\x01\x02")
        if damage == "encrypted":
            raw[local + 6] |= 1
            raw[central + 8] |= 1
        elif damage == "deflate64":
            raw[local + 8], raw[central + 10] = 9, 9
        elif damage == "crc":
            start = raw.find(body)
            raw[start + 40] ^= 0xFF
        path.write_bytes(bytes(raw))
        return path


@pytest.fixture
def make(tmp_path) -> Make:
    return Make(tmp_path)


@pytest.fixture
def events():
    """Three events: two that take deliveries (one active, one rehearsal) and a closed one that
    lies exactly where the active one does."""
    from gie.events import Event

    def event(event_id, status, bbox):
        return Event(event_id, event_id.title(), "earthquake", "2026-06-24", ["VE"], bbox, status)

    return {
        "open-a": event("open-a", "active", [-68.0, 9.0, -66.0, 11.0]),
        "closed-a": event("closed-a", "closed", [-68.0, 9.0, -66.0, 11.0]),
        "open-b": event("open-b", "rehearsal", [0.0, 0.0, 1.0, 1.0]),
    }


@pytest.fixture
def fake_hdx():
    """A stand-in for HDX. `files` is a dict of name to path, or a list of (name, path) pairs
    when two files share a name. The first file is the product; the rest are its siblings, each
    with its own file id. Returns (link, lookup, download), with the signatures gie.delivery.hdx
    gives them."""

    def build(files):
        pairs = list(files.items()) if isinstance(files, dict) else list(files)
        dataset_id = "9a8b7c6d-0000-4000-8000-00000000000a"
        ids = [f"{i:08x}-0000-4000-8000-000000000000" for i in range(1, len(pairs) + 1)]
        by_id = dict(zip(ids, pairs, strict=True))

        def lookup(dataset, resource_id):
            name, path = by_id[resource_id]
            return hdx.HdxFile(
                dataset_id=dataset_id,
                resource_id=resource_id,
                name=name,
                format=Path(name).suffix.lstrip(".").upper(),
                bytes=path.stat().st_size,
                url=f"{hdx.HDX}/dataset/{dataset_id}/resource/{resource_id}/download/{name}",
                record={
                    "organisation": "Some Organisation",
                    "title": "Some title",
                    "licence": "CC BY",
                },
                siblings=tuple(
                    hdx.Sibling(other, by_id[other][0], "", by_id[other][1].stat().st_size, True)
                    for other in ids
                    if other != resource_id
                ),
            )

        def download(file, folder, max_bytes=hdx.MAX_BYTES):
            name, path = by_id[file.resource_id]
            if path.stat().st_size > max_bytes:  # as hdx.download refuses it
                raise hdx.HdxError(
                    f"the file is larger than the {max_bytes} bytes this reader takes: "
                    f"HDX states {path.stat().st_size} bytes"
                )
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / name
            if target.exists():
                raise AssertionError(
                    f"{name} would overwrite a file already downloaded to {folder}"
                )
            shutil.copyfile(path, target)
            return target, hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_size

        return f"{hdx.HDX}/dataset/some-dataset/resource/{ids[0]}", lookup, download

    return build
