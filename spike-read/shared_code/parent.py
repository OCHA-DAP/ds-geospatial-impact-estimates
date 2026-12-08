"""THROWAWAY test, never merged. The site's side of a reading.

Starts reading.py as a separate process with an empty environment, waits at most 40 seconds,
and reports what happened. This process holds the site's settings, so it never imports a
geospatial library and never opens the file.

The outcomes are kept apart on purpose: finished, failed, stopped by our own timeout, or
killed (for example for memory). A cut by the platform's own 45-second limit never reaches
this code; the caller sees that one as an error with no report in it.
"""
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time

import azure.functions as func

STARTED = time.time()  # when this worker process loaded: a small age at a call means a cold start
CALLS = 0
NOBODY = 65534  # the conventional user with no rights of its own
APP_ROOT = pathlib.Path(__file__).resolve().parent.parent
PACKAGES = APP_ROOT / ".python_packages" / "lib" / "site-packages"
READER = APP_ROOT / "shared_code" / "reading.py"
LIMIT_S = 40  # under the platform's 45, so that our own stop is the one that reports


def respond(case):
    global CALLS
    CALLS += 1
    report = {"case": case, "worker_age_s": round(time.time() - STARTED, 1), "worker_calls": CALLS}
    cmd = [sys.executable, "-I", str(READER), case]
    if PACKAGES.is_dir():
        cmd += ["--packages", str(PACKAGES)]
    # An empty environment alone does not hide this process's settings from a child that runs as
    # the same user. If the site runs as root, the child also gives up that user, so the system
    # refuses it this process's environment file. The report says which of the two happened.
    as_other_user = {}
    if os.getuid() == 0:
        as_other_user = {"user": NOBODY, "group": NOBODY, "extra_groups": []}
        report["reader_runs_as"] = f"user {NOBODY} (gave up the site's user, {os.getuid()})"
    else:
        report["reader_runs_as"] = f"the site's own user, {os.getuid()} (the site is not root, so it cannot switch)"
    t0 = time.perf_counter()
    try:
        child = subprocess.run(cmd, env={}, cwd=tempfile.gettempdir(), capture_output=True, text=True, timeout=LIMIT_S,
                               **as_other_user)
    except subprocess.TimeoutExpired:
        report.update(outcome=f"stopped by our own {LIMIT_S} s timeout", seconds_total=round(time.perf_counter() - t0, 2))
        return _json(report, 504)
    report["seconds_total"] = round(time.perf_counter() - t0, 2)
    if child.returncode == 0:
        report.update(outcome="finished", reading=json.loads(child.stdout.strip().splitlines()[-1]))
        return _json(report, 200)
    last_line = (child.stderr.strip().splitlines() or ["the process wrote no error text"])[-1]
    report.update(
        outcome=f"killed by signal {-child.returncode}" if child.returncode < 0 else "failed",
        exit=child.returncode,
        error=re.sub(r"\?\S+", "?<removed>", last_line)[:400],  # never pass on the query part of an address
    )
    return _json(report, 500)


def _json(report, status):
    return func.HttpResponse(json.dumps(report, indent=1), status_code=status, mimetype="application/json")
