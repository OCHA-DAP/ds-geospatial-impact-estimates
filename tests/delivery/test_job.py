"""The job's own logic, on a registry folder kept in a temporary directory: which deliveries
are taken, what the work list may say, and what is stored and stated for each outcome.
No storage, no network, no provider's file. Every name here is made up."""

import json

import pytest

from gie.delivery import job
from gie.delivery.registry import FolderRegistry

EVENT = "20260624-ve-earthquake-rehearsal"
LINK = "https://data.humdata.org/dataset/sample-damage-assessment/resource/11111111-2222-3333-4444-555555555555"
ANSWERS = {
    "event": EVENT,
    "damage": {
        "mode": "values",
        "column": "damage_class",
        "damaged": ["destroyed"],
        "not_damaged": ["none"],
        "not_assessed": [],
    },
    "analysed": {"mode": "rows"},
    "relation": {"how": "starts"},
}
FIRST = f"2026-12-10/sample_institute_{EVENT}_2026-12-10T10-00-00-000Z.json"
SECOND = f"2026-12-10/example_lab_{EVENT}_2026-12-10T11-00-00-000Z.json"
LONG_FORM = f"2026-12-03/sample_institute_{EVENT}_2026-12-03T10-00-00-000Z.json"
NOW = "2026-12-10T12:00:00+00:00"


def short_form(slug: str, link: str = LINK) -> dict:
    return {
        "received_at": "2026-12-10T10:00:00.000Z",
        "submitted_by": f"person@{slug}.example",
        "organisation": {"slug": slug, "name": slug.replace("_", " ").title()},
        "form": {
            "version": 2,
            "event": EVENT,
            "url": link,
            "extent_url": "",
            "answers": ANSWERS,
            "typed": {"link": link},
        },
    }


@pytest.fixture
def registry(tmp_path):
    reg = FolderRegistry(tmp_path)
    reg.put(FIRST, short_form("sample_institute"))
    reg.put(SECOND, short_form("example_lab"))
    # none of these is a delivery the job may take
    reg.put(
        LONG_FORM,
        {
            "received_at": "x",
            "organisation": {"slug": "sample_institute"},
            "form": {"event": EVENT, "product": "Damage points"},
        },
    )
    reg.put("_organisations/sample_institute.json", {"organisation": {"slug": "sample_institute"}})
    reg.put(f"_reviews/{FIRST}", {"delivery": FIRST, "decisions": []})
    reg.put(
        "_contracts/sample_institute.json", {"organisation": "sample_institute", "contract": None}
    )
    return reg


def state_of(registry, delivery):
    record = registry.get(job.state_path(delivery))
    return record["states"][-1] if record else None


def test_plan_takes_the_short_form_deliveries_nothing_has_taken(registry):
    worklist = job.plan(registry, run="run-1", now=NOW)
    assert worklist == [
        {"n": 1, "link": LINK, "answers": ANSWERS},
        {"n": 2, "link": LINK, "answers": ANSWERS},
    ]
    assert state_of(registry, SECOND) == {"state": "checking", "at": NOW, "run": "run-1"}
    assert state_of(registry, LONG_FORM) is None  # a long-form record has no answers to check
    # the private half: which number is which delivery, kept in the folder and nowhere else
    # (oldest first, so that no delivery waits behind a later one)
    assert registry.get("_runs/run-1.json") == {"run": "run-1", "taken": {"1": FIRST, "2": SECOND}}


def test_the_work_list_names_nobody(registry):
    text = json.dumps(job.plan(registry, run="run-1", now=NOW))
    for private in (
        "sample_institute",
        "example_lab",
        "Sample Institute",
        "person@",
        "2026-12-10/",
        "submitted_by",
    ):
        assert private not in text


