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


# ---- corrections (ADR-0055): a delivery stops counting once a correction of it is accepted


def _at(time: str, slug: str = "unosat", event: str = EVENT) -> str:
    """A delivery's path, submitted on 3 December at `time` (HH-MM)."""
    return f"2026-12-03/{slug}_{event}_2026-12-03T{time}-00-000Z.json"


def _delivery(path, *statuses, corrects=None, slug="unosat", event=EVENT):
    record = _record(slug=slug, event=event)
    if corrects is not None:
        record["form"]["corrects"] = corrects
    return submissions.parse_delivery(path, record, _review(*statuses) if statuses else None)


def test_a_delivery_names_the_one_it_corrects():
    assert _delivery(_at("11-00"), corrects=_at("10-00")).corrects == _at("10-00")
    assert _delivery(_at("10-00")).corrects is None
    with pytest.raises(submissions.SubmissionError, match="corrects"):
        _delivery(_at("11-00"), corrects="_organisations/unosat.json")


def test_an_accepted_correction_takes_the_place_of_the_delivery_it_corrects():
    first = _delivery(_at("10-00"), "accepted")
    fix = _delivery(_at("11-00"), "accepted", corrects=first.path)
    assert submissions.corrected([first, fix]) == {first.path: fix.path}
    assert [d.path for d in submissions.accepted_for_event([first, fix], EVENT)] == [fix.path]


def test_until_its_correction_is_accepted_the_earlier_delivery_still_counts():
    first = _delivery(_at("10-00"), "accepted")
    for statuses in ((), ("returned",)):
        fix = _delivery(_at("11-00"), *statuses, corrects=first.path)
        assert submissions.corrected([first, fix]) == {}
        accepted = submissions.accepted_for_event([first, fix], EVENT)
        assert [d.path for d in accepted] == [first.path]


def test_the_newest_accepted_correction_in_a_chain_counts():
    # the first correction was returned, and corrected in turn: the second one counts, for both
    first = _delivery(_at("10-00"), "accepted")
    returned = _delivery(_at("11-00"), "returned", corrects=first.path)
    fix = _delivery(_at("12-00"), "accepted", corrects=returned.path)
    chain = [first, returned, fix]
    assert submissions.corrected(chain) == {first.path: fix.path, returned.path: fix.path}
    assert [d.path for d in submissions.accepted_for_event(chain, EVENT)] == [fix.path]


def test_of_two_corrections_of_one_delivery_only_the_newer_accepted_one_counts():
    # two corrections of the same delivery (two open pages, say): never both
    first = _delivery(_at("10-00"), "accepted")
    one, two = (_delivery(_at(t), "accepted", corrects=first.path) for t in ("11-00", "12-00"))
    assert submissions.corrected([first, one, two]) == {first.path: two.path, one.path: two.path}
    assert [d.path for d in submissions.accepted_for_event([first, one, two], EVENT)] == [two.path]


def test_a_newer_correction_waiting_for_review_is_not_left_out():
    first = _delivery(_at("10-00"), "accepted")
    fix = _delivery(_at("11-00"), "accepted", corrects=first.path)
    waiting = _delivery(_at("12-00"), corrects=fix.path)
    assert submissions.corrected([first, fix, waiting]) == {first.path: fix.path}


def test_a_correction_to_another_event_takes_the_delivery_out_of_its_event():
    other = "20260624-ve-earthquake"
    first = _delivery(_at("10-00"), "accepted")
    moved = _delivery(_at("11-00", event=other), "accepted", corrects=first.path, event=other)
    assert submissions.accepted_for_event([first, moved], EVENT) == []
    assert [d.path for d in submissions.accepted_for_event([first, moved], other)] == [moved.path]


def test_a_correction_must_name_an_earlier_delivery_of_its_own_organisation_in_the_registry():
    first = _delivery(_at("10-00"), "accepted")
    theirs = _delivery(_at("09-00", slug="disha"), "accepted", slug="disha")
    cases = {
        "not in the registry": _delivery(_at("11-00"), corrects=_at("08-00")),
        "another organisation": _delivery(_at("11-00"), corrects=theirs.path),
        "not earlier": _delivery(_at("09-30"), corrects=first.path),
    }
    for why, broken in cases.items():
        with pytest.raises(submissions.SubmissionError, match=why):
            submissions.corrected([first, theirs, broken])


def test_a_correction_that_names_itself_is_broken_not_a_loop():
    me = _at("10-00")
    out, broken = submissions.superseded({me: me}, {me: "unosat"}, {me})
    assert out == {} and "not earlier" in broken[me]


def test_a_correction_whose_records_name_no_organisation_is_broken():
    first, fix = _at("10-00"), _at("11-00")
    out, broken = submissions.superseded({fix: first}, {first: None, fix: "unosat"}, {fix})
    assert out == {} and "names no organisation" in broken[fix]


def test_two_corrections_in_the_same_millisecond_never_both_count():
    other = "20260624-ve-earthquake"
    first = _delivery(_at("10-00"), "accepted")
    one = _delivery(_at("11-00"), "accepted", corrects=first.path)
    two = _delivery(_at("11-00", event=other), "accepted", corrects=first.path, event=other)
    newer, older = max(one.path, two.path), min(one.path, two.path)  # the path breaks the tie
    assert submissions.corrected([first, one, two]) == {first.path: newer, older: newer}
