"""A provider's answers, checked against the reading. Pure: a hand-written reading, no files."""

import copy

import pytest

from gie.delivery import specification
from tests.delivery.samples import ANSWERS, AREA_ID, DID, READING, RID


def values(**marks):
    return {"mode": "values", "column": "damaged", **marks}


def threshold(column, value, when="at_least"):
    return {"mode": "threshold", "column": column, "threshold": value, "damaged_when": when}


def test_the_specification_has_exactly_its_keys_and_copies_the_checksums():
    s = specification.build(READING, ANSWERS)
    assert set(s) == {"version", "event", "file", "kind", "damage", "analysed", "replaces"}
    assert (s["version"], s["event"], s["kind"], s["replaces"]) == (
        1,
        "open-a",
        "building_polygons",
        None,
    )
    assert s["file"] == {
        "hdx_dataset": DID,
        "hdx_resource": RID,
        "layer": "buildings",
        "bytes": 1234,
        "sha256": "ab" * 32,
    }
    assert s["analysed"] == {
        "mode": "area_file",
        "hdx_dataset": DID,
        "hdx_resource": AREA_ID,
        "bytes": 99,
        "sha256": "cd" * 32,
    }
    # a row with no value in the damage column is not assessed: a fixed rule, written down
    assert s["damage"] == {
        "mode": "values",
        "column": "damaged",
        "damaged": ["1"],
        "not_damaged": ["0"],
        "not_assessed": ["unknown"],
        "missing": "not_assessed",
    }
    specification.check(s, READING)


@pytest.mark.parametrize(
    "change, message",
    [
        ({"event": "closed-a"}, "not an event that takes deliveries"),
        ({"damage": {**values(), "column": "nope"}}, "no column named nope"),
        (
            {"damage": values(damaged=["1"], not_damaged=["0"], not_assessed=[])},
            "unknown is not marked",
        ),
        (
            {"damage": values(damaged=["1", "0"], not_damaged=["0"], not_assessed=["unknown"])},
            "0 is marked twice",
        ),
        (
            {"damage": values(damaged=["1", "9"], not_damaged=["0"], not_assessed=["unknown"])},
            "9 is not a value of damaged",
        ),
        ({"damage": {**values(), "column": "score"}}, "score does not list its values"),
        ({"damage": threshold("damaged", 1)}, "damaged has no numeric range"),
        ({"damage": threshold("score", "high")}, "threshold must be a number"),
        ({"damage": threshold("score", True)}, "threshold must be a number"),
        ({"damage": threshold("score", float("nan"))}, "threshold must be a number"),
        ({"damage": threshold("score", 0.5, when="sometimes")}, "damaged_when must be"),
        ({"damage": {"mode": "magic"}}, "damage mode must be"),
        (
            {
                "analysed": {
                    "mode": "area_file",
                    "hdx_resource": "ffffffff-0000-4000-8000-000000000009",
                }
            },
            "not one of the area files found",
        ),
        ({"analysed": {"mode": "somewhere"}}, "analysed mode must be"),
        (
            {"damage": {"mode": "every_row"}, "analysed": {"mode": "rows"}},
            "cannot also be the analysed set",
        ),
        ({"replaces": 7}, "replaces must be"),
    ],
)
def test_an_answer_that_does_not_fit_the_reading_is_refused_and_says_why(change, message):
    with pytest.raises(specification.SpecificationError, match=message):
        specification.build(READING, {**ANSWERS, **change})


def test_a_refused_reading_or_another_version_cannot_be_specified():
    refused = {
        **READING,
        "refused": {"reason": "grid cells", "rule": "kind cells"},
        "proposals": None,
    }
    with pytest.raises(specification.SpecificationError, match="was refused: grid cells"):
        specification.build(refused, ANSWERS)
    with pytest.raises(specification.SpecificationError, match="version 2"):
        specification.build({**READING, "version": 2}, ANSWERS)


def test_a_specification_does_not_belong_to_a_reading_of_another_file():
    s = specification.build(READING, ANSWERS)
    other = {**READING, "file": {**READING["file"], "sha256": "ef" * 32}}
    with pytest.raises(specification.SpecificationError, match="different file"):
        specification.check(s, other)


def test_a_specification_does_not_belong_to_a_reading_that_lacks_its_column():
    s = specification.build(READING, ANSWERS)
    without = copy.deepcopy(READING)
    without["layers"][0]["columns"] = [
        c for c in without["layers"][0]["columns"] if c["name"] != "damaged"
    ]
    with pytest.raises(specification.SpecificationError, match="no column named damaged"):
        specification.check(s, without)


def test_a_threshold_and_every_row_are_accepted_in_their_own_shape():
    t = specification.build(READING, {**ANSWERS, "damage": threshold("score", 0.5)})
    assert t["damage"] == {
        "mode": "threshold",
        "column": "score",
        "threshold": 0.5,
        "damaged_when": "at_least",
        "missing": "not_assessed",
    }
    answers = {**ANSWERS, "damage": {"mode": "every_row"}, "analysed": {"mode": "not_stated"}}
    e = specification.build(READING, answers)
    assert (e["damage"], e["analysed"]) == ({"mode": "every_row"}, {"mode": "not_stated"})
    rows = specification.build(READING, {**ANSWERS, "analysed": {"mode": "rows"}})
    assert rows["analysed"] == {"mode": "rows"}


def test_building_a_specification_changes_neither_the_reading_nor_the_answers():
    reading, answers = copy.deepcopy(READING), copy.deepcopy(ANSWERS)
    specification.build(reading, answers)["damage"]["damaged"].append("tampered")
    assert (reading, answers) == (READING, ANSWERS)