def test_plan_leaves_alone_what_has_an_outcome_and_retakes_what_a_dead_run_left_checking(registry):
    job.plan(
        registry, run="run-1", now=NOW
    )  # both are now "checking"; run-1 dies and never records
    done = registry.get(job.state_path(SECOND))
    done["states"].append({"state": "checked", "at": NOW, "run": "run-1"})
    registry.put(job.state_path(SECOND), done)
    # SECOND has an outcome. FIRST is still "checking": only one run exists at a time, so the
    # run that took it is dead, and the next run takes it again.
    assert job.plan(registry, run="run-2", now=NOW) == [{"n": 1, "link": LINK, "answers": ANSWERS}]
    assert registry.get("_runs/run-2.json")["taken"] == {"1": FIRST}
    assert [s["state"] for s in registry.get(job.state_path(FIRST))["states"]] == [
        "checking",
        "checking",
    ]


def test_an_error_of_ours_is_tried_again_at_most_three_times(registry):
    for run in ("run-1", "run-2", "run-3"):
        assert len(job.plan(registry, run=run, now=NOW)) == 2
        job.record(
            registry, run=run, results={}, now=NOW
        )  # nothing came back from the reading part
    assert job.plan(registry, run="run-4", now=NOW) == []  # it stays "something failed on our side"
    assert state_of(registry, FIRST)["state"] == "error"


def test_nothing_waiting_is_an_empty_list_not_an_error(tmp_path):
    reg = FolderRegistry(tmp_path)
    assert job.plan(reg, run="run-1", now=NOW) == []
    assert reg.get("_runs/run-1.json") == {"run": "run-1", "taken": {}}


def test_a_short_form_record_without_a_link_or_answers_is_stated_as_our_error_and_not_taken(
    registry,
):
    broken = short_form("sample_institute")
    del broken["form"]["answers"]
    registry.put(FIRST, broken)
    assert [item["n"] for item in job.plan(registry, run="run-1", now=NOW)] == [1]
    assert state_of(registry, FIRST)["state"] == "error"
    assert "no link or no answers" in state_of(registry, FIRST)["reason"]


def test_answers_that_fit_are_stored_with_the_reading_beside_the_delivery(registry):
    job.plan(registry, run="run-1", now=NOW)
    job.record(
        registry,
        run="run-1",
        results={
            1: {"outcome": "fits", "reading": {"file": {"name": "a.gpkg"}}, "spec": {"version": 1}},
            2: {"outcome": "fits", "reading": {"file": {"name": "b.gpkg"}}, "spec": {"version": 1}},
        },
        now=NOW,
    )
    work = job.work_path(FIRST)
    assert work == f"_work/2026-12-10/sample_institute_{EVENT}_2026-12-10T10-00-00-000Z"
    assert registry.get(f"{work}/reading.json") == {"file": {"name": "a.gpkg"}}
    assert registry.get(f"{work}/spec.json") == {"version": 1}
    assert state_of(registry, FIRST) == {"state": "checked", "at": NOW, "run": "run-1"}
    assert registry.get(FIRST) == short_form(
        "sample_institute"
    )  # the delivery itself is never rewritten


def test_a_refusal_is_a_state_with_its_reason_and_no_specification(registry):
    job.plan(registry, run="run-1", now=NOW)
    job.record(
        registry,
        run="run-1",
        results={
            1: {
                "outcome": "could_not_be_processed",
                "reason": "the file has no column named damage_class",
                "reading": {"layers": []},
            },
            2: {
                "outcome": "could_not_be_read",
                "reason": "totals per district, no shapes",
                "reading": {"refused": {}},
            },
        },
        now=NOW,
    )
    assert state_of(registry, SECOND) == {
        "state": "could_not_be_read",
        "at": NOW,
        "run": "run-1",
        "reason": "totals per district, no shapes",
    }
    assert state_of(registry, FIRST)["state"] == "could_not_be_processed"
    assert state_of(registry, FIRST)["reason"] == "the file has no column named damage_class"
    assert registry.get(f"{job.work_path(FIRST)}/reading.json") == {
        "layers": []
    }  # kept: it shows why
    assert registry.get(f"{job.work_path(FIRST)}/spec.json") is None


