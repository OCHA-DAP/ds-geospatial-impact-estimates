"""Normalise: a delivery's file, turned by its specification into one table of marked rows.

The first part of the generic step. It opens the provider's file, so it runs in the reading
process, which holds no key. Nothing in the specification is trusted without checking it against
the file again: the file must be the one the specification was confirmed for (its size and its
checksum), and the layer, the damage column and every value in it must be there.

The table has one row per row of the file:

    row        its position in the file, from 0
    damage     damaged, not_damaged or not_assessed
    ref_id     the reference-building id, as text (``text.value_text``), or None
    geometry   in EPSG:4326; None for a row with no shape
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from gie.delivery import facts
from gie.delivery.text import value_text

MARKS = ("damaged", "not_damaged", "not_assessed")
COLUMNS = ["row", "damage", "ref_id", "geometry"]


class NormaliseError(ValueError):
    """The delivery cannot be normalised. The message is written for the provider."""


def _same_file(path: Path, expected: dict) -> None:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(2**20), b""):
            digest.update(block)
    if path.stat().st_size != expected["bytes"] or digest.hexdigest() != expected["sha256"]:
        raise NormaliseError(
            "the file changed since it was read: it is not the file this delivery was confirmed "
            "for, so it has to be read and confirmed again"
        )


def _rows(path: Path, layer: str, member: str | None = None) -> pd.DataFrame:
    """The rows of the layer the specification names: by its name and, when the specification
    names the zip member it is in, by that too."""
    try:
        found = facts.frames(path)
    except facts.UnreadableFile as e:
        raise NormaliseError(f"the file can no longer be read: {e}") from e
    for frame in found:
        if frame.name == layer and member in (None, frame.member):
            if frame.frame is None:
                raise NormaliseError(f"the layer {layer} holds no rows that can be placed")
            return frame.frame
    raise NormaliseError(f"the file has no layer named {layer}")


def _marks(table: pd.DataFrame, damage: dict) -> list[str]:
    """The mark of each row, by the specification's damage rule."""
    if damage["mode"] == "every_row":
        return ["damaged"] * len(table)
    column = damage["column"]
    if column not in table.columns:
        raise NormaliseError(f"the file has no column named {column}")
    series = table[column]
    missing = series.isna().to_numpy()
    if damage["mode"] == "values":
        marked = {value: mark for mark in MARKS for value in damage[mark]}
        marks = []
        for value, gone in zip(series, missing, strict=True):
            if gone:  # the fixed rule: no value is not assessed
                marks.append("not_assessed")
                continue
            text = value_text(value)
            if text not in marked:
                raise NormaliseError(
                    f"the value {text} in the column {column} is not marked damaged, not damaged "
                    "or not assessed"
                )
            marks.append(marked[text])
        return marks
    if damage["mode"] == "threshold":
        numbers = pd.to_numeric(series, errors="coerce").to_numpy("float64")
        if (np.isnan(numbers) & ~missing).any():
            raise NormaliseError(f"the column {column} holds values that are not numbers")
        if damage["damaged_when"] == "at_least":
            hit = numbers >= damage["threshold"]
        else:
            hit = numbers <= damage["threshold"]
        return np.where(missing, "not_assessed", np.where(hit, "damaged", "not_damaged")).tolist()
    raise NormaliseError(f"the damage rule {damage['mode']} is not one this step applies")


def _ref_ids(table: pd.DataFrame, ids: dict | None) -> list[str | None]:
    if not ids:
        return [None] * len(table)
    column = ids["column"]
    if column not in table.columns:
        raise NormaliseError(f"the file has no column named {column}")
    return [None if pd.isna(v) else value_text(v) for v in table[column]]


def normalise(spec: dict, path: Path) -> gpd.GeoDataFrame:
    """The delivery's rows, marked by its specification. ``path`` is the local copy of the file
    the specification names."""
    _same_file(path, spec["file"])
    table = _rows(path, spec["file"]["layer"], spec["file"].get("member"))
    marks = _marks(table, spec["damage"])
    ref_ids = _ref_ids(table, spec.get("ids"))
    if isinstance(table, gpd.GeoDataFrame):
        shapes = [None if s is None or s.is_empty else s for s in table.geometry]
    else:  # rows with ids and no shapes
        shapes = [None] * len(table)
    out = gpd.GeoDataFrame(
        {
            "row": np.arange(len(table)),
            "damage": marks,
            # object, so that a missing id stays None (pandas 3 would make text NaN-filled)
            "ref_id": pd.Series(ref_ids, dtype="object"),
        },
        geometry=gpd.GeoSeries(shapes, crs="EPSG:4326"),
    )
    return out[COLUMNS]


def normalise_area(spec: dict, path: Path) -> gpd.GeoDataFrame:
    """The polygons of the delivery's area file, in EPSG:4326. ``path`` is the local copy of the
    area file the specification names."""
    analysed = spec["analysed"]
    if analysed["mode"] != "area_file":
        raise NormaliseError("this delivery names no area file")
    _same_file(path, analysed)
    try:
        found = facts.frames(path)
    except facts.UnreadableFile as e:
        raise NormaliseError(f"the area file can no longer be read: {e}") from e
    if analysed.get("layer") is not None:  # one layer of the file, by its place in it
        place = (analysed.get("member"), analysed["layer"])
        found = tuple(f for f in found if (f.member, f.name) == place)
        if not found:
            raise NormaliseError(f"the area file has no layer named {analysed['layer']}")
    if len(found) != 1 or not isinstance(found[0].frame, gpd.GeoDataFrame):
        raise NormaliseError("the area file does not hold one layer of shapes")
    shapes = found[0].frame.geometry
    keep = shapes.notna() & ~shapes.is_empty & shapes.geom_type.isin(["Polygon", "MultiPolygon"])
    if not keep.any():
        raise NormaliseError("the area file holds no polygons")
    return gpd.GeoDataFrame(geometry=shapes[keep].reset_index(drop=True), crs="EPSG:4326")
