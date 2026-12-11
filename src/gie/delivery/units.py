"""Units: each reference building's H3 cell and admin units, and a delivery's facts per unit.

The rules are those of ``build_facts`` in ``pipelines/harmonize_common.py`` (lines 420 to 480 at
origin/main 5546432), so that the generic step's numbers can be compared with gold's:

- a building's centre is its centroid, taken in degrees as ``ST_Centroid`` takes it; ``lon`` and
  ``lat`` are that centre rounded to 6 decimals;
- its H3 cell is at resolution 8, from the unrounded centre;
- its admin units come from the deepest admin layer that contains the centre (``ST_Within``),
  the higher levels from that unit's columns; a building in no unit counts in its H3 cell only;
- per unit: ``exposed_buildings`` = the buildings; ``analysed_buildings`` = those analysed, or
  null when the delivery states no analysed set; ``coverage_fraction`` = analysed / exposed;
  ``damaged_detected`` = those damaged, analysed or not; ``damaged_extrapolated`` = damaged /
  analysed x exposed when analysed is at least 25% of exposed, else null.

The facts are in gold's long format: source, method, unit_type, unit_id, unit_name, metric,
value, ingested_at. The area metrics gold also has are not computed here.
"""

from __future__ import annotations

import hashlib
import re

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import shapely

from gie.delivery.place import Placed

METHOD = "generic_overture_v1"
H3_RES = 8
EXTRAPOLATE_FROM = 0.25
METRICS = (
    "exposed_buildings",
    "analysed_buildings",
    "coverage_fraction",
    "damaged_detected",
    "damaged_extrapolated",
)
COLUMNS = [
    "source",
    "method",
    "unit_type",
    "unit_id",
    "unit_name",
    "metric",
    "value",
    "ingested_at",
]
_ADMIN = re.compile(r"^adm(\d)_(id|name)$")


class NotLocated(ValueError):
    """Placed buildings that the located set does not hold: it was made from another reference
    set. An error of ours, never a reason to give a provider."""


def _sorted_hashes(table: pd.DataFrame) -> bytes:
    return np.sort(pd.util.hash_pandas_object(table, index=False).to_numpy()).tobytes()


def reference_digest(buildings: gpd.GeoDataFrame, admin: gpd.GeoDataFrame) -> str:
    """A digest of all that ``locate`` reads, in any row order: each building's id and extent,
    and the admin areas' columns and shapes. A located set is reused only while it is unchanged.
    Extents rather than shapes keep it quick on millions of buildings."""
    west, south, east, north = shapely.bounds(buildings.geometry.to_numpy()).T
    extents = pd.DataFrame(
        {"id": buildings["id"].to_numpy(), "w": west, "s": south, "e": east, "n": north}
    )
    areas = pd.DataFrame(admin.drop(columns=admin.geometry.name)).astype(str)
    areas["wkb"] = [shape.hex() for shape in shapely.to_wkb(admin.geometry.to_numpy())]
    digest = hashlib.sha256(_sorted_hashes(extents))
    digest.update(_sorted_hashes(areas))
    return digest.hexdigest()


def _levels(admin: pd.DataFrame) -> list[int]:
    found = {int(m.group(1)) for c in admin.columns if (m := _ADMIN.match(str(c)))}
    return sorted(found)


def locate(buildings: gpd.GeoDataFrame, admin: gpd.GeoDataFrame) -> pd.DataFrame:
    """For each building: ``id, lon, lat, h3``, then ``adm<N>_id`` and ``adm<N>_name`` for every
    level the deepest admin layer carries. Both inputs are in EPSG:4326."""
    centres = shapely.centroid(buildings.geometry.to_numpy())
    x, y = shapely.get_x(centres), shapely.get_y(centres)
    cells = [h3.latlng_to_cell(lat, lng, H3_RES) for lat, lng in zip(y, x, strict=True)]
    columns = [f"adm{n}_{part}" for n in _levels(admin) for part in ("id", "name")]
    points = gpd.GeoDataFrame(
        {"id": buildings["id"].to_numpy(), "lon": np.round(x, 6), "lat": np.round(y, 6)},
        geometry=centres,
        crs=buildings.crs,
    )
    points["h3"] = cells
    joined = gpd.sjoin(points, admin[[*columns, "geometry"]], predicate="within", how="left")
    return pd.DataFrame(joined[["id", "lon", "lat", "h3", *columns]]).reset_index(drop=True)


def facts(
    located: pd.DataFrame, placed: Placed, *, source: str, ingested_at: pd.Timestamp
) -> pd.DataFrame:
    """The delivery's facts per H3 cell and per admin unit, over every located building. Raises
    NotLocated when a placed building is not among them, rather than count it as undamaged."""
    flags = placed.buildings.set_index("id")[["damaged", "analysed"]]
    lost = int((~flags.index.isin(located["id"])).sum())
    if lost:
        raise NotLocated(
            f"{lost} placed building{'s are' if lost > 1 else ' is'} not among the event's "
            "located buildings: the located set was made from another reference set"
        )
    rows = located.join(flags, on="id")
    rows["damaged"] = rows["damaged"].fillna(False).astype(bool)
    rows["analysed"] = rows["analysed"].fillna(False).astype(bool)
    has_set = placed.analysed != "not_stated"
    grains = [("h3", "h3", None)] + [
        (f"adm{n}", f"adm{n}_id", f"adm{n}_name") for n in _levels(located)
    ]
    parts = []
    for unit_type, id_column, name_column in grains:
        units = rows if unit_type == "h3" else rows[rows[id_column].notna()]
        grouped = units.groupby(id_column, sort=True)
        exposed = grouped.size().astype("float64")
        analysed = grouped["analysed"].sum().astype("float64") if has_set else exposed * np.nan
        damaged = grouped["damaged"].sum().astype("float64")
        enough = analysed >= EXTRAPOLATE_FROM * exposed
        table = pd.DataFrame(
            {
                "unit_id": exposed.index,
                "unit_name": grouped[name_column].first().to_numpy() if name_column else None,
                "exposed_buildings": exposed.to_numpy(),
                "analysed_buildings": analysed.to_numpy(),
                "coverage_fraction": (analysed / exposed).to_numpy(),
                "damaged_detected": damaged.to_numpy(),
                "damaged_extrapolated": (damaged / analysed * exposed).where(enough).to_numpy(),
            }
        )
        table.insert(0, "unit_type", unit_type)
        parts.append(table)
    wide = pd.concat(parts, ignore_index=True)
    long = wide.melt(
        id_vars=["unit_type", "unit_id", "unit_name"],
        value_vars=list(METRICS),
        var_name="metric",
        value_name="value",
    )
    long.insert(0, "method", METHOD)
    long.insert(0, "source", source)
    long["ingested_at"] = ingested_at
    return long[COLUMNS]