def test_a_taken_delivery_with_no_result_is_our_error_never_left_checking(registry):
    job.plan(registry, run="run-1", now=NOW)
    job.record(
        registry,
        run="run-1",
        results={1: {"outcome": "error", "reason": "ReadFailed: HDX answered 503"}},
        now=NOW,
    )
    assert state_of(registry, FIRST) == {
        "state": "error",
        "at": NOW,
        "run": "run-1",
        "reason": "ReadFailed: HDX answered 503",
    }
    assert state_of(registry, SECOND)["state"] == "error"  # number 2 came back with nothing
    assert "did not finish" in state_of(registry, SECOND)["reason"]


def test_record_stops_on_what_it_cannot_place(registry):
    job.plan(registry, run="run-1", now=NOW)
    with pytest.raises(job.JobError, match="run-9"):  # a run this folder never planned
        job.record(registry, run="run-9", results={}, now=NOW)
    with pytest.raises(
        job.JobError, match="number 7"
    ):  # a result for a number the run did not hand out
        job.record(
            registry,
            run="run-1",
            results={7: {"outcome": "fits", "reading": {}, "spec": {}}},
            now=NOW,
        )
    with pytest.raises(job.JobError, match="outcome"):
        job.record(registry, run="run-1", results={1: {"outcome": "probably fine"}}, now=NOW)


def test_check_one_turns_a_reading_and_the_answers_into_an_outcome():
    item = {"n": 1, "link": LINK, "answers": ANSWERS}
    refused = {"version": 1, "refused": {"reason": "totals per district, no shapes"}, "file": {}}
    assert job.check_one(item, read=lambda link: refused, build=None) == {
        "outcome": "could_not_be_read",
        "reason": "totals per district, no shapes",
        "reading": refused,
    }

    reading = {"version": 1, "refused": None, "layers": [{}]}

    def no_such_column(reading_, answers):
        raise job.specification.SpecificationError("the file has no column named damage_class")

    got = job.check_one(item, read=lambda link: reading, build=no_such_column)
    assert got == {
        "outcome": "could_not_be_processed",
        "reason": "the file has no column named damage_class",
        "reading": reading,
    }

    got = job.check_one(
        item, read=lambda link: reading, build=lambda r, a: {"version": 1, "event": a["event"]}
    )
    assert got == {"outcome": "fits", "reading": reading, "spec": {"version": 1, "event": EVENT}}

    def reader_broke(link):
        raise job.ReadFailed("the reading process wrote no reading")

    got = job.check_one(item, read=reader_broke, build=None)
    assert got == {"outcome": "error", "reason": "the reading process wrote no reading"}

    def a_bug(link):
        raise KeyError("layers")

    with pytest.raises(
        KeyError
    ):  # anything else is a bug: it stops the part, it is not dressed as an outcome
        job.check_one(item, read=a_bug, build=None)


def test_a_reading_of_another_version_is_our_error_never_the_providers():
    # the reader and the specification come from one checkout, so this is a mistake of ours;
    # specification.build words it for whoever runs the commands by hand
    item = {"n": 1, "link": LINK, "answers": ANSWERS}
    old = {"version": job.specification.READING_VERSION + 1, "refused": None}
    got = job.check_one(item, read=lambda link: old, build=job.specification.build)
    assert got["outcome"] == "error"
    assert "version" in got["reason"]


# ---- corrections (ADR-0055): a delivery whose correction was accepted is out of the job's work

CORRECTION = f"2026-12-10/sample_institute_{EVENT}_2026-12-10T11-30-00-000Z.json"


def _correction_of(registry, delivery, *statuses):
    record = short_form("sample_institute")
    record["form"]["corrects"] = delivery
    registry.put(CORRECTION, record)
    if statuses:
        decisions = [{"status": s, "by": "reviewer@example.org", "at": NOW} for s in statuses]
        registry.put(f"_reviews/{CORRECTION}", {"delivery": CORRECTION, "decisions": decisions})


