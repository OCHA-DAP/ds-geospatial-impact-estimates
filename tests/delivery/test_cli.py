"""The command line in pipelines/delivery.py: `read` and `specify`."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.delivery.samples import ANSWERS, LINK, READING, REFUSED_READING

SCRIPT = Path(__file__).resolve().parents[2] / "pipelines" / "delivery.py"


@pytest.fixture(scope="module")
def delivery():
    spec = importlib.util.spec_from_file_location("delivery_cli", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_read_starts_the_reading_in_a_separate_process_with_an_empty_environment(
    delivery, monkeypatch, tmp_path, capsys
):
    calls = {}

    def run(cmd, **kw):
        calls.update(cmd=cmd, **kw)
        Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps(REFUSED_READING))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(delivery.subprocess, "run", run)
    assert delivery.main(["read", LINK, "--out", str(tmp_path / "r.json")]) == 0
    assert calls["cmd"][:2] == [sys.executable, "-I"]
    assert calls["env"] == delivery.child_environment()
    assert set(calls["env"]) == {"GDAL_SKIP"}  # nothing of this shell goes in
    assert "--in-this-process" in calls["cmd"] and LINK in calls["cmd"]
    assert "Could not be read" in capsys.readouterr().out  # the parent prints what the child found


def test_read_in_this_process_writes_the_reading_and_prints_the_summary(
    delivery, monkeypatch, tmp_path, capsys
):
    monkeypatch.setattr(delivery.reading, "read", lambda link: REFUSED_READING)
    out = tmp_path / "r.json"
    assert delivery.main(["read", LINK, "--in-this-process", "--out", str(out)]) == 0
    assert json.loads(out.read_text()) == REFUSED_READING
    assert "Could not be read" in capsys.readouterr().out


def test_a_failed_child_is_an_error_not_a_refusal(delivery, monkeypatch, tmp_path, capsys):
    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, "", "Traceback\nRuntimeError: disk full")

    monkeypatch.setattr(delivery.subprocess, "run", run)
    assert delivery.main(["read", LINK, "--out", str(tmp_path / "r.json")]) == 1
    captured = capsys.readouterr()
    assert "RuntimeError: disk full" in captured.err
    assert "Could not be read" not in captured.out


def test_the_real_child_process_runs_with_an_empty_environment_and_writes_a_reading(
    delivery, tmp_path, capsys
):
    # no stand-in: a link that is refused before any network call goes through the real child
    out = tmp_path / "r.json"
    assert delivery.main(["read", "https://example.org/not-on-hdx", "--out", str(out)]) == 0
    assert json.loads(out.read_text())["refused"]["rule"] == "hdx"
    assert "not a link to a file on HDX" in capsys.readouterr().out


def test_specify_writes_the_specification_or_says_what_does_not_fit(delivery, tmp_path, capsys):
    reading_file, answers_file, out = tmp_path / "r.json", tmp_path / "a.json", tmp_path / "s.json"
    reading_file.write_text(json.dumps(READING))
    answers_file.write_text(json.dumps(ANSWERS))
    args = ["specify", "--reading", str(reading_file), "--answers", str(answers_file)]
    assert delivery.main([*args, "--out", str(out)]) == 0
    assert json.loads(out.read_text())["file"]["sha256"] == READING["file"]["sha256"]

    answers_file.write_text(json.dumps({**ANSWERS, "event": "closed-a"}))
    assert delivery.main(args) == 1
    assert "not an event that takes deliveries" in capsys.readouterr().err


def test_the_reading_process_has_only_the_drivers_it_needs_and_nothing_of_this_shell(
    delivery, monkeypatch
):
    """What the process that opens a provider's file is started with, checked from inside it."""
    from gie.delivery import facts

    monkeypatch.setenv("A_KEY_OF_THIS_SHELL", "must not reach the reading process")
    probe = (
        "import json, os, sys; import gie.delivery.reading; import pyogrio; "
        "print(json.dumps({'drivers': sorted(pyogrio.list_drivers()), 'env': sorted(os.environ), "
        "'modules': [m for m in ('gie.config', 'dotenv') if m in sys.modules]}))"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", probe],
        env=delivery.child_environment(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr[-400:]
    inside = json.loads(done.stdout.strip().splitlines()[-1])
    # a file's content cannot choose a driver that is not there
    assert set(inside["drivers"]) == set(facts.ALLOWED_DRIVERS)
    # nothing of this shell is in it: not the key planted above, not the search path
    assert "A_KEY_OF_THIS_SHELL" in os.environ
    assert not {"A_KEY_OF_THIS_SHELL", "PATH", "HOME"} & set(inside["env"])
    # importing the reader pulls in neither the pipeline's settings nor the .env loader
    assert inside["modules"] == []


# read-stored: a reading of a copy kept in storage, also in the separate process


def test_read_stored_starts_a_separate_process_with_an_empty_environment(
    delivery, monkeypatch, make, tmp_path
):
    path = make.buildings("b.gpkg", n=10)
    calls = {}

    def run(cmd, **kw):
        calls.update(cmd=cmd, **kw)
        Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps(REFUSED_READING))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(delivery.subprocess, "run", run)
    args = ["read-stored", "--file", str(path), "--name", "bronze/b.gpkg"]
    assert delivery.main([*args, "--out", str(tmp_path / "r.json")]) == 0
    assert calls["cmd"][:2] == [sys.executable, "-I"]
    assert calls["env"] == delivery.child_environment()
    assert "--in-this-process" in calls["cmd"]


def test_read_stored_in_the_real_child_writes_the_reading(delivery, make, tmp_path):
    path = make.buildings("b.gpkg", n=60, columns={"damaged": [0, 1] * 30})
    area = make.area("aoi.geojson", around="buildings")
    out = tmp_path / "r.json"
    args = ["read-stored", "--file", str(path), "--name", "bronze/x/b.gpkg"]
    args += ["--area", f"{area}=bronze/x/aoi.geojson", "--out", str(out)]
    assert delivery.main(args) == 0
    r = json.loads(out.read_text())
    assert r["file"]["source"] == "stored" and r["file"]["path"] == "bronze/x/b.gpkg"
    assert r["proposals"]["analysed"]["area_file"]["path"] == "bronze/x/aoi.geojson"


# normalise: the first part of the generic step, also in the separate process


def normalise_files(make, tmp_path, sha256=None):
    from tests.delivery.test_normalise import spec_for, values

    path = make.buildings("b.gpkg", n=4, columns={"grade": ["a", "b", None, "a"]})
    spec = spec_for(path, values("grade", damaged=["a"], not_damaged=["b"]))
    if sha256:
        spec["file"]["sha256"] = sha256
    spec_file = tmp_path / "spec.json"
    spec_file.write_text(json.dumps(spec))
    return path, spec_file


def test_normalise_starts_a_separate_process_with_an_empty_environment(
    delivery, monkeypatch, make, tmp_path
):
    path, spec_file = normalise_files(make, tmp_path)
    calls = {}

    def run(cmd, **kw):
        calls.update(cmd=cmd, **kw)
        return subprocess.CompletedProcess(cmd, 0, '{"rows": 4}', "")

    monkeypatch.setattr(delivery.subprocess, "run", run)
    out = tmp_path / "out"
    args = ["normalise", "--spec", str(spec_file), "--file", str(path), "--out", str(out)]
    assert delivery.main(args) == 0
    assert calls["cmd"][:2] == [sys.executable, "-I"]
    assert calls["env"] == delivery.child_environment()
    assert "--in-this-process" in calls["cmd"]


def test_normalise_in_the_real_child_writes_the_marked_rows(delivery, make, tmp_path, capsys):
    import geopandas as gpd

    path, spec_file = normalise_files(make, tmp_path)
    out = tmp_path / "out"
    args = ["normalise", "--spec", str(spec_file), "--file", str(path), "--out", str(out)]
    assert delivery.main(args) == 0
    rows = gpd.read_parquet(out / "delivered.parquet").sort_values("row")
    assert list(rows["damage"]) == ["damaged", "not_damaged", "not_assessed", "damaged"]
    assert json.loads(capsys.readouterr().out)["marks"] == {
        "damaged": 2,
        "not_damaged": 1,
        "not_assessed": 1,
    }


def test_normalise_says_why_it_stopped(delivery, make, tmp_path, capsys):
    path, spec_file = normalise_files(make, tmp_path, sha256="00" * 32)
    out = tmp_path / "out"
    args = ["normalise", "--spec", str(spec_file), "--file", str(path), "--out", str(out)]
    assert delivery.main(args) == 1
    assert "changed since it was read" in capsys.readouterr().err
    assert not (out / "delivered.parquet").exists()


def test_layers_starts_the_listing_in_a_separate_process_with_an_empty_environment(
    delivery, monkeypatch, tmp_path, capsys
):
    calls = {}
    refused = {
        "version": 1,
        "file": {},
        "refused": {"reason": "not a link to a file on HDX", "rule": "hdx"},
        "layers": [],
    }

    def run(cmd, **kw):
        calls.update(cmd=cmd, **kw)
        Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps(refused))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(delivery.subprocess, "run", run)
    assert delivery.main(["layers", LINK, "--out", str(tmp_path / "l.json")]) == 0
    assert calls["cmd"][:2] == [sys.executable, "-I"]
    assert calls["cmd"][3] == "layers" and "--in-this-process" in calls["cmd"]
    assert set(calls["env"]) == {"GDAL_SKIP"}  # nothing of this shell goes in
    assert "Could not be read" in capsys.readouterr().out


