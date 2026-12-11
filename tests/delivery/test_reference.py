"""The event's reference buildings: which first-level regions a delivery needs that the event's
set lacks. Regions and shapes are made here, in degrees."""

import geopandas as gpd
from shapely.geometry import Point, box

from gie.delivery import reference


def regions():
    """Two first-level regions side by side: A from 0 to 1 degree east, B from 1 to 2."""
    return gpd.GeoDataFrame(
        {"adm1_id": ["A", "B"]}, geometry=[box(0, 0, 1, 1), box(1, 0, 2, 1)], crs="EPSG:4326"
    )


def shapes(*points):
    return gpd.GeoSeries([Point(x, y) for x, y in points], crs="EPSG:4326")


def test_no_region_is_needed_when_the_set_has_them_all():
    assert reference.regions_needed(shapes((0.5, 0.5)), regions(), {"A"}) == []
    assert reference.regions_needed(shapes((0.5, 0.5), (1.5, 0.5)), regions(), {"A", "B"}) == []


def test_the_regions_a_delivery_touches_and_the_set_lacks_are_named():
    needed = reference.regions_needed(shapes((0.5, 0.5), (1.5, 0.5)), regions(), {"A"})
    assert needed == ["B"]


def test_a_delivery_with_no_shapes_needs_no_region():
    empty = gpd.GeoSeries([None, None], crs="EPSG:4326")
    assert reference.regions_needed(empty, regions(), set()) == []
