"""Preview: one placed delivery as a small map (design: "The generic step", 3).

The buildings a delivery was placed on become points at their centres, each with its marks
(damaged, analysed); the area file, when there is one, is its outline. ``tile`` writes both into
one PMTiles file with tippecanoe, which a page draws over the viewer's basemap.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import geopandas as gpd
import pandas as pd

ZOOMS = (5, 15)  # from a region to a street, so the page opens on the whole delivery; no dropping


def preview_features(buildings: pd.DataFrame, located: pd.DataFrame) -> gpd.GeoDataFrame:
    """One point per building a row of the delivery landed on, at its centre, with ``id``,
    ``damaged``, ``analysed`` and ``mark`` (so that not assessed is drawn apart from not
    damaged). Buildings analysed only by the area file are not drawn: the area is drawn as its
    outline instead, and it can hold millions of buildings."""
    landed = buildings[buildings["matched"].astype(bool)]
    rows = landed.merge(located[["id", "lon", "lat"]], on="id", how="left")
    lost = int(rows["lon"].isna().sum())
    if lost:
        raise ValueError(
            f"{lost} placed building{'s are' if lost > 1 else ' is'} not among the event's "
            "located buildings: the located set is not the one the delivery was placed on"
        )
    return gpd.GeoDataFrame(
        rows[["id", "damaged", "analysed", "mark"]].reset_index(drop=True),
        geometry=gpd.points_from_xy(rows["lon"], rows["lat"]),
        crs="EPSG:4326",
    )


def tile(
    points: gpd.GeoDataFrame, area: gpd.GeoDataFrame | None, out: Path, *, tippecanoe: str
) -> str:
    """Write ``out/preview.pmtiles`` (layers ``buildings`` and ``area``) and return the version
    of tippecanoe that wrote it. Raises CalledProcessError when tippecanoe fails."""
    out.mkdir(parents=True, exist_ok=True)
    layers = out / "buildings.geojson"
    points.to_file(layers, driver="GeoJSON")
    command = [tippecanoe, "--force", "--output", str(out / "preview.pmtiles")]
    command += [f"--minimum-zoom={ZOOMS[0]}", f"--maximum-zoom={ZOOMS[1]}"]
    command += ["--no-feature-limit", "--no-tile-size-limit", "--quiet"]
    command += ["-L", f"buildings:{layers}"]
    if area is not None:
        outline = out / "area.geojson"
        area.to_file(outline, driver="GeoJSON")
        command += ["-L", f"area:{outline}"]
    subprocess.run(command, check=True, capture_output=True, text=True)
    version = subprocess.run([tippecanoe, "--version"], capture_output=True, text=True)
    return (version.stdout or version.stderr).strip()
