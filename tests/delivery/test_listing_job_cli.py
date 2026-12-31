"""The command line in pipelines/listing_job.py, by hand on a folder: no storage, no network.
The reader and HDX's search are stood in for; what is tested is what each part is allowed to
hold, what it prints (the workflow's log is public), and how the run ends."""

import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

from gie.delivery.registry import KEY_VARIABLE, FolderRegistry
from tests.delivery.test_listing_job import EVENTS, a_dataset, a_file, a_listing, link, rid

SCRIPT = Path(__file__).resolve().parents[2] / "pipelines" / "listing_job.py"


@pytest.fixture(scope="module")
def cli():
    spec = importlib.util.spec_from_file_location("listing_job_cli", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def folder(cli, tmp_path, monkeypatch):
    # a developer's shell holds storage keys; these tests start from a shell that holds none
    for name in [n for n in os.environ if n.startswith((KEY_VARIABLE, "DSCI_AZ_BLOB_"))]:
        monkeypatch.delenv(name)
    registry = FolderRegistry(tmp_path / "registry")
    registry.put("_hdx_organisations.json", {"organisations": ["sample_lab"]})
    registry.put(
        "_organisations/sample_lab.json",
        {"organisation": {"slug": "sample_lab"}, "hdx": {"organisation": "sample-lab"}},
    )
    found = [a_dataset([a_file(1, "buildings.gpkg"), a_file(2, "aoi.geojson")])]
    monkeypatch.setattr(cli.hdx, "organisation_datasets", lambda name, countries: found)
    monkeypatch.setattr(cli, "open_events", lambda: EVENTS)
    return tmp_path


def planned(cli, folder):
    worklist = folder / "worklist.json"
    args = ["plan", "--run", "r1", "--worklist", str(worklist)]
    assert cli.main([*args, "--folder", str(folder / "registry")]) == 0
    return worklist


def test_plan_writes_a_work_list_and_prints_counts_that_name_no_organisation(cli, folder, capsys):
    worklist = planned(cli, folder)
    assert json.loads(worklist.read_text()) == [
        {"n": 1, "link": link(1)},
        {"n": 2, "link": link(2)},
    ]
    said = capsys.readouterr().out
    assert "2 files taken" in said and "1 organisation asked about" in said
    assert "1 event that takes deliveries" in said
    assert "sample" not in said  # neither our key for the organisation nor its name on HDX


def test_read_runs_the_reader_and_prints_the_outcome_and_nothing_from_the_file(
    cli, folder, monkeypatch, capsys
):
    worklist = planned(cli, folder)
    calls = []

    def run(cmd, **kw):
        calls.append((cmd, kw))
        n = 1 if rid(1) in cmd[3] else 2
        if n == 1:
            Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps(a_listing(1)))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.CompletedProcess(cmd, 1, "", "Traceback\nRuntimeError: disk full")

    monkeypatch.setattr(cli.subprocess, "run", run)
    out = folder / "results"
    assert cli.main(["read", "--worklist", str(worklist), "--out", str(out)]) == 0
    assert calls[0][0][2:4] == ["layers", link(1)]
    assert set(calls[0][1]["env"]) <= {"PATH", "HOME"}  # nothing else of this shell goes in
    assert json.loads((out / "1.json").read_text())["outcome"] == "listed"
    assert json.loads((out / "2.json").read_text()) == {
        "outcome": "error",
        "reason": "RuntimeError: disk full",
    }
    said = capsys.readouterr().out
    assert "number 1: listed" in said and "number 2: error" in said
    assert "buildings" not in said and "disk full" not in said


def test_read_refuses_to_start_while_it_holds_a_storage_key(cli, folder, monkeypatch, capsys):
    worklist = planned(cli, folder)
    monkeypatch.setenv(KEY_VARIABLE, "sig=made-up")
    assert cli.main(["read", "--worklist", str(worklist), "--out", str(folder / "results")]) == 2
    assert "must hold no storage key" in capsys.readouterr().err
    assert not (folder / "results").exists()


def test_record_stores_the_listings_and_ends_red_when_a_file_failed(cli, folder, capsys):
    planned(cli, folder)
    results = folder / "results"
    results.mkdir()
    (results / "1.json").write_text(json.dumps({"outcome": "listed", "listing": a_listing(1)}))
    args = ["record", "--run", "r1", "--results", str(results)]
    # number 2 came back with nothing: an error of ours, and the failed run is what says so
    assert cli.main([*args, "--folder", str(folder / "registry")]) == 1
    assert "1 done, 1 failed" in capsys.readouterr().out
    registry = FolderRegistry(folder / "registry")
    assert registry.get(f"_listings/{rid(1)}.json")["listing"]["layers"][0]["name"] == "buildings"
    assert registry.get(f"_listings/{rid(2)}.json")["state"] == "failed"


def test_the_open_events_are_the_ones_that_take_deliveries_with_countries_as_hdx_names_them(cli):
    pytest.importorskip("pycountry")  # in the job's dependency group
    from gie.events import Event

    def event(event_id, status, countries, onset="2026-06-24"):
        return Event(event_id, event_id, "earthquake", onset, countries, [0, 0, 1, 1], status)

    events = {
        "a": event("a", "rehearsal", ["VE"]),
        "b": event("b", "closed", ["CO"]),
        "c": event("c", "active", ["CO", "VE"], onset="2025-01-10"),
    }
    assert cli.open_events(events) == [
        {"id": "a", "countries": ["ven"], "onset": "2026-06-24"},
        {"id": "c", "countries": ["col", "ven"], "onset": "2025-01-10"},
    ]
    with pytest.raises(ValueError, match="XX"):
        cli.open_events({"d": event("d", "active", ["XX"])})


def test_plan_and_record_need_the_folders_key_or_a_folder(cli, folder, capsys):
    assert cli.main(["plan", "--run", "r1", "--worklist", str(folder / "w.json")]) == 2
    assert KEY_VARIABLE in capsys.readouterr().err
