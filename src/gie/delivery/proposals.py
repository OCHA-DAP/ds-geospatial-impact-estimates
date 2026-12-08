"""What the reader proposes, and what it refuses, from the facts about a file.

Pure functions: nothing here opens a file. A proposal is never a decision. It is what the
confirmation page pre-selects, and the provider confirms or changes it. Every proposal carries
the rule that produced it, so a wrong one can be traced to the rule and not to "the computer".

The name patterns come from the inspection of 2026-12-07, where a throwaway version of these
rules ran on 28 real files. They found the damage column where one existed. They cannot tell
what its values mean, which is why the provider confirms.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from gie.delivery.facts import Layer
from gie.events import Event

STRONG = re.compile(r"dam|dmg|destroy|grade", re.I)
WEAK = re.compile(
    r"class|label|pred|status|score|prob|likel|conf|severity|debris|anomal|z_?score|change"
    r"|accept|vote",
    re.I,
)
NO_DAMAGE = re.compile(
    r"^(0|0\.0|false|no|none|no[ _-]?(visible[ _-]?)?damage|un-?damaged|not[ _-]?damaged|intact"
    r"|negligible.*)$",
    re.I,
)
NOT_ASSESSED = re.compile(
    r"^(nan|null|n/?a|unknown|not[ _-]?assessed|not[ _-]?analy[sz]ed|no[ _-]?data|cloud.*)$", re.I
)
AREA_NAME = re.compile(r"aoi|analy[sz]ed[_ -]?area|valid[_ -]?area|extent|coverage|mask", re.I)
ID_NAME = re.compile(r"(^|_)(id|gers|fid|uuid|osm|uid)($|_)", re.I)
ID_LIKE_SHARE = 0.95  # at least this share of a column's values must be shaped like an id
TAKES_DELIVERIES = ("active", "rehearsal")
MARKS = ("damaged", "not_damaged", "not_assessed")


@dataclass(frozen=True)
class Damage:
    mode: str  # "values" | "threshold" | "every_row" | "open"
    column: str | None  # None for "every_row" and "open"
    candidates: tuple[str, ...]  # the columns that fit, strongest first
    marks: dict[str, str] | None  # value -> one of MARKS, for "values"
    rule: str


def _mark(value: str) -> str:
    if NO_DAMAGE.match(value):
        return "not_damaged"
    if NOT_ASSESSED.match(value):
        return "not_assessed"
    return "damaged"


def damage(layer: Layer) -> Damage:
    """Where damage is in this layer, as far as column names can tell."""

    def fitting(pattern: re.Pattern) -> list:
        # a column can be the damage column only if a form can offer its values (a short list)
        # or a threshold on it (a numeric range)
        return [c for c in layer.columns if pattern.search(c.name) and (c.values or c.range)]

    strong = fitting(STRONG)
    weak = [c for c in fitting(WEAK) if not STRONG.search(c.name)]
    names = tuple(c.name for c in strong + weak)
    pool, strength = (strong, "says damage") if strong else (weak, "may say damage")
    if not pool:
        rule = "no column's name fits: every row is taken as a damaged building"
        return Damage("every_row", None, (), None, rule)
    if len(pool) > 1:
        rule = f"{len(pool)} columns have a name that {strength}: the choice is open"
        return Damage("open", None, names, None, rule)
    column = pool[0]
    if column.values:
        marks = {value: _mark(value) for value in column.values}
        rule = f"the only column whose name {strength}; each value is marked by its wording"
        return Damage("values", column.name, names, marks, rule)
    rule = f"the only column whose name {strength}; it holds a score, so it needs a threshold"
    return Damage("threshold", column.name, names, None, rule)


def reference_ids(layer: Layer) -> tuple[str | None, str]:
    """(the column that holds reference-building ids, the rule), or (None, why not)."""
    for c in layer.columns:
        if ID_NAME.search(c.name) and c.unique and c.id_like_share >= ID_LIKE_SHARE:
            rule = f"named like an id, no repeats, {c.id_like_share:.0%} of values shaped like one"
            return c.name, rule
    return None, "no column is named like an id, free of repeats and shaped like building ids"


def _overlap(a, b) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def event_for(extent, events: dict[str, Event]) -> tuple[str | None, tuple[str, ...], str]:
    """(the event proposed, the events that take deliveries, the rule). The box in the event
    registry is a rough hint, so a file outside every box is not refused: nothing is proposed."""
    choices = tuple(e.event_id for e in events.values() if e.status in TAKES_DELIVERIES)
    if extent is None:
        return None, choices, "the file has no extent to compare with the events' boxes"
    hits = [event_id for event_id in choices if _overlap(extent, events[event_id].bbox)]
    if len(hits) == 1:
        return hits[0], choices, "the only event taking deliveries whose box the file overlaps"
    if not hits:
        return None, choices, "the file overlaps the box of no event that takes deliveries"
    return None, choices, f"the file overlaps the boxes of {len(hits)} events: the choice is open"


def refusal(layers: tuple[Layer, ...]) -> tuple[str, str] | None:
    """(the reason for the provider, the rule) when this file cannot be a delivery yet; None
    when it can go on."""
    if len(layers) > 1:
        names = ", ".join(lay.name for lay in layers)
        reason = (
            f"the file holds {len(layers)} layers ({names}): a file with several layers is not "
            "built yet. Publish the damage layer as a file of its own"
        )
        return reason, "several layers"
    layer = layers[0]
    if layer.kind == "raster":
        return "a raster image: reading rasters is not built yet", "kind raster"
    if layer.kind == "cells":
        reason = (
            "shapes of one size (grid cells, or markers of one size), not outlines of buildings: "
            "deliveries by grid cell are not built yet"
        )
        return reason, "kind cells"
    if layer.kind == "areas":
        reason = (
            "a few large areas, not buildings: deliveries by area are not built yet. If this is "
            "the area that was analysed, link the damage file instead"
        )
        return reason, "kind areas"
    if layer.kind == "other":
        reason = f"{layer.kind_rule}. A delivery has to be points or outlines of buildings"
        return reason, "kind other"
    if layer.kind == "table" and reference_ids(layer)[0] is None:
        reason = "a table with neither coordinates nor ids: there is nothing to place on a map"
        return reason, "table without ids"
    return None


def is_area_name(name: str) -> bool:
    """True when a file's name suggests it holds the analysed area."""
    return bool(AREA_NAME.search(name))


def covers(area_extent, product_extent, slack: float = 0.01) -> bool:
    """True when the product's extent lies inside the area's, give or take `slack` degrees."""
    return (
        area_extent[0] - slack <= product_extent[0]
        and area_extent[1] - slack <= product_extent[1]
        and area_extent[2] + slack >= product_extent[2]
        and area_extent[3] + slack >= product_extent[3]
    )
