"""The reader app: lists the layers of one HDX file when asked, in seconds.

A try-out of one way to make a listing on request (ADR-0062, option 3). The listing job makes
listings ahead of time; this is for a file published minutes ago, which the job has not reached.

It opens nothing itself. For each request it starts the isolated process that
`pipelines/delivery.py layers` starts to open a file: the same command and the same environment,
which it asks that script for once (``template``). That process is given nothing of this one: no
setting, and so not this app's key either.

    GET /                                     {"ok": true}; no key. What a health check sees
    GET /layers?dataset=<name>&resource=<id>  the listing of one file on HDX
    GET /check                                whether the isolated reader starts here, and the
                                              NAMES of this app's settings

`/layers` and `/check` need the header `x-reader-key`. What comes back from `/layers`:

    200 {"state": "done", "listing": {...}, "seconds": 3.2, "peak_mb": 240}
        A file that cannot be read is done too: its listing says why.
    400 {"state": "refused", "why": ...}   not a dataset's name and a file's id
    401 {"state": "refused", "why": "key"}
    429 {"state": "busy"}                  another file is being read: ask again
    502 {"state": "failed"}                the reader failed. The reason is in this app's log
    504 {"state": "timeout"}               the reader was stopped after READER_TIMEOUT_S

It runs on a machine it shares, so it reads one file at a time, refuses a file over
READER_MAX_BYTES, and stops a reader that runs past READER_TIMEOUT_S. Its settings:

    READER_KEY         required: it refuses to start without it. It lets a caller ask for a
                       listing of a public file and nothing else
    READER_MAX_BYTES   default 50000000
    READER_TIMEOUT_S   default 60

Only the standard library is used here. The reader's own libraries load in the command.

The command starts the reader isolated (`python -I`), which leaves out everything the
environment adds. Some hosts hand a program its libraries through the environment
(PYTHONPATH). There the reader is started with an interpreter of its own, made once, whose own
library folder points at where the libraries are (``isolated_python``). The isolation is the
same; only where the libraries are found differs. `/check` says which interpreter is used.
"""

from __future__ import annotations

import hmac
import importlib.util
import json
import os
import re
import resource
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs

HDX = "https://data.humdata.org"
DELIVERY = Path(__file__).resolve().parent / "pipelines" / "delivery.py"
if not DELIVERY.exists():  # in the repository this file sits one folder below the root
    DELIVERY = Path(__file__).resolve().parents[1] / "pipelines" / "delivery.py"
_DATASET = re.compile(r"[a-z0-9][a-z0-9_-]{1,99}")
_RESOURCE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
MAX_ANSWER_BYTES = 2 * 2**20  # a listing is at most 1 MiB (gie.delivery.listing)

KEY = os.environ.get("READER_KEY", "")
if len(KEY) < 16:
    raise RuntimeError(
        "READER_KEY is not set, or is shorter than 16 characters: the reader app does not start "
        "without the key its callers send"
    )
MAX_BYTES = int(os.environ.get("READER_MAX_BYTES", "50000000"))
TIMEOUT_S = int(os.environ.get("READER_TIMEOUT_S", "60"))
BUSY = threading.Lock()  # one file at a time: this app runs as one process
NEEDS = ("gie.delivery.listing", "pyogrio")  # what the isolated reader has to be able to import
READER_PYTHON = Path(tempfile.gettempdir()) / "reader-python"
_MAKING = threading.Lock()


class TookTooLong(RuntimeError):
    """The command ran past its time and was stopped, with every process it started."""


