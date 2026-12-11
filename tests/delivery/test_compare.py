"""The comparison with today's adapters: the parts that decide its verdict. Facts and buildings are
made here; nothing is read from storage."""

import importlib.util
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

PIPELINES = Path(__file__).resolve().parents[2] / "pipelines"
UTM = "EPSG:32619"
X0, Y0 = 730_000.0, 1_160_000.0


@pytest.fixture(scope="module")
def compare():
    sys.path.insert(0, str(PIPELINES))  # the script imports delivery.py beside it
    try:
        spec = importlib.util.spec_from_file_location(
            "compare", PIPELINES / "compare_generic_with_adapters.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(PIPELINES))


def facts(rows):
    """Long facts from (source, unit_type, unit_id, metric, value) tuples."""
    return pd.DataFrame(rows, columns=["source", "unit_type", "unit_id", "metric", "value"])


GOLD = facts(
    [
        ("osu", "adm1", "A", "exposed_buildings", 10.0),
        ("osu", "adm1", "A", "damaged_detected", 3.0),
        ("osu", "adm1", "A", "damaged_extrapolated", np.nan),
        ("hot_osm", "adm1", "A", "damaged_detected", 7.0),
    ]
)


def test_identical_facts_have_no_difference(compare):
    ours = GOLD[GOLD.source == "osu"]
    assert compare.compare_units(ours, GOLD).empty  # a null on both sides is the same


def test_a_difference_names_source_grain_unit_and_metric(compare):
    ours = facts(
        [
            ("osu", "adm1", "A", "exposed_buildings", 10.0),
            ("osu", "adm1", "A", "damaged_detected", 2.0),
            ("osu", "adm1", "A", "damaged_extrapolated", np.nan),
        ]
    )
    found = compare.compare_units(ours, GOLD)
    assert found[["source", "unit_type", "unit_id", "metric", "ours", "gold"]].values.tolist() == [
        ["osu", "adm1", "A", "damaged_detected", 2.0, 3.0]
    ]


def test_a_unit_on_one_side_only_is_a_difference(compare):
    ours = facts([("osu", "adm1", "B", "exposed_buildings", 4.0)])
    found = compare.compare_units(ours, GOLD[GOLD.metric == "exposed_buildings"])
    assert sorted(found["unit_id"]) == ["A", "B"]


def test_the_gate_holds_only_the_exposed_differences(compare):
    ours = facts(
        [
            ("osu", "adm1", "A", "exposed_buildings", 9.0),
            ("osu", "adm1", "A", "damaged_detected", 2.0),
            ("osu", "adm1", "A", "damaged_extrapolated", np.nan),
        ]
    )
    gate = compare.gate(compare.compare_units(ours, GOLD))
    assert gate["metric"].unique().tolist() == ["exposed_buildings"]
    assert gate[["ours", "gold"]].values.tolist() == [[9.0, 10.0]]


def test_todays_any_overlap_rule_counts_a_touching_neighbour(compare):
    walls = gpd.GeoDataFrame(
        {"id": ["b0", "b1"]},
        geometry=[box(X0, Y0, X0 + 10, Y0 + 10), box(X0 + 10, Y0, X0 + 20, Y0 + 10)],
        crs=UTM,
    ).to_crs(4326)
    delivered = gpd.GeoDataFrame(
        {"row": [0]}, geometry=[box(X0, Y0, X0 + 10, Y0 + 10)], crs=UTM
    ).to_crs(4326)
    found = compare.any_overlap(delivered, walls)
    assert sorted(found["id"]) == ["b0", "b1"]  # the generic rule gives b0 only
