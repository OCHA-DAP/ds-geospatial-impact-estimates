"""A provider's answers, checked against the reading. Pure: a hand-written reading, no files."""

import copy

import pytest

from gie.delivery import specification
from tests.delivery.samples import ANSWERS, AREA_ID, DID, READING, REFUSED_READING, RID


def values(**marks):
    return {"mode": "values", "column": "damaged", **marks}


def threshold(column, value, when="at_least"):
    return {"mode": "threshold", "column": column, "threshold": value, "damaged_when": when}


def test_the_specification_has_exactly_its_keys_and_copies_the_checksums():
    s = specification.build(READING, ANSWERS)
    assert set(s) == {"version", "event", "file", "kind", "damage", "analysed", "relation", "ids"}
    assert (s["version"], s["event"], s["kind"]) == (1, "open-a", "building_polygons")
    assert s["file"] == {
        "source": "hdx",
        "hdx_dataset": DID,
        "hdx_resource": RID,
        "layer": "buildings",
        "bytes": 1234,
        "sha256": "ab" * 32,
    }
    assert s["analysed"] == {
        "mode": "area_file",
        "source": "hdx",
        "hdx_dataset": DID,
        "hdx_resource": AREA_ID,
        "bytes": 99,
        "sha256": "cd" * 32,
    }
    assert s["ids"] is None  # the reader proposed no column of reference ids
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


# --- from the review of the whole branch, and from the versions design -----------------------


@pytest.mark.parametrize(
    "change, message",
    [
        ({"damage": threshold("score", 50)}, "outside the range of score"),
        ({"damage": threshold("score", -3)}, "outside the range of score"),
        (
            {"damage": values(damaged="10", not_damaged=[], not_assessed=["unknown"])},
            "must be a list",
        ),
        ({"damage": "damaged"}, "damage must be"),
        ({"analysed": "rows"}, "analysed must be"),
        (
            {
                "damage": values(damaged=["1", "0"], not_damaged=[], not_assessed=["unknown"]),
                "analysed": {"mode": "rows"},
            },
            "cannot also be the analysed set",
        ),
        ({"damage": {**values(), "column": "blank"}}, "every value of blank is missing"),
        ({"relation": {"how": "merges"}}, "relation must say"),
        ({"relation": {"how": "updates"}}, "needs the line"),
        ({"relation": {"how": "starts", "line": "2026-12-03/a_b_c.json"}}, "starts a line"),
        ({"relation": None}, "relation must say"),
    ],
)
def test_more_answers_that_cannot_be_right_are_refused(change, message):
    with pytest.raises(specification.SpecificationError, match=message):
        specification.build(READING, {**ANSWERS, **change})


def test_values_given_as_numbers_are_matched_the_way_the_reading_writes_them():
    answers = {
        **ANSWERS,
        "damage": values(damaged=[1.0], not_damaged=[0], not_assessed=["unknown"]),
    }
    s = specification.build(READING, answers)
    assert (s["damage"]["damaged"], s["damage"]["not_damaged"]) == (["1"], ["0"])


def test_the_relation_to_earlier_deliveries_is_carried_as_the_provider_stated_it():
    assert specification.build(READING, ANSWERS)["relation"] == {"how": "starts"}
    line = "2026-12-03/some_org_some_event_2026-12-03T10-00-00-000Z.json"
    for how in ("updates", "replaces"):
        s = specification.build(READING, {**ANSWERS, "relation": {"how": how, "line": line}})
        assert s["relation"] == {"how": how, "line": line}


# A file kept in storage (a copy an adapter reads), and the column of reference ids.

KEPT = "bronze/event=e/source=s/adm0=VE/buildings.gpkg"
KEPT_AREA = "bronze/event=e/source=s/adm0=VE/aoi.geojson"


def stored_reading():
    r = copy.deepcopy(READING)
    r["file"] = {
        "source": "stored",
        "path": KEPT,
        "name": "buildings.gpkg",
        "bytes": 1234,
        "sha256": "ab" * 32,
    }
    area = {"source": "stored", "path": KEPT_AREA, "name": "aoi.geojson", "bytes": 99}
    area["sha256"] = "cd" * 32
    r["proposals"]["analysed"].update(area_file=area, candidates=[area])
    return r


def with_id_column(r, proposed):
    r = copy.deepcopy(r)
    r["layers"][0]["columns"].append(
        {
            "name": "gers_id",
            "dtype": "object",
            "missing": 0,
            "distinct": 60,
            "values": None,
            "range": None,
            "unique": True,
            "id_like_share": 1.0,
        }
    )
    r["proposals"]["ids"]["column"] = proposed
    return r


def test_the_specification_carries_where_the_file_is_kept():
    answers = {**ANSWERS, "analysed": {"mode": "area_file", "path": KEPT_AREA}}
    s = specification.build(stored_reading(), answers)
    assert s["file"] == {
        "source": "stored",
        "path": KEPT,
        "layer": "buildings",
        "bytes": 1234,
        "sha256": "ab" * 32,
    }
    assert s["analysed"] == {
        "mode": "area_file",
        "source": "stored",
        "path": KEPT_AREA,
        "bytes": 99,
        "sha256": "cd" * 32,
    }


def test_ids_default_to_the_reader_proposal():
    s = specification.build(with_id_column(READING, "gers_id"), ANSWERS)
    assert s["ids"] == {"column": "gers_id"}


def test_the_answers_can_say_the_rows_carry_no_ids():
    s = specification.build(with_id_column(READING, "gers_id"), {**ANSWERS, "ids": None})
    assert s["ids"] is None


def test_an_id_column_that_is_not_in_the_file_is_refused():
    with pytest.raises(specification.SpecificationError, match="no column named nope"):
        specification.build(READING, {**ANSWERS, "ids": "nope"})


def test_check_refuses_a_stored_specification_for_a_different_file():
    answers = {**ANSWERS, "analysed": {"mode": "area_file", "path": KEPT_AREA}}
    s = specification.build(stored_reading(), answers)
    specification.check(s, stored_reading())  # the same kept file
    other = stored_reading()
    other["file"]["path"] = "bronze/event=e/source=s/adm0=VE/other.gpkg"
    with pytest.raises(specification.SpecificationError, match="different file"):
        specification.check(s, other)


def test_check_refuses_a_refused_reading_with_a_reason_not_a_crash():
    # a refused reading's file holds only its HDX id: no checksum, no dataset
    s = specification.build(READING, ANSWERS)
    with pytest.raises(specification.SpecificationError, match="different file"):
        specification.check(s, REFUSED_READING)
