"""The reader app (reader-app/app.py): a small web service that lists the layers of one HDX file
on request, by starting the same isolated command the listing job uses. The command is stood in
for here: what is tested is who may ask, what may be asked for, that one file is read at a time,
and that nothing of a failure reaches the caller. Every name is made up."""

import importlib.util
import io
import json
import os
import signal
import sys
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "reader-app" / "app.py"
KEY = "a-made-up-key-for-these-tests"
RID = "1b2c3d4e-0000-4000-8000-000000000001"
LISTING = {"version": 1, "file": {"hdx_resource": RID}, "refused": None, "layers": []}
# The isolated command as pipelines/delivery.py builds it, with the two places the app fills in.
TEMPLATE = {
    "command": [
        "python", "-I", "delivery.py", "layers", "LINK", "--in-this-process",
        "--out", "OUT", "--max-bytes", "50000000",
    ],
    "environment": {"GDAL_SKIP": "a,b"},
}  # fmt: skip


def load(monkeypatch, **settings):
    for name in ("READER_KEY", "READER_MAX_BYTES", "READER_TIMEOUT_S"):
        monkeypatch.delenv(name, raising=False)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    spec = importlib.util.spec_from_file_location("reader_app", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def reader(monkeypatch):
    return load(monkeypatch, READER_KEY=KEY)


def call(reader, path="/layers", query=f"dataset=some-dataset&resource={RID}", key=KEY):
    environ = {"REQUEST_METHOD": "GET", "PATH_INFO": path, "QUERY_STRING": query}
    if key is not None:
        environ["HTTP_X_READER_KEY"] = key
    got = {}

    def start_response(status, headers):
        got.update(status=int(status.split()[0]), headers=dict(headers))

    body = b"".join(reader.app(environ, start_response))
    return got["status"], json.loads(body)


def answering(reader, monkeypatch, code=0, listing=LISTING, text=None):
    calls = []

    def run(command, timeout, environment=None):
        calls.append((command, timeout, environment))
        out = Path(command[command.index("--out") + 1])
        if text is not None:
            out.write_text(text)
        elif listing is not None:
            out.write_text(json.dumps(listing))
        return code, "Traceback\nRuntimeError: a secret detail"

    monkeypatch.setattr(reader, "run", run)
    monkeypatch.setattr(reader, "template", lambda: TEMPLATE)
    return calls


def test_it_refuses_to_start_without_its_key(monkeypatch):
    with pytest.raises(RuntimeError, match="READER_KEY"):
        load(monkeypatch)


def test_the_home_page_answers_without_a_key_and_says_nothing(reader):
    status, body = call(reader, path="/", query="", key=None)
    assert status == 200 and body == {"ok": True}


def test_without_the_key_nothing_is_started(reader, monkeypatch):
    calls = answering(reader, monkeypatch)
    for key in (None, "", "wrong", KEY + "x"):
        status, body = call(reader, key=key)
        assert status == 401 and body == {"state": "refused", "why": "key"}
    assert calls == []


def test_only_a_dataset_name_and_a_file_id_can_be_asked_for(reader, monkeypatch):
    calls = answering(reader, monkeypatch)
    for query in (
        "",
        f"resource={RID}",
        "dataset=some-dataset&resource=not-an-id",
        f"dataset=../../etc&resource={RID}",
        f"dataset=https://example.org/x&resource={RID}",
        f"dataset=some-dataset&resource={RID}&resource={RID}",
    ):
        status, body = call(reader, query=query)
        assert status == 400 and body["state"] == "refused", query
    assert calls == []


def test_a_listing_comes_back_from_the_isolated_command_with_the_size_limit(reader, monkeypatch):
    calls = answering(reader, monkeypatch)
    status, body = call(reader)
    assert status == 200 and body["state"] == "done" and body["listing"] == LISTING
    command, timeout, environment = calls[0]
    # the isolated command itself: one start of Python per file, with nothing of this process
    assert command[:4] == ["python", "-I", "delivery.py", "layers"]
    assert command[4] == f"https://data.humdata.org/dataset/some-dataset/resource/{RID}"
    assert "LINK" not in command and "OUT" not in command
    assert environment == {"GDAL_SKIP": "a,b"}
    assert timeout == reader.TIMEOUT_S == 60 and reader.MAX_BYTES == 50000000


def test_the_isolated_command_is_the_one_the_listing_job_uses(reader):
    """Not a copy of it: the app asks pipelines/delivery.py for its own command and environment,
    so the reader here is isolated exactly as the job's is."""
    made = reader.template()
    command, environment = made["command"], made["environment"]
    assert command[1] == "-I" and command[2].endswith("pipelines/delivery.py")
    assert command[3:6] == ["layers", "LINK", "--in-this-process"]
    assert command[command.index("--out") + 1] == "OUT"
    assert command[command.index("--max-bytes") + 1] == str(reader.MAX_BYTES)
    assert set(environment) == {"GDAL_SKIP"} and "GPKG" not in environment["GDAL_SKIP"].split(",")
    assert reader.template() is made  # asked for once


def test_one_file_is_read_at_a_time_and_busy_is_not_failed(reader, monkeypatch):
    calls = answering(reader, monkeypatch)
    assert reader.BUSY.acquire(blocking=False)
    try:
        status, body = call(reader)
    finally:
        reader.BUSY.release()
    assert status == 429 and body == {"state": "busy"} and calls == []
    assert call(reader)[0] == 200  # and it is free again afterwards


def test_a_failure_says_that_it_failed_and_nothing_else(reader, monkeypatch, capsys):
    for kind in (
        {"code": 1, "listing": None},
        {"code": 0, "listing": None},  # ended well and wrote nothing
        {"code": 0, "text": "not json"},
        {"code": 0, "text": "[1, 2]"},
        {"code": 0, "text": json.dumps({"big": "x" * (reader.MAX_ANSWER_BYTES + 1)})},
    ):
        answering(reader, monkeypatch, **kind)
        status, body = call(reader)
        assert status == 502 and body == {"state": "failed"}, kind
    # what went wrong is in the app's own log, for us
    assert "RuntimeError: a secret detail" in capsys.readouterr().err
    assert reader.BUSY.acquire(blocking=False)  # a failure does not leave it busy
    reader.BUSY.release()


def test_a_reader_that_takes_too_long_is_stopped_and_said_to_have_timed_out(reader, monkeypatch):
    def run(command, timeout, environment=None):
        raise reader.TookTooLong()

    monkeypatch.setattr(reader, "run", run)
    monkeypatch.setattr(reader, "template", lambda: TEMPLATE)
    assert call(reader) == (504, {"state": "timeout"})


def test_run_stops_the_whole_process_group_when_the_time_is_up(reader, tmp_path):
    """The command starts a process of its own to open the file. Stopping only the command
    would leave that one running, holding memory on a shared machine."""
    marker = tmp_path / "grandchild.pid"
    inner = f"import os, time; open({str(marker)!r}, 'w').write(str(os.getpid())); time.sleep(60)"
    outer = (
        "import subprocess, sys, time; "
        f"subprocess.Popen([sys.executable, '-c', {inner!r}]); time.sleep(60)"
    )
    began = time.monotonic()
    with pytest.raises(reader.TookTooLong):
        reader.run([sys.executable, "-c", outer], timeout=2)
    assert time.monotonic() - began < 10
    pid = int(marker.read_text())
    for _ in range(50):  # gone, or a zombie that nothing waits for: either way it runs no more
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        os.kill(pid, signal.SIGKILL)
        raise AssertionError("the process the command started was still running")


def test_run_gives_the_command_nothing_of_this_process(reader, monkeypatch, tmp_path):
    monkeypatch.setenv("A_KEY_OF_THIS_PROCESS", "must not reach the reader")
    out = tmp_path / "env.json"
    probe = f"import json, os; open({str(out)!r}, 'w').write(json.dumps(sorted(os.environ)))"
    code, _ = reader.run([sys.executable, "-c", probe], timeout=20)
    assert code == 0
    names = json.loads(out.read_text())
    assert "A_KEY_OF_THIS_PROCESS" not in names and "READER_KEY" not in names
    assert set(names) <= {"PATH", "HOME", "LC_CTYPE", "__CF_USER_TEXT_ENCODING"}


def test_the_reader_is_started_with_an_interpreter_that_finds_its_libraries_when_isolated(
    reader, tmp_path
):
    """Some hosts hand a program its libraries through the environment, and the reader is
    started isolated, which leaves the environment out. There the reader gets an interpreter
    of its own that knows where the libraries are, and is isolated all the same."""
    libraries = tmp_path / "libraries"
    libraries.mkdir()
    (libraries / "only_by_the_environment.py").write_text("FOUND = True\n")
    needs = ("only_by_the_environment",)
    # this interpreter cannot import it when isolated, as on such a host
    assert reader.run([sys.executable, "-I", "-c", f"import {needs[0]}"], 30)[0] != 0
    python = reader.isolated_python(needs, libraries, tmp_path / "reader-python")
    assert python != sys.executable
    assert reader.run([python, "-I", "-c", f"import {needs[0]}"], 30)[0] == 0
    # made once: a second call hands back the same interpreter
    assert reader.isolated_python(needs, libraries, tmp_path / "reader-python") == python
    # where isolation already finds the libraries, nothing is made
    assert reader.isolated_python(("json",), libraries, tmp_path / "unused") == sys.executable
    assert not (tmp_path / "unused").exists()
    # and when even that does not help, it is an error with the reason, never a weaker reader
    with pytest.raises(RuntimeError, match="no_such_library"):
        reader.isolated_python(("no_such_library",), libraries, tmp_path / "other")


def test_check_reports_names_and_never_values(reader, monkeypatch):
    monkeypatch.setattr(reader, "isolated_python", lambda *a: sys.executable)
    status, body = call(reader, path="/check", query="")
    assert status == 200 and body["isolated_reader_starts"] is True
    assert body["libraries_load_in_seconds"] >= 0
    assert "READER_KEY" in body["settings"] and KEY not in json.dumps(body)
    assert call(reader, path="/check", query="", key=None)[0] == 401


def test_any_other_address_or_method_is_refused(reader):
    assert call(reader, path="/elsewhere")[0] == 404
    environ = {"REQUEST_METHOD": "POST", "PATH_INFO": "/layers", "wsgi.input": io.BytesIO(b"")}
    got = {}
    reader.app(environ, lambda status, headers: got.update(status=status))
    assert got["status"].startswith("405")
