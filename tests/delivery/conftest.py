"""Builders for the small files the delivery tests read. Every file is made here, under the
test's own temporary folder: no provider's file is in the repository."""

from __future__ import annotations

import warnings
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point, Polygon, box

UTM = "EPSG:32619"  # the zone of the Venezuelan coast, in metres
X0, Y0 = 730_000.0, 1_160_000.0  # a corner near Caracas, in that zone


def _square(x: float, y: float, area_m2: float) -> Polygon:
    side = area_m2**0.5
    return box(x, y, x + side, y + side)


class Make:
    """Writes small files under one folder and returns their paths."""

    def __init__(self, folder: Path):
        self.folder = folder

    def path(self, name: str) -> Path:
        p = self.folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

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

    def lonlat_csv(self, name, n=30) -> Path:
        path = self.path(name)
        pd.DataFrame(
            {
                "longitude": [-66.93 + 0.001 * i for i in range(n)],
                "latitude": [10.49 + 0.001 * i for i in range(n)],
                "damaged": [i % 2 for i in range(n)],
            }
        ).to_csv(path, index=False)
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
