"""The command line in pipelines/delivery.py: `read` and `specify`."""

import importlib.util
import json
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
    assert calls["env"] == {}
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
