"""THROWAWAY test, never merged. Platform check for the reading-wait test.

Answers three questions with the standard library only: which Python does the site's
built-in API run, where do installed libraries land, and may a function start a separate
process with an empty environment? It takes no input and returns nothing from the
environment (the preview holds a copy of the site's settings; this code never reads them).
"""
import json
import os
import pathlib
import platform
import shutil
import subprocess
import sys
import time

import azure.functions as func

STARTED = time.time()  # when this worker process loaded the function: a small age means a cold start
CALLS = 0
APP_ROOT = pathlib.Path(__file__).resolve().parent.parent
PACKAGES = APP_ROOT / ".python_packages" / "lib" / "site-packages"


def memory_limit():
    """The memory limit the platform puts on this container, in MB, or a phrase saying why there is no number."""
    for p in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            raw = pathlib.Path(p).read_text().strip()
        except OSError:
            continue
        return "no limit set" if raw == "max" else round(int(raw) / 1048576)
    return "unknown: no limit file could be read"


def main(req: func.HttpRequest) -> func.HttpResponse:
    global CALLS
    CALLS += 1
    t0 = time.perf_counter()
    child = subprocess.run(
        [sys.executable, "-I", "-c", "import sys; print(sys.version.split()[0])"],
        env={}, capture_output=True, text=True, timeout=20,
    )
    body = {
        "python": sys.version,
        "executable": sys.executable,
        "platform": platform.platform(),
        "user": os.getuid(),
        "cpus": os.cpu_count(),
        "memory_limit_mb": memory_limit(),
        "tmp_free_mb": round(shutil.disk_usage("/tmp").free / 1048576),
        "app_root": str(APP_ROOT),
        "packages_dir_exists": PACKAGES.is_dir(),
        "sys_path": sys.path,
        "child_process": {
            "exit": child.returncode,
            "python": child.stdout.strip(),
            "error": child.stderr.strip()[-300:],
            "seconds": round(time.perf_counter() - t0, 3),
        },
        "worker_age_s": round(time.time() - STARTED, 1),
        "worker_calls": CALLS,
    }
    return func.HttpResponse(json.dumps(body, indent=1), mimetype="application/json")