def run(
    command: list[str], timeout: float, environment: dict[str, str] | None = None
) -> tuple[int, str]:
    """Run a command that is given nothing of this process, in a process group of its own:
    ``environment`` and nothing else, or only where programs are found when none is given.
    Returns its exit code and the last line it wrote as an error. Past ``timeout`` seconds the
    whole group is stopped, any process it started included."""
    if environment is None:
        environment = {name: os.environ[name] for name in ("PATH", "HOME") if name in os.environ}
    child = subprocess.Popen(
        command,
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        _, errors = child.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(child.pid, signal.SIGKILL)
        child.communicate()
        raise TookTooLong() from None
    return child.returncode, (errors.strip().splitlines() or [""])[-1]


def _libraries() -> Path:
    """The folder this process finds the reader's package in."""
    found = importlib.util.find_spec("gie")
    if found is None or not found.origin:
        raise RuntimeError("the gie package is not installed here: the reader cannot be started")
    return Path(found.origin).resolve().parents[1]


def isolated_python(
    needs: tuple[str, ...] = NEEDS, libraries: Path | None = None, made_at: Path = READER_PYTHON
) -> str:
    """The interpreter the reader is started with: one that can import ``needs`` when started
    isolated. This process's own, where that works. Where the libraries reach this process only
    through the environment, a virtual environment at ``made_at``, made once, whose library
    folder points at ``libraries``. An interpreter that still cannot import them is an error."""
    probe = ["-I", "-c", "import " + ", ".join(needs)]
    if run([sys.executable, *probe], 60)[0] == 0:
        return sys.executable
    python = made_at / "bin" / "python"
    with _MAKING:
        if not python.exists():
            code, last = run([sys.executable, "-m", "venv", "--without-pip", str(made_at)], 120)
            if code != 0:
                raise RuntimeError(f"an interpreter for the reader could not be made: {last}")
            where = libraries if libraries is not None else _libraries()
            version = f"python{sys.version_info.major}.{sys.version_info.minor}"
            pointer = made_at / "lib" / version / "site-packages" / "reader-libraries.pth"
            pointer.write_text(f"{where}\n")
    code, last = run([str(python), *probe], 60)
    if code != 0:
        raise RuntimeError(f"the isolated reader cannot find its libraries: {last}")
    return str(python)


_ASK = """
import importlib.util, json, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("delivery", sys.argv[1])
delivery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delivery)
made = {
    "command": delivery.child_command("LINK", Path("OUT"), "layers", int(sys.argv[2])),
    "environment": delivery.child_environment(),
}
Path(sys.argv[3]).write_text(json.dumps(made))
"""
_TEMPLATE: dict | None = None


def template() -> dict:
    """The isolated command and its environment, as pipelines/delivery.py builds them for the
    process that opens a file, with "LINK" and "OUT" where the link and the result's path go.
    Asked for once: it costs one loading of the reader's libraries. Not copied here, so that
    the reader this app starts is isolated exactly as the listing job's is."""
    global _TEMPLATE
    if _TEMPLATE is None:
        with tempfile.TemporaryDirectory(prefix="reader-") as tmp:
            out = Path(tmp) / "template.json"
            asking = [isolated_python(), "-c", _ASK, str(DELIVERY), str(MAX_BYTES), str(out)]
            code, last = run(asking, 120)
            if code != 0 or not out.exists():
                raise RuntimeError(f"the reader's command could not be asked for: {last}")
            made = json.loads(out.read_text())
        if made["command"][1] != "-I" or "LINK" not in made["command"]:
            raise RuntimeError("the reader's command is not the isolated one this app expects")
        _TEMPLATE = made
    return _TEMPLATE


def _peak_mb() -> int:
    """The most memory any command this process waited for has held, in megabytes."""
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return round(peak / (2**20 if sys.platform == "darwin" else 2**10))


def _layers(query: str) -> tuple[int, dict]:
    asked = parse_qs(query, keep_blank_values=True)
    if set(asked) != {"dataset", "resource"} or any(len(v) != 1 for v in asked.values()):
        return 400, {"state": "refused", "why": "ask with one dataset and one resource"}
    dataset, file_id = asked["dataset"][0], asked["resource"][0]
    if not _DATASET.fullmatch(dataset) or not _RESOURCE.fullmatch(file_id):
        return 400, {"state": "refused", "why": "not a dataset's name and a file's id on HDX"}
    if not BUSY.acquire(blocking=False):
        return 429, {"state": "busy"}
    try:
        with tempfile.TemporaryDirectory(prefix="reader-") as tmp:
            out = Path(tmp) / "listing.json"
            link = f"{HDX}/dataset/{dataset}/resource/{file_id}"
            began = time.monotonic()
            try:
                made = template()
                fill = {"LINK": link, "OUT": str(out)}
                command = [fill.get(part, part) for part in made["command"]]
                code, last = run(command, TIMEOUT_S, made["environment"])
            except TookTooLong:
                print(f"the reader was stopped after {TIMEOUT_S} seconds", file=sys.stderr)
                return 504, {"state": "timeout"}
            except RuntimeError as e:
                print(f"the reader is not set up: {e}", file=sys.stderr)
                return 502, {"state": "failed"}
            seconds = round(time.monotonic() - began, 1)
            # What went wrong goes to this app's log and never to the caller.
            if code != 0 or not out.exists():
                print(f"the reader failed (exit {code}): {last}", file=sys.stderr)
                return 502, {"state": "failed"}
            text = out.read_text()
            if len(text) > MAX_ANSWER_BYTES:
                print(f"the reader wrote {len(text)} bytes: {last}", file=sys.stderr)
                return 502, {"state": "failed"}
            try:
                listing = json.loads(text)
            except ValueError:
                listing = None
            if not isinstance(listing, dict):
                print(f"the reader wrote something that is not a listing: {last}", file=sys.stderr)
                return 502, {"state": "failed"}
            answer = {"state": "done", "listing": listing, "seconds": seconds}
            return 200, {**answer, "peak_mb": _peak_mb()}
    finally:
        BUSY.release()


def _check() -> tuple[int, dict]:
    """Whether the isolated reader can start here: the same interpreter, with -I, has to find
    the reader and its libraries. And the names of this app's settings, never their values."""
    began = time.monotonic()
    try:
        python, why_not = isolated_python(), None
    except RuntimeError as e:
        python, why_not = None, str(e)[:300] or "it did not finish in time"
    return 200, {
        "python": sys.version.split()[0],
        "isolated_reader_starts": python is not None,
        "why_not": why_not,
        # one isolated start that loads the libraries and reads nothing
        "libraries_load_in_seconds": round(time.monotonic() - began, 1),
        "reader_python": "this process's own" if python == sys.executable else python,
        "settings": sorted(os.environ),
        "max_bytes": MAX_BYTES,
        "timeout_s": TIMEOUT_S,
    }


def app(environ, start_response):
    path, method = environ.get("PATH_INFO", ""), environ.get("REQUEST_METHOD", "")
    if method != "GET":
        status, body = 405, {"state": "refused", "why": "GET only"}
    elif path == "/":
        status, body = 200, {"ok": True}
    elif path not in ("/layers", "/check"):
        status, body = 404, {"state": "refused", "why": "no such address"}
    elif not hmac.compare_digest(environ.get("HTTP_X_READER_KEY", "").encode(), KEY.encode()):
        status, body = 401, {"state": "refused", "why": "key"}
    elif path == "/check":
        status, body = _check()
    else:
        status, body = _layers(environ.get("QUERY_STRING", ""))
    words = {200: "OK", 400: "Bad Request", 401: "Unauthorized", 404: "Not Found"}
    words |= {405: "Method Not Allowed", 429: "Too Many Requests", 502: "Bad Gateway"}
    words |= {504: "Gateway Timeout"}
    data = json.dumps(body).encode()
    headers = [("Content-Type", "application/json"), ("Content-Length", str(len(data)))]
    start_response(f"{status} {words[status]}", [*headers, ("Cache-Control", "no-store")])
    return [data]
