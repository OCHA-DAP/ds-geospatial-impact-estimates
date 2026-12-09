"""Units and facts: each reference building's H3 cell and admin units, and a delivery's facts per
unit in gold's long format. Every expected number is worked out by hand in the test."""

import math

import geopandas as gpd
import h3
import pandas as pd
import pytest
from shapely.geometry import box

from gie.delivery import units
from gie.delivery.place import Placed

AT = pd.Timestamp("2026-12-09T12:00:00Z")


def admin():
    """Two first-level units: A (0 to 1 degree east) and B (1 to 2), in one country."""
    return gpd.GeoDataFrame(
        {
            "adm0_id": ["VE", "VE"],
            "adm0_name": ["Venezuela", "Venezuela"],
            "adm1_id": ["A", "B"],
            "adm1_name": ["Unit A", "Unit B"],
        },
        geometry=[box(0, 0, 1, 1), box(1, 0, 2, 1)],
        crs="EPSG:4326",
    )


def buildings():
    """a1 to a4 in A, b1 in B, o1 outside both. Each is a tiny square around (x, y)."""
    where = {
        "a1": (0.1, 0.1),
        "a2": (0.3, 0.3),
        "a3": (0.5, 0.5),
        "a4": (0.7, 0.7),
        "b1": (1.5, 0.5),
        "o1": (3.5, 0.5),
    }
    shapes = [box(x - 0.0001, y - 0.0001, x + 0.0001, y + 0.0001) for x, y in where.values()]
    return gpd.GeoDataFrame({"id": list(where)}, geometry=shapes, crs="EPSG:4326")


def placed(damaged, analysed, mode="rows"):
    ids = sorted(set(damaged) | set(analysed))
    table = pd.DataFrame(
        {
            "id": ids,
            "damaged": [i in damaged for i in ids],
            "analysed": [i in analysed for i in ids],
        }
    )
    return Placed(table, {"damaged": len(damaged)}, {}, "shapes", (), mode)


def metric(facts, unit_type, unit_id, name):
    row = facts[
        (facts.unit_type == unit_type) & (facts.unit_id == unit_id) & (facts.metric == name)
    ]
    assert len(row) == 1
    return row["value"].iloc[0]


def test_each_building_gets_its_h3_cell_and_admin_unit_from_its_centroid():
    located = units.locate(buildings(), admin()).set_index("id")
    assert located.loc["a3", "adm1_id"] == "A" and located.loc["b1", "adm1_name"] == "Unit B"
    assert located.loc["a3", "adm0_id"] == "VE"
    assert (located.loc["a3", "lon"], located.loc["a3", "lat"]) == (0.5, 0.5)
    assert located.loc["a3", "h3"] == h3.latlng_to_cell(0.5, 0.5, 8)


def test_a_building_outside_every_admin_unit_counts_in_h3_only():
    located = units.locate(buildings(), admin())
    facts = units.facts(located, placed({"o1"}, set()), source="some_org", ingested_at=AT)
    cell = h3.latlng_to_cell(0.5, 3.5, 8)
    assert metric(facts, "h3", cell, "damaged_detected") == 1
    assert set(facts.loc[facts.unit_type == "adm1", "unit_id"]) == {"A", "B"}
    assert metric(facts, "adm0", "VE", "exposed_buildings") == 5  # o1 is in no country


def test_the_five_metrics_per_unit():
    located = units.locate(buildings(), admin())
    facts = units.facts(
        located, placed({"a1", "a2"}, {"a1", "a2", "a3"}), source="some_org", ingested_at=AT
    )
    # A: 4 buildings, 3 analysed, 2 damaged; 3 >= 0.25 x 4, so 2 / 3 x 4 extrapolated
    assert metric(facts, "adm1", "A", "exposed_buildings") == 4
    assert metric(facts, "adm1", "A", "analysed_buildings") == 3
    assert metric(facts, "adm1", "A", "coverage_fraction") == pytest.approx(0.75)
    assert metric(facts, "adm1", "A", "damaged_detected") == 2
    assert metric(facts, "adm1", "A", "damaged_extrapolated") == pytest.approx(2 / 3 * 4)
    # B: 1 building, none analysed: coverage 0, nothing extrapolated
    assert metric(facts, "adm1", "B", "analysed_buildings") == 0
    assert metric(facts, "adm1", "B", "coverage_fraction") == 0
    assert math.isnan(metric(facts, "adm1", "B", "damaged_extrapolated"))


