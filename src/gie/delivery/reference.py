"""The event's reference buildings: the Overture set the pipeline keeps for each event.

A delivery can be placed only where the event's set has buildings. The set is stored by
first-level admin region; ``regions_needed`` names the regions that a delivery's shapes touch
and the set lacks. Until the step that fetches them exists (build step 3, where the rehearsal
event needs it), a delivery that needs one stops with ``ReferenceMissing``, naming the regions.

An event's set comes from one Overture release (``Event.overture_release``), so that building ids
agree across the event. Overture publishes only its two latest releases: a region missing from an
older event's set may no longer be fetchable from the same release, and then the maintainer
decides whether to rebuild the event's set on a newer one.
"""

from __future__ import annotations

import geopandas as gpd


class ReferenceMissing(ValueError):
    """The event's reference buildings do not cover the delivery. The message names the regions."""


def regions_needed(
    shapes: gpd.GeoSeries, adm1: gpd.GeoDataFrame, have: set[str], *, id_column: str = "adm1_id"
) -> list[str]:
    """The ids of the first-level regions that the delivered shapes touch and the event's set
    lacks, sorted. ``adm1`` holds the country's regions, with their ids in ``id_column``."""
    present = shapes[shapes.notna() & ~shapes.is_empty]
    if present.empty:
        return []
    touched = gpd.sjoin(
        gpd.GeoDataFrame(geometry=present.reset_index(drop=True)),
        adm1[[id_column, "geometry"]].to_crs(present.crs),
        predicate="intersects",
        how="inner",
    )
    return sorted(set(touched[id_column].astype(str)) - set(have))
