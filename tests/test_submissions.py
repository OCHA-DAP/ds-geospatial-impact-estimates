"""What the pipeline reads from the provider registry. Pure functions on record fixtures;
no blob storage."""

import pytest

from gie import submissions

EVENT = "20260624-ve-earthquake-rehearsal"
PATH = f"2026-12-03/unosat_{EVENT}_2026-12-03T10-00-00-000Z.json"


def _record(slug="unosat", name="UNOSAT", event=EVENT):
    return {
        "received_at": "2026-12-03T10:00:00.000Z",
        "submitted_by": "provider@example.org",
        "organisation": {"slug": slug, "name": name},
        "form": {"event": event, "product": "Damage points", "url": "https://data.humdata.org/dataset/x"},
    }


def _review(*statuses):
    return {"delivery": PATH, "decisions": [{"status": s, "by": "reviewer@example.org", "at": f"2026-12-03T1{i}:00:00.000Z", "note": ""} for i, s in enumerate(statuses)]}


def test_no_review_record_means_awaiting_review():
    d = submissions.parse_delivery(PATH, _record(), None)
    assert (d.state, d.decided_at) == ("submitted", None)


def test_the_last_decision_is_the_state():
    assert submissions.parse_delivery(PATH, _record(), _review("accepted")).state == "accepted"
    # accepted, then returned: the pipeline must not process it
    d = submissions.parse_delivery(PATH, _record(), _review("accepted", "returned"))
    assert (d.state, d.decided_at) == ("returned", "2026-12-03T11:00:00.000Z")


def test_a_malformed_review_record_raises_instead_of_reading_as_unreviewed():
    for broken in ({}, {"decisions": []}, {"decisions": "accepted"}, {"decisions": [{"status": "published"}]}):
        with pytest.raises(submissions.SubmissionError, match="_reviews/"):
            submissions.parse_delivery(PATH, _record(), broken)


def test_a_malformed_delivery_raises_instead_of_being_skipped():
    with pytest.raises(submissions.SubmissionError, match="form.event"):
        submissions.parse_delivery(PATH, {"organisation": {"slug": "unosat"}, "form": {}}, None)
    with pytest.raises(submissions.SubmissionError, match="not a delivery record path"):
        submissions.parse_delivery("_organisations/unosat.json", _record(), None)


def test_a_short_form_record_is_read_like_any_other():
    # The record the short form writes (ADR-0051): the keys this module reads keep their names,
    # the answers sit beside them, and there is no product name.
    file = "https://data.humdata.org/dataset/sample-damage-assessment/resource/11111111-2222-3333-4444-555555555555"
    area = "https://data.humdata.org/dataset/sample-damage-assessment/resource/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    record = _record()
    record["form"] = {
        "version": 2,
        "event": EVENT,
        "url": file,
        "extent_url": area,
        "answers": {"event": EVENT, "damage": {"mode": "every_row"}, "analysed": {"mode": "area_file"}, "relation": {"how": "starts"}},
        "typed": {"link": file, "area": area},
    }
    d = submissions.parse_delivery(PATH, record, None)
    assert (d.event, d.url, d.extent_url, d.product, d.state) == (EVENT, file, area, "", "submitted")


def test_an_organisation_maps_to_its_source_and_an_unknown_one_is_kept_without_one():
    assert submissions.parse_delivery(PATH, _record(), None).source == "copernicus_ems"
    other = PATH.replace("unosat", "earth_observatory_of_singapore")
    d = submissions.parse_delivery(other, _record("earth_observatory_of_singapore", "Earth Observatory of Singapore"), _review("accepted"))
    assert (d.state, d.source) == ("accepted", None)  # accepted and visible, with no adapter to run it


def test_for_event_keeps_only_that_event_newest_first():
    older = submissions.parse_delivery(PATH, _record(), None)
    newer_path = PATH.replace("T10-", "T12-")
    newer = submissions.parse_delivery(newer_path, {**_record(), "received_at": "2026-12-03T12:00:00.000Z"}, None)
    real = PATH.replace(EVENT, "20260624-ve-earthquake")
    elsewhere = submissions.parse_delivery(real, _record(event="20260624-ve-earthquake"), None)
    assert [d.path for d in submissions.for_event([older, elsewhere, newer], EVENT)] == [newer_path, PATH]


def test_every_mapped_source_is_one_the_viewer_knows():
    # the nine Venezuela sources; a typo here would send a delivery to a source that does not exist
    assert set(submissions.SOURCE_OF.values()) == {
        "copernicus_ems", "microsoft", "disha", "osu", "hot_osm", "unep_debris", "impact_initiatives", "uh", "list",
    }