def test_plan_leaves_out_a_delivery_whose_correction_was_accepted(registry):
    _correction_of(registry, FIRST, "accepted")
    taken = job.plan(registry, run="run-1", now=NOW)
    assert len(taken) == 2
    run = registry.get("_runs/run-1.json")
    assert sorted(run["taken"].values()) == sorted([SECOND, CORRECTION])
    assert run["left_out"] == {FIRST: CORRECTION}  # why it was not taken, in the run's record
    assert state_of(registry, FIRST) is None  # nothing is written on the delivery itself


def test_until_its_correction_is_accepted_a_delivery_is_still_taken(registry):
    for statuses in ((), ("returned",)):
        _correction_of(registry, FIRST, *statuses)
        job.plan(registry, run=f"run-{len(statuses)}", now=NOW)
        assert state_of(registry, FIRST)["state"] == "checking"
        assert "left_out" not in registry.get(f"_runs/run-{len(statuses)}.json")
        # as if nothing had taken it, for the next round
        registry.put(job.state_path(FIRST), {"delivery": FIRST, "states": []})


def test_a_broken_correction_is_stated_as_an_error_and_the_job_goes_on(registry):
    _correction_of(registry, SECOND, "accepted")  # SECOND is example_lab's: not theirs to correct
    job.plan(registry, run="run-1", now=NOW)
    run = registry.get("_runs/run-1.json")
    assert sorted(run["taken"].values()) == sorted([FIRST, SECOND])  # the others go on
    assert state_of(registry, CORRECTION)["state"] == "error"
    assert "another organisation" in state_of(registry, CORRECTION)["reason"]
    assert "another organisation" in run["broken"][CORRECTION]


def test_a_correction_of_a_record_that_names_no_organisation_is_stated_as_an_error(registry):
    odd = short_form("sample_institute")
    odd["organisation"] = "sample_institute"  # a string where a record belongs
    registry.put(FIRST, odd)
    _correction_of(registry, FIRST, "accepted")
    job.plan(registry, run="run-1", now=NOW)
    assert "names no organisation" in state_of(registry, CORRECTION)["reason"]


def test_a_correction_whose_review_record_is_malformed_is_stated_as_an_error(registry):
    _correction_of(registry, FIRST)
    registry.put(f"_reviews/{CORRECTION}", {"delivery": CORRECTION, "decisions": []})
    job.plan(registry, run="run-1", now=NOW)
    assert state_of(registry, CORRECTION)["state"] == "error"
    assert state_of(registry, FIRST)["state"] == "checking"  # it replaced nothing


def test_a_replaced_delivery_a_dead_run_left_checking_is_taken_again(registry):
    # never left saying it is being checked: it is checked, and has its outcome like any other
    job.plan(registry, run="run-1", now=NOW)  # takes FIRST and SECOND, and dies
    _correction_of(registry, FIRST, "accepted")
    job.plan(registry, run="run-2", now=NOW)
    run = registry.get("_runs/run-2.json")
    assert FIRST in run["taken"].values() and FIRST not in run.get("left_out", {})


def test_a_delivery_counts_again_when_its_accepted_correction_is_returned(registry):
    _correction_of(registry, FIRST, "accepted", "returned")
    job.plan(registry, run="run-1", now=NOW)
    assert state_of(registry, FIRST)["state"] == "checking"


def test_a_replaced_delivery_that_has_its_outcome_is_not_listed_as_left_out(registry):
    done = {"delivery": FIRST, "states": [{"state": "checked", "at": NOW, "run": "run-0"}]}
    registry.put(job.state_path(FIRST), done)
    _correction_of(registry, FIRST, "accepted")
    job.plan(registry, run="run-1", now=NOW)
    assert "left_out" not in registry.get("_runs/run-1.json")  # only what it would have taken
