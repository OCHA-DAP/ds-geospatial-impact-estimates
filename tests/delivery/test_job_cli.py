"""The command line in pipelines/delivery_job.py, by hand on a folder: no storage, no network.
The reader itself is stood in for; what is tested is what each part is allowed to hold, what it
prints (the workflow's log is public), and how the run ends."""

import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

from gie.delivery.registry import KEY_VARIABLE, FolderRegistry
from tests.delivery.samples import READING
from tests.delivery.test_job import ANSWERS, EVENT, FIRST, LINK, short_form

SCRIPT = Path(__file__).resolve().parents[2] / "pipelines" / "delivery_job.py"


@pytest.fixture(scope="module")
def cli():
    spec = importlib.util.spec_from_file_location("delivery_job_cli", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def folder(tmp_path, monkeypatch):
    # a developer's shell holds storage keys; these tests start from a shell that holds none
    for name in [n for n in os.environ if n.startswith((KEY_VARIABLE, "DSCI_AZ_BLOB_"))]:
        monkeypatch.delenv(name)
    registry = FolderRegistry(tmp_path / "registry")
    registry.put(FIRST, short_form("sample_institute"))
    return tmp_path


def state(folder):
    return FolderRegistry(folder / "registry").get(f"_states/{FIRST}")["states"][-1]


def test_plan_writes_a_work_list_that_names_nobody_and_prints_only_a_count(cli, folder, capsys):
    worklist = folder / "worklist.json"
    assert (
        cli.main(
            [
                "plan",
                "--run",
                "r1",
                "--worklist",
                str(worklist),
                "--folder",
                str(folder / "registry"),
            ]
        )
        == 0
    )
    assert json.loads(worklist.read_text()) == [{"n": 1, "link": LINK, "answers": ANSWERS}]
    printed = capsys.readouterr()
    assert "1 delivery taken" in printed.out
    assert "sample_institute" not in printed.out + printed.err + worklist.read_text()


def test_check_runs_the_reader_and_prints_the_outcome_but_never_the_reason(
    cli, folder, monkeypatch, capsys
):
    worklist = folder / "worklist.json"
    cli.main(
        ["plan", "--run", "r1", "--worklist", str(worklist), "--folder", str(folder / "registry")]
    )
    capsys.readouterr()
    calls = []

    def run(cmd, **kw):  # the reader's own command line, stood in for
        calls.append((cmd, kw))
        Path(cmd[cmd.index("--out") + 1]).write_text(
            json.dumps(READING)
        )  # a real reading, of a file with other columns
        return subprocess.CompletedProcess(cmd, 0, "a summary that names a column\n", "")

    monkeypatch.setattr(cli.subprocess, "run", run)
    assert cli.main(["check", "--worklist", str(worklist), "--out", str(folder / "results")]) == 0
    cmd, kw = calls[0]
    assert cmd[1:3] == [str(cli.DELIVERY), "read"] and LINK in cmd
    assert set(kw["env"]) <= {"PATH", "HOME"}  # nothing else of this shell reaches the reader
    result = json.loads((folder / "results" / "1.json").read_text())
    assert (
        result["outcome"] == "could_not_be_processed"
    )  # the answers do not fit the stand-in reading
    assert result["reason"]  # said in the result, which only the recording part and the folder see
    printed = capsys.readouterr()
    assert (
        printed.out.strip() == "number 1: could_not_be_processed"
    )  # the reason holds what the file says: not for a public log
    assert result["reason"] not in printed.out + printed.err


def test_check_refuses_to_start_while_it_holds_a_storage_key(cli, folder, monkeypatch, capsys):
    worklist = folder / "worklist.json"
    worklist.write_text(json.dumps([{"n": 1, "link": LINK, "answers": ANSWERS}]))
    for name in (KEY_VARIABLE, "DSCI_AZ_BLOB_DEV_SAS"):
        monkeypatch.setenv(name, "sig=not-a-real-key")
        assert (
            cli.main(["check", "--worklist", str(worklist), "--out", str(folder / "results")]) == 2
        )
        assert name in capsys.readouterr().err
        monkeypatch.delenv(name)
    assert not (folder / "results").exists()


def test_a_reader_that_fails_is_our_error_for_that_delivery_and_the_run_ends_red(
    cli, folder, monkeypatch, capsys
):
    registry, worklist, results = (
        str(folder / "registry"),
        folder / "worklist.json",
        folder / "results",
    )
    cli.main(["plan", "--run", "r1", "--worklist", str(worklist), "--folder", registry])
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(
            cmd, 1, "", "Traceback\nOSError: no route to HDX\n"
        ),
    )
    assert (
        cli.main(["check", "--worklist", str(worklist), "--out", str(results)]) == 0
    )  # the part did its work: the outcome is recorded next
    assert (
        cli.main(["record", "--run", "r1", "--results", str(results), "--folder", registry]) == 1
    )  # red: a person has to look
    assert state(folder)["state"] == "error"
    assert "OSError: no route to HDX" in state(folder)["reason"]
    assert "1 error" in capsys.readouterr().out


