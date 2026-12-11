"""Place: a delivery's marked rows put on the event's reference buildings.

The second part of the generic step (design: "The generic step", 2). It reads only what
``normalise`` wrote and the event's reference buildings, never a provider's file.

The rules, those of today's adapters except where ADR-0050 says otherwise:

- Rows with reference-building ids join by id when at least 95% of the delivery's distinct ids
  are among the event's buildings. Below that, the ids are not used: rows with shapes are placed
  by their shapes and the result says what share matched; rows without shapes stop.
- A polygon lands on the reference building that contains its representative point (a point
  inside it, as ``ST_PointOnSurface`` gives it), so a neighbour it only touches is not counted.
  Where reference buildings overlap, every one that contains the point counts, as in today's SQL.
- A point lands on the nearest reference building within 20 m, measured in metres in the
  delivery's UTM zone; between buildings at the same distance, the smaller id.
- On one building, damaged wins over not damaged, and either wins over not assessed.
- Analysed: an area file gives the buildings whose centroid (taken in degrees, as gold takes it)
  lies inside the area; the rows give the buildings matched by a damaged or not damaged row; not
  stated gives none. A building whose rows are all not assessed is never analysed.
- A delivery none of whose rows finds a building stops with a reason. "0 damaged" is never
  reported for a delivery that was not placed.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import geopandas as gpd
import pandas as pd
import shapely

ID_MATCH_MIN = 0.95
SNAP_M = 20.0
_SNAP_SLACK_M = 1e-6  # a point at exactly 20 m still snaps after rounding in the projection
RANK = {"not_assessed": 0, "not_damaged": 1, "damaged": 2}
ANALYSED_MODES = ("area_file", "rows", "not_stated")


class PlacementError(ValueError):
    """The delivery cannot be placed. The message is written for the provider."""


@dataclass(frozen=True)
class Placed:
    # id, matched (a row of the delivery landed on it), damaged, analysed, and mark (the winning
    # mark of the rows that landed on it; empty for a building analysed by the area file only):
    # every building that is matched or analysed
    buildings: pd.DataFrame
    rows_matched: dict[str, int]  # mark -> rows that found a building
    rows_unmatched: dict[str, int]  # mark -> rows that found none
    method: str  # "ids", "shapes" or "points"
    notes: tuple[str, ...]
    analysed: str  # the confirmed analysed mode


def _matches(rows: pd.Series, ids: pd.Series) -> pd.DataFrame:
    return pd.DataFrame({"row": rows.to_numpy(), "id": ids.to_numpy()})


def _by_inside_point(polygons: gpd.GeoDataFrame, buildings: gpd.GeoDataFrame) -> pd.DataFrame:
    shapes = polygons.geometry.to_numpy()
    invalid = ~shapely.is_valid(shapes)
    shapes[invalid] = shapely.make_valid(shapes[invalid])
    inside = gpd.GeoDataFrame(
        {"_row": polygons.index}, geometry=shapely.point_on_surface(shapes), crs=polygons.crs
    )
    hit = gpd.sjoin(inside, buildings[["id", "geometry"]], predicate="within", how="inner")
    return _matches(hit["_row"], hit["id"])


def _by_nearest(points: gpd.GeoDataFrame, buildings: gpd.GeoDataFrame) -> pd.DataFrame:
    metres = points.geometry.estimate_utm_crs()
    near = gpd.sjoin_nearest(
        gpd.GeoDataFrame({"_row": points.index}, geometry=points.geometry).to_crs(metres),
        buildings[["id", "geometry"]].to_crs(metres),
        how="inner",
        max_distance=SNAP_M + _SNAP_SLACK_M,
        distance_col="_metres",
    )
    near = near.sort_values(["_row", "_metres", "id"]).drop_duplicates("_row")
    return _matches(near["_row"], near["id"])


def place(
    delivered: gpd.GeoDataFrame,
    area: gpd.GeoDataFrame | None,
    buildings: gpd.GeoDataFrame,
    *,
    analysed: str,
    known_ids: set[str] | None = None,
) -> Placed:
    """Put the delivered rows (``normalise``'s table) on the reference buildings (``id`` and
    ``geometry``, EPSG:4326). ``area`` is the area file's polygons when ``analysed`` is
    ``area_file``. ``buildings`` may be only those near the delivery, for the joins by shape;
    ``known_ids`` is then every id of the event's set, against which ids are matched and the
    95% share is measured (by default, the ids of ``buildings``)."""
    if analysed not in ANALYSED_MODES:
        raise ValueError(f"analysed must be one of {', '.join(ANALYSED_MODES)}, not {analysed!r}")
    if analysed == "area_file" and area is None:
        raise ValueError("the analysed mode is area_file, and no area was given")
    if delivered.empty:
        raise PlacementError("the delivery has no rows")
    shapes = delivered.geometry
    has_shape = (shapes.notna() & ~shapes.is_empty).to_numpy()
    has_id = delivered["ref_id"].notna().to_numpy()
    notes: list[str] = []
    found: list[pd.DataFrame] = []
    by_shape = ~has_id
    method = None
    if has_id.any():
        ids = set(delivered.loc[has_id, "ref_id"])
        known = set(buildings["id"]) if known_ids is None else known_ids
        share = len(ids & known) / len(ids)
        if share >= ID_MATCH_MIN:
            method = "ids"
            joined = delivered.loc[has_id & delivered["ref_id"].isin(known).to_numpy(), "ref_id"]
            found.append(_matches(pd.Series(joined.index), joined))
            if (by_shape & has_shape).any():
                notes.append(
                    f"{int((by_shape & has_shape).sum()):,} rows without an id were placed by "
                    "their shapes"
                )
        else:
            if not has_shape[has_id].all():
                raise PlacementError(
                    f"only {share:.0%} of the ids are among the event's buildings, fewer than "
                    f"{ID_MATCH_MIN:.0%}, and some rows have no shape to place them by instead: "
                    "the ids may come from another release of the reference buildings"
                )
            notes.append(
                f"the ids were not used: {share:.0%} of them are among the event's buildings, "
                f"fewer than {ID_MATCH_MIN:.0%}, so the rows were placed by their shapes"
            )
            by_shape = has_shape.copy()
    kinds = shapes.geom_type.to_numpy()
    polygons = by_shape & has_shape & pd.Series(kinds).isin(["Polygon", "MultiPolygon"]).to_numpy()
    points = by_shape & has_shape & pd.Series(kinds).isin(["Point", "MultiPoint"]).to_numpy()
    if polygons.any():
        found.append(_by_inside_point(delivered[polygons], buildings))
    if points.any():
        found.append(_by_nearest(delivered[points], buildings))
    if method is None:
        method = "points" if points.any() and not polygons.any() else "shapes"
    matches = (
        pd.concat(found, ignore_index=True) if found else _matches(pd.Series([]), pd.Series([]))
    )
    marks = delivered["damage"]
    matched_rows = set(matches["row"])
    is_matched = delivered.index.isin(list(matched_rows))
    if not is_matched.any():
        raise PlacementError(
            f"none of the {len(delivered):,} rows found a reference building: the file may lie "
            "outside the event, or its coordinates may not be in the system it states"
        )
    matches["rank"] = marks.loc[matches["row"]].map(RANK).to_numpy()
    best = matches.groupby("id")["rank"].max()
    damaged = set(best.index[best == RANK["damaged"]])
    marked = set(best.index[best >= RANK["not_damaged"]])
    only_not_assessed = set(best.index[best == RANK["not_assessed"]])
    if analysed == "area_file":
        centres = gpd.GeoDataFrame(
            {"id": buildings["id"].to_numpy()},
            geometry=shapely.centroid(buildings.geometry.to_numpy()),
            crs=buildings.crs,
        )
        inside = gpd.sjoin(centres, area[["geometry"]], predicate="within", how="inner")
        seen = set(inside["id"])
    elif analysed == "rows":
        seen = marked
    else:
        seen = set()
    seen -= only_not_assessed
    landed = set(best.index)
    ids = sorted(landed | seen)
    table = pd.DataFrame(
        {
            "id": ids,
            "matched": [i in landed for i in ids],
            "damaged": [i in damaged for i in ids],
            "analysed": [i in seen for i in ids],
        }
    )
    by_rank = {rank: mark for mark, rank in RANK.items()}
    table["mark"] = table["id"].map(best.map(by_rank))
    return Placed(
        buildings=table,
        rows_matched=dict(Counter(marks[is_matched])),
        rows_unmatched=dict(Counter(marks[~is_matched])),
        method=method,
        notes=tuple(notes),
        analysed=analysed,
    )
