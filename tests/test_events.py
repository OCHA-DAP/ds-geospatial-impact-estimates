"""Registry loading + validation. Uses tmp_path fixtures — never the real events.yaml,
except one smoke test that the checked-in registry is itself valid."""

import pytest

from gie import events


VALID = """\
events:
  - event_id: 20260624-ve-earthquake
    name: Venezuela earthquake
    hazard: earthquake
    onset: 2026-06-24
    countries: [VE]
    bbox: [-68.2, 9.9, -66.0, 11.2]
    status: active
    external_ids:
      cems_activation: EMSR884
  - event_id: 20260812-co-earthquake
    name: Colombia earthquake
    hazard: earthquake
    onset: 2026-08-12
    countries: [CO]
    bbox: [-75.0, 4.0, -72.0, 8.0]
    status: active
"""


def _write(tmp_path, text):
    p = tmp_path / "events.yaml"
    p.write_text(text)
    return p


def test_load_valid_registry(tmp_path):
    evs = events.load_events(_write(tmp_path, VALID))
    assert set(evs) == {"20260624-ve-earthquake", "20260812-co-earthquake"}
    ve = evs["20260624-ve-earthquake"]
    assert ve.countries == ["VE"]
    assert ve.external_ids["cems_activation"] == "EMSR884"
    assert evs["20260812-co-earthquake"].external_ids == {}


def test_duplicate_event_id_raises(tmp_path):
    dup = VALID.replace("20260812-co-earthquake", "20260624-ve-earthquake")
    with pytest.raises(events.EventRegistryError, match="duplicate"):
        events.load_events(_write(tmp_path, dup))


def test_missing_required_field_raises(tmp_path):
    broken = VALID.replace("    hazard: earthquake\n", "", 1)
    with pytest.raises(events.EventRegistryError, match="hazard"):
        events.load_events(_write(tmp_path, broken))


def test_bad_status_raises(tmp_path):
    broken = VALID.replace("status: active", "status: ongoing", 1)
    with pytest.raises(events.EventRegistryError, match="status"):
        events.load_events(_write(tmp_path, broken))


def test_bad_bbox_raises(tmp_path):
    broken = VALID.replace("[-68.2, 9.9, -66.0, 11.2]", "[-68.2, 9.9]")
    with pytest.raises(events.EventRegistryError, match="bbox"):
        events.load_events(_write(tmp_path, broken))


def test_unknown_event_id_raises_naming_registry(tmp_path):
    p = _write(tmp_path, VALID)
    with pytest.raises(events.EventRegistryError, match="20260101-xx-flood"):
        events.get_event("20260101-xx-flood", path=p)


def test_events_to_json_sorted_newest_first(tmp_path):
    import json

    evs = events.load_events(_write(tmp_path, VALID))
    out = json.loads(events.events_to_json(evs))
    assert [e["event_id"] for e in out["events"]] == [
        "20260812-co-earthquake",
        "20260624-ve-earthquake",
    ]


def test_checked_in_registry_is_valid():
    evs = events.load_events()  # the real events.yaml
    assert "20260624-ve-earthquake" in evs


# Rehearsal events (ADR-0048). These guard the one promise a rehearsal makes: it never reaches
# published data. promote.py decides what to hold back with exactly these helpers.

REHEARSAL = VALID + """\
  - event_id: 20260624-ve-earthquake-rehearsal
    name: Venezuela rehearsal
    hazard: earthquake
    onset: 2026-06-24
    countries: [VE]
    bbox: [-68.2, 9.9, -66.0, 11.2]
    status: rehearsal
"""


def test_rehearsal_is_a_status_and_only_such_events_are_held_back(tmp_path):
    evs = events.load_events(_write(tmp_path, REHEARSAL))
    assert events.rehearsal_ids(evs) == {"20260624-ve-earthquake-rehearsal"}
    assert events.rehearsal_ids(events.load_events(_write(tmp_path, VALID))) == set()


def test_served_registry_names_the_same_rehearsals(tmp_path):
    served = events.events_to_json(events.load_events(_write(tmp_path, REHEARSAL)))
    assert events.rehearsal_ids_served(served) == {"20260624-ve-earthquake-rehearsal"}
    assert events.rehearsal_ids_served(served.encode()) == {"20260624-ve-earthquake-rehearsal"}
    with pytest.raises(events.EventRegistryError, match="events.json"):
        events.rehearsal_ids_served("[]")  # not a registry: refuse, do not read it as "no rehearsals"


def test_is_event_path_matches_whole_partitions_only():
    held = {"20260624-ve-earthquake-rehearsal"}
    inside = "proj/platinum/event=20260624-ve-earthquake-rehearsal/meta/sources.json"
    assert events.is_event_path(inside, held)
    # the real event shares the rehearsal's prefix and must still be published
    assert not events.is_event_path("proj/platinum/event=20260624-ve-earthquake/meta/sources.json", held)
    assert not events.is_event_path("proj/platinum/events.json", held)
    # and the other way round: holding the real id would not hold the rehearsal
    assert not events.is_event_path(inside, {"20260624-ve-earthquake"})


def test_without_events_drops_the_rehearsal_and_keeps_the_rest_in_order(tmp_path):
    import json

    served = events.events_to_json(events.load_events(_write(tmp_path, REHEARSAL)))
    published = json.loads(events.without_events(served, {"20260624-ve-earthquake-rehearsal"}))
    assert [e["event_id"] for e in published["events"]] == ["20260812-co-earthquake", "20260624-ve-earthquake"]
    assert json.loads(events.without_events(served, set())) == json.loads(served)


def test_checked_in_rehearsal_event_is_marked_rehearsal():
    # If this event's status is ever changed to active or closed, the next promote publishes it.
    evs = events.load_events()
    assert evs["20260624-ve-earthquake-rehearsal"].status == events.REHEARSAL


def test_an_event_records_its_overture_release(tmp_path):
    with_release = VALID.replace(
        "    status: active\n", '    status: active\n    overture_release: "2026-06-17.0"\n', 1
    )
    evs = events.load_events(_write(tmp_path, with_release))
    assert evs["20260624-ve-earthquake"].overture_release == "2026-06-17.0"
    assert evs["20260812-co-earthquake"].overture_release is None  # an event without one
    assert '"overture_release": "2026-06-17.0"' in events.events_to_json(evs)


def test_an_overture_release_must_be_written_as_text(tmp_path):
    # unquoted, YAML reads 2026-06-17 as a date, and a release name is not a date
    unquoted = "    status: active\n    overture_release: 2026-06-17\n"
    dated = VALID.replace("    status: active\n", unquoted, 1)
    with pytest.raises(events.EventRegistryError, match="overture_release"):
        events.load_events(_write(tmp_path, dated))


def test_checked_in_events_record_the_release_their_buildings_come_from():
    evs = events.load_events()
    venezuela, colombia = "20260624-ve-earthquake", "20260810-co-earthquake"
    for event_id in (venezuela, colombia, f"{venezuela}-rehearsal"):
        assert evs[event_id].overture_release == "2026-06-17.0"