def test_record_stores_a_refusal_and_ends_green(cli, folder, capsys):
    registry, worklist, results = (
        str(folder / "registry"),
        folder / "worklist.json",
        folder / "results",
    )
    cli.main(["plan", "--run", "r1", "--worklist", str(worklist), "--folder", registry])
    results.mkdir()
    (results / "1.json").write_text(
        json.dumps(
            {
                "outcome": "could_not_be_processed",
                "reason": "the file has no column named damage_class",
                "reading": {"layers": []},
            }
        )
    )
    assert cli.main(["record", "--run", "r1", "--results", str(results), "--folder", registry]) == 0
    assert state(folder) == {
        "state": "could_not_be_processed",
        "at": state(folder)["at"],
        "run": "r1",
        "reason": "the file has no column named damage_class",
    }
    assert "sample_institute" not in capsys.readouterr().out


def test_plan_and_record_need_the_folders_key_or_a_folder(cli, folder, capsys):
    assert cli.main(["plan", "--run", "r1", "--worklist", str(folder / "w.json")]) == 2
    assert KEY_VARIABLE in capsys.readouterr().err
    assert not (folder / "w.json").exists()
    assert EVENT  # (imported for the fixtures above)


def test_one_delivery_that_trips_a_bug_does_not_sink_the_others(cli, folder, monkeypatch, capsys):
    worklist, results = folder / "worklist.json", folder / "results"
    items = [{"n": n, "link": LINK, "answers": ANSWERS} for n in (1, 2, 3)]
    worklist.write_text(json.dumps(items))

    def check_one(item, *, read, build):
        if item["n"] == 2:
            raise KeyError("layers")  # a bug of ours, met on one delivery's file
        return {"outcome": "fits", "reading": {}, "spec": {}}

    monkeypatch.setattr(cli.job, "check_one", check_one)
    assert cli.main(["check", "--worklist", str(worklist), "--out", str(results)]) == 0
    got = {n: json.loads((results / f"{n}.json").read_text()) for n in (1, 2, 3)}
    assert [got[n]["outcome"] for n in (1, 2, 3)] == ["fits", "error", "fits"]
    assert got[2]["reason"] == "KeyError: 'layers'"  # kept for the maintainer, in the folder
    printed = capsys.readouterr()
    assert printed.out.splitlines() == ["number 1: fits", "number 2: error", "number 3: fits"]


def test_plan_counts_what_it_left_out_and_never_names_it(cli, folder, capsys):
    # a correction of another organisation's delivery: stated as an error, counted in the log
    registry = FolderRegistry(folder / "registry")
    theirs = FIRST.replace("sample_institute", "example_lab")
    registry.put(theirs, short_form("example_lab"))
    fix = FIRST.replace("T10-00", "T11-30")
    record = short_form("sample_institute")
    record["form"]["corrects"] = theirs
    registry.put(fix, record)
    worklist = folder / "worklist.json"
    args = [
        "plan",
        "--run",
        "r1",
        "--worklist",
        str(worklist),
        "--folder",
        str(folder / "registry"),
    ]
    assert cli.main(args) == 0
    printed = capsys.readouterr()
    assert "1 correction that names no usable delivery, stated as an error" in printed.out
    for name in ("sample_institute", "example_lab", "another organisation"):
        assert name not in printed.out + printed.err


def test_check_tells_the_reader_which_area_file_the_provider_named(
    cli, folder, monkeypatch, capsys
):
    area = "0000aaaa-0000-4000-8000-000000000002"
    registry = FolderRegistry(folder / "registry")
    record = registry.get(FIRST)
    record["form"]["answers"]["analysed"] = {"mode": "area_file", "hdx_resource": area}
    registry.put(FIRST, record)
    worklist = folder / "worklist.json"
    cli.main(
        ["plan", "--run", "r1", "--worklist", str(worklist), "--folder", str(folder / "registry")]
    )
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps(READING))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(cli.subprocess, "run", run)
    assert cli.main(["check", "--worklist", str(worklist), "--out", str(folder / "results")]) == 0
    assert calls[0][calls[0].index("--area") + 1] == area


def test_check_tells_the_reader_which_layers_the_provider_picked(cli, folder, monkeypatch):
    rid = "0000aaaa-0000-4000-8000-000000000002"
    registry = FolderRegistry(folder / "registry")
    record = registry.get(FIRST)
    record["form"]["answers"]["layer"] = {"member": "shapes/b.shp", "name": "b"}
    record["form"]["answers"]["analysed"] = {
        "mode": "area_file",
        "hdx_resource": rid,
        "member": None,
        "layer": "aoi",
    }
    registry.put(FIRST, record)
    worklist = folder / "worklist.json"
    cli.main(
        ["plan", "--run", "r1", "--worklist", str(worklist), "--folder", str(folder / "registry")]
    )
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps(READING))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(cli.subprocess, "run", run)
    assert cli.main(["check", "--worklist", str(worklist), "--out", str(folder / "results")]) == 0
    cmd = calls[0]
    for flag, value in (
        ("--layer", "b"),
        ("--member", "shapes/b.shp"),
        ("--area", rid),
        ("--area-layer", "aoi"),
    ):
        assert cmd[cmd.index(flag) + 1] == value
    assert "--area-member" not in cmd  # not in a zip: nothing is passed for it