def test_layers_hands_its_size_limit_to_the_process_that_opens_the_file(
    delivery, monkeypatch, tmp_path
):
    calls = {}

    def run(cmd, **kw):
        calls.update(cmd=cmd)
        listed = {"version": 1, "file": {}, "refused": {"reason": "x", "rule": "hdx"}, "layers": []}
        Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps(listed))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(delivery.subprocess, "run", run)
    args = ["layers", LINK, "--max-bytes", "50000000", "--out", str(tmp_path / "l.json")]
    assert delivery.main(args) == 0
    at = calls["cmd"].index("--max-bytes")
    assert calls["cmd"][at + 1] == "50000000"

    seen = {}
    monkeypatch.setattr(
        delivery.listing, "read", lambda link, max_bytes: seen.update(n=max_bytes) or listed_none()
    )
    assert delivery.main([*args, "--in-this-process"]) == 0
    assert seen == {"n": 50000000}


def listed_none():
    return {"version": 1, "file": {}, "refused": {"reason": "x", "rule": "hdx"}, "layers": []}


def test_a_failed_listing_child_is_an_error_not_a_refusal(delivery, monkeypatch, tmp_path, capsys):
    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, "", "Traceback\nRuntimeError: disk full")

    monkeypatch.setattr(delivery.subprocess, "run", run)
    assert delivery.main(["layers", LINK, "--out", str(tmp_path / "l.json")]) == 1
    captured = capsys.readouterr()
    assert "The listing failed" in captured.err and "RuntimeError: disk full" in captured.err


