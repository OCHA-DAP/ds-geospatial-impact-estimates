"""Normalise: a delivery's file, turned by its specification into one table of marked rows.
Every file is a small one made by the builders in conftest.py; each specification is written out
here, so these tests do not depend on how a specification is built."""

import hashlib

import pytest

from gie.delivery import normalise


def spec_for(path, damage, *, ids=None, analysed=None, layer=None):
    data = path.read_bytes()
    return {
        "version": 1,
        "event": "open-a",
        "file": {
            "source": "stored",
            "path": f"kept/{path.name}",
            "layer": layer or path.stem,
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        },
        "kind": "building_polygons",
        "damage": damage,
        "analysed": analysed or {"mode": "not_stated"},
        "relation": {"how": "starts"},
        "ids": ids,
    }


def values(column, damaged=(), not_damaged=(), not_assessed=()):
    return {
        "mode": "values",
        "column": column,
        "damaged": list(damaged),
        "not_damaged": list(not_damaged),
        "not_assessed": list(not_assessed),
        "missing": "not_assessed",
    }


def marks(rows):
    return list(rows.sort_values("row")["damage"])


def test_a_changed_file_stops_before_anything_is_read(make):
    path = make.buildings("b.gpkg", n=4, columns={"grade": ["a", "b", "a", "b"]})
    spec = spec_for(path, values("grade", damaged=["a"], not_damaged=["b"]))
    for key, other in (("sha256", "00" * 32), ("bytes", 1)):
        changed = {**spec, "file": {**spec["file"], key: other}}
        with pytest.raises(normalise.NormaliseError, match="changed since it was read"):
            normalise.normalise(changed, path)


def test_values_are_marked_as_the_specification_says(make):
    grades = ["Destroyed", "Severe damage", "No visible damage", "Severe damage"]
    path = make.buildings("b.gpkg", n=4, columns={"grade": grades})
    spec = spec_for(
        path,
        values("grade", damaged=["Destroyed", "Severe damage"], not_damaged=["No visible damage"]),
    )
    rows = normalise.normalise(spec, path)
    assert marks(rows) == ["damaged", "damaged", "not_damaged", "damaged"]
    assert list(rows.columns) == ["row", "damage", "ref_id", "geometry"]
    assert rows.crs.to_epsg() == 4326


def test_numbers_are_matched_the_way_the_reading_writes_them(make):
    path = make.buildings("b.gpkg", n=4, columns={"flag": [1.0, 0.0, 1.0, 0.0]})
    spec = spec_for(path, values("flag", damaged=["1"], not_damaged=["0"]))
    assert marks(normalise.normalise(spec, path)) == [
        "damaged",
        "not_damaged",
        "damaged",
        "not_damaged",
    ]


def test_a_missing_value_is_not_assessed(make):
    path = make.buildings("b.gpkg", n=3, columns={"grade": ["a", None, "b"]})
    spec = spec_for(path, values("grade", damaged=["a"], not_damaged=["b"]))
    assert marks(normalise.normalise(spec, path)) == ["damaged", "not_assessed", "not_damaged"]


@pytest.mark.parametrize(
    "when, expected",
    [
        ("at_least", ["not_damaged", "damaged", "damaged", "not_assessed"]),
        ("at_most", ["damaged", "damaged", "not_damaged", "not_assessed"]),
    ],
)
def test_a_threshold_counts_its_boundary(make, when, expected):
    path = make.buildings("b.gpkg", n=4, columns={"score": [0.2, 0.5, 0.51, None]})
    damage = {
        "mode": "threshold",
        "column": "score",
        "threshold": 0.5,
        "damaged_when": when,
        "missing": "not_assessed",
    }
    assert marks(normalise.normalise(spec_for(path, damage), path)) == expected


def test_every_row_is_damaged(make):
    path = make.buildings("b.gpkg", n=5)
    rows = normalise.normalise(spec_for(path, {"mode": "every_row"}), path)
    assert marks(rows) == ["damaged"] * 5


def test_a_value_the_specification_does_not_mark_stops(make):
    path = make.buildings("b.gpkg", n=3, columns={"grade": ["a", "b", "c"]})
    spec = spec_for(path, values("grade", damaged=["a"], not_damaged=["b"]))
    with pytest.raises(normalise.NormaliseError, match="c.*grade"):
        normalise.normalise(spec, path)


def test_a_missing_damage_column_stops(make):
    path = make.buildings("b.gpkg", n=3, columns={"grade": ["a", "b", "a"]})
    spec = spec_for(path, values("damage", damaged=["a"], not_damaged=["b"]))
    with pytest.raises(normalise.NormaliseError, match="no column named damage"):
        normalise.normalise(spec, path)


def test_a_missing_layer_stops(make):
    path = make.buildings("b.gpkg", n=3)
    spec = spec_for(path, {"mode": "every_row"}, layer="other")
    with pytest.raises(normalise.NormaliseError, match="no layer named other"):
        normalise.normalise(spec, path)


def test_reference_ids_are_text(make):
    path = make.buildings("b.gpkg", n=3, columns={"ref": [101.0, 102.0, None]})
    rows = normalise.normalise(spec_for(path, {"mode": "every_row"}, ids={"column": "ref"}), path)
    assert list(rows.sort_values("row")["ref_id"]) == ["101", "102", None]


def test_rows_without_ids_have_none(make):
    path = make.buildings("b.gpkg", n=2)
    rows = normalise.normalise(spec_for(path, {"mode": "every_row"}), path)
    assert list(rows["ref_id"]) == [None, None]


def test_the_area_file_becomes_its_polygons_in_degrees(make):
    product = make.buildings("b.gpkg", n=3)
    area = make.area("aoi.geojson", around="buildings")
    data = area.read_bytes()
    analysed = {
        "mode": "area_file",
        "source": "stored",
        "path": "kept/aoi.geojson",
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    spec = spec_for(product, {"mode": "every_row"}, analysed=analysed)
    shapes = normalise.normalise_area(spec, area)
    assert shapes.crs.to_epsg() == 4326 and len(shapes) == 1
    assert set(shapes.geom_type) <= {"Polygon", "MultiPolygon"}
    with pytest.raises(normalise.NormaliseError, match="changed since it was read"):
        normalise.normalise_area(spec, product)  # not the area file the specification names