def test_extrapolation_starts_at_exactly_25_percent():
    located = units.locate(buildings(), admin())
    a_quarter = units.facts(located, placed({"a1"}, {"a1"}), source="s", ingested_at=AT)
    assert metric(a_quarter, "adm1", "A", "damaged_extrapolated") == pytest.approx(4.0)  # 1 of 4
    a_fifth = units.facts(located, placed({"a1"}, {"a1"}), source="s", ingested_at=AT)
    assert metric(a_fifth, "adm0", "VE", "coverage_fraction") == pytest.approx(0.2)  # 1 of 5
    assert math.isnan(metric(a_fifth, "adm0", "VE", "damaged_extrapolated"))


def test_not_stated_gives_null_analysed_coverage_and_extrapolated_but_counts_damage():
    located = units.locate(buildings(), admin())
    facts = units.facts(
        located, placed({"a1", "a2"}, set(), mode="not_stated"), source="s", ingested_at=AT
    )
    assert math.isnan(metric(facts, "adm1", "A", "analysed_buildings"))
    assert math.isnan(metric(facts, "adm1", "A", "coverage_fraction"))
    assert math.isnan(metric(facts, "adm1", "A", "damaged_extrapolated"))
    assert metric(facts, "adm1", "A", "damaged_detected") == 2


def test_the_long_format_matches_gold():
    located = units.locate(buildings(), admin())
    facts = units.facts(located, placed({"a1"}, {"a1"}), source="some_org", ingested_at=AT)
    assert list(facts.columns) == [
        "source",
        "method",
        "unit_type",
        "unit_id",
        "unit_name",
        "metric",
        "value",
        "ingested_at",
    ]
    assert set(facts["source"]) == {"some_org"} and set(facts["method"]) == {units.METHOD}
    assert set(facts["unit_type"]) == {"h3", "adm0", "adm1"}
    assert set(facts["metric"]) == {
        "exposed_buildings",
        "analysed_buildings",
        "coverage_fraction",
        "damaged_detected",
        "damaged_extrapolated",
    }
    assert facts.loc[facts.unit_type == "h3", "unit_name"].isna().all()
    assert set(facts.loc[facts.unit_type == "adm1", "unit_name"]) == {"Unit A", "Unit B"}


# The located set must be the one the delivery was placed on


def test_a_placed_building_missing_from_the_located_set_stops():
    located = units.locate(buildings().iloc[:4], admin())  # made before b1 and o1 were added
    with pytest.raises(units.NotLocated, match="2 placed buildings are not among"):
        units.facts(located, placed({"a1", "b1", "o1"}, set()), source="s", ingested_at=AT)


def test_the_reference_digest_follows_the_buildings_and_the_admin_areas():
    digest = units.reference_digest(buildings(), admin())
    shuffled = buildings().iloc[::-1].reset_index(drop=True)
    assert units.reference_digest(shuffled, admin()) == digest  # the order does not count
    assert units.reference_digest(buildings().iloc[:5], admin()) != digest  # a building less
    shifted = buildings()
    shifted.loc[0, "geometry"] = box(0.2, 0.2, 0.2002, 0.2002)  # a1 redrawn, its id kept
    assert units.reference_digest(shifted, admin()) != digest
    moved = admin()
    moved.loc[1, "geometry"] = box(1, 0, 2.5, 1)  # B now holds o1's neighbourhood
    assert units.reference_digest(buildings(), moved) != digest
    renamed = admin()
    renamed.loc[0, "adm1_name"] = "Unit A, renamed"
    assert units.reference_digest(buildings(), renamed) != digest