def test_the_real_listing_child_runs_isolated_and_writes_a_listing(delivery, tmp_path, capsys):
    # no stand-in: a link that is refused before any network call goes through the real child
    out = tmp_path / "l.json"
    assert delivery.main(["layers", "https://example.org/not-on-hdx", "--out", str(out)]) == 0
    assert json.loads(out.read_text()) == {
        "version": 1,
        "file": {},
        "refused": json.loads(out.read_text())["refused"],
        "layers": [],
    }
    assert json.loads(out.read_text())["refused"]["rule"] == "hdx"


def test_read_hands_the_area_file_the_provider_named_to_the_process_that_reads(
    delivery, monkeypatch, tmp_path
):
    area = "0000aaaa-0000-4000-8000-000000000002"
    calls = {}

    def run(cmd, **kw):
        calls.update(cmd=cmd)
        Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps(REFUSED_READING))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(delivery.subprocess, "run", run)
    args = ["read", LINK, "--area", area, "--out", str(tmp_path / "r.json")]
    assert delivery.main(args) == 0
    assert calls["cmd"][calls["cmd"].index("--area") + 1] == area

    seen = {}
    monkeypatch.setattr(
        delivery.reading, "read", lambda link, area: seen.update(area=area) or REFUSED_READING
    )
    assert delivery.main([*args, "--in-this-process"]) == 0
    assert seen == {"area": area}


def test_read_hands_every_pick_to_the_process_that_reads(delivery, monkeypatch, tmp_path):
    picks = {
        "--area": "0000aaaa-0000-4000-8000-000000000002",
        "--layer": "buildings",
        "--member": "shapes/buildings.shp",
        "--area-layer": "aoi",
        "--area-member": "aoi.geojson",
    }
    calls = {}

    def run(cmd, **kw):
        calls.update(cmd=cmd)
        Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps(REFUSED_READING))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(delivery.subprocess, "run", run)
    flags = [part for pair in picks.items() for part in pair]
    args = ["read", LINK, *flags, "--out", str(tmp_path / "r.json")]
    assert delivery.main(args) == 0
    for flag, value in picks.items():
        assert calls["cmd"][calls["cmd"].index(flag) + 1] == value

    seen = {}
    monkeypatch.setattr(
        delivery.reading, "read", lambda link, **picked: seen.update(picked) or REFUSED_READING
    )
    assert delivery.main([*args, "--in-this-process"]) == 0
    assert seen == {
        "area": picks["--area"],
        "layer": "buildings",
        "member": "shapes/buildings.shp",
        "area_layer": "aoi",
        "area_member": "aoi.geojson",
    }
