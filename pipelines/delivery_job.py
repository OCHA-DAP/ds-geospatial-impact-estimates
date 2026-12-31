"""The delivery job, one command per part (design: "From a link to a preview" and "The job").

    plan    finds the deliveries nothing has finished, marks each as taken, writes the work list
    check   reads each delivery's file and checks the provider's answers against it
    record  stores what `check` made beside each delivery and sets its state

Each command is one job of .github/workflows/delivery-job.yml. What they may hold differs, and
that is the point of the split:

    plan, record   the registry folder's key (GIE_REGISTRY_SAS), and they open no provider's file
    check          no key at all. It refuses to start if it finds one

The workflow's log is public, and so are the files passed between its jobs. These commands print
counts, numbers and outcomes. They never print a delivery's path (it holds the organisation's
key), a name, an address, a reason or anything read from a file.

By hand, `--folder DIR` points plan and record at a directory instead of storage. Run `check` by
hand only on files that were opened before (the design's rule until the job runs).

    uv run --group etl python pipelines/delivery_job.py plan --run RUN --worklist worklist.json
    uv run --group etl python pipelines/delivery_job.py check --worklist worklist.json --out results
    uv run --group etl python pipelines/delivery_job.py record --run RUN --results results
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from gie.delivery import job, registry, specification

DELIVERY = Path(__file__).resolve().parent / "delivery.py"
READ_TIMEOUT_S = 900
BAD_USE = 2  # the command cannot start as it was called
# A variable with one of these names is a storage key. `check` must not hold any.
KEYS = (registry.KEY_VARIABLE, "DSCI_AZ_BLOB_")


def _registry(folder: Path | None):
    return registry.FolderRegistry(folder) if folder else registry.from_environment()


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _plan(run: str, worklist: Path, folder: Path | None) -> int:
    reg = _registry(folder)
    taken = job.plan(reg, run=run, now=datetime.now(UTC).isoformat(timespec="seconds"))
    worklist.write_text(json.dumps(taken, indent=1))
    print(f"{_count(len(taken), 'delivery', 'deliveries')} taken")
    # Counts only: which deliveries, and why, are in the run's record in the registry folder.
    record = reg.get(f"{job.RUNS_DIR}/{run}.json") or {}
    if record.get("left_out"):
        n = len(record["left_out"])
        print(f"{_count(n, 'delivery', 'deliveries')} left out: replaced by an accepted correction")
    if record.get("broken"):
        n = len(record["broken"])
        print(
            f"{_count(n, 'correction', 'corrections')} that "
            f"{'names' if n == 1 else 'name'} no usable delivery, stated as "
            f"{'an error' if n == 1 else 'errors'}"
        )
    return 0


# What the reader can be told the provider picked, and pipelines/delivery.py's flag for each.
PICKED = {
    "area": "--area",
    "layer": "--layer",
    "member": "--member",
    "area_layer": "--area-layer",
    "area_member": "--area-member",
}


def _read(link: str, folder: Path, **picked: str) -> dict:
    """One reading, by pipelines/delivery.py, which opens the file in a process of its own with
    an empty environment. `picked` is what the provider picked of the file, when they picked
    (gie.delivery.job.picked_in). Raises ReadFailed when no reading comes back."""
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "reading.json"
    command = [sys.executable, str(DELIVERY), "read", link, "--out", str(out)]
    for name, value in picked.items():
        command += [PICKED[name], value]
    environment = {name: os.environ[name] for name in ("PATH", "HOME") if name in os.environ}
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, timeout=READ_TIMEOUT_S, env=environment
        )
    except subprocess.TimeoutExpired as e:
        raise job.ReadFailed(f"the reader did not finish in {READ_TIMEOUT_S} seconds") from e
    if done.returncode != 0 or not out.exists():
        last = (done.stderr.strip().splitlines() or ["the reader wrote no error text"])[-1]
        raise job.ReadFailed(last)
    return json.loads(out.read_text())


def _check(worklist: Path, out: Path) -> int:
    held = sorted(name for name in os.environ if name.startswith(KEYS))
    if held:
        print(
            "check opens providers' files and must hold no storage key. "
            f"It holds: {', '.join(held)}",
            file=sys.stderr,
        )
        return BAD_USE
    out.mkdir(parents=True, exist_ok=True)
    for item in json.loads(worklist.read_text()):
        number = int(item["n"])
        try:
            result = job.check_one(
                item,
                read=lambda link, n=number, **picked: _read(link, out / str(n), **picked),
                build=specification.build,
            )
        except Exception as e:  # noqa: BLE001
            # A bug of ours, met on this delivery's file. It is not swallowed: this delivery is
            # recorded as an error of ours, with what was raised, and `record` then ends the run
            # red. Letting it stop this part would turn every other delivery of the run into an
            # error too, and after three runs they would all stay that way.
            result = {"outcome": "error", "reason": f"{type(e).__name__}: {e}"}
        (out / f"{number}.json").write_text(json.dumps(result, indent=1))
        # the outcome and nothing more: the log is public
        print(f"number {number}: {result['outcome']}")
    return 0


def _record(run: str, results: Path, folder: Path | None) -> int:
    found = (
        {int(p.stem): json.loads(p.read_text()) for p in sorted(results.glob("*.json"))}
        if results.is_dir()
        else {}
    )
    counts = job.record(
        _registry(folder),
        run=run,
        results=found,
        now=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    print(", ".join(f"{n} {state}" for state, n in sorted(counts.items())) or "nothing to record")
    # An error of ours is recorded like any outcome, and it also ends the run red: the failed run
    # is what tells the maintainer.
    return 1 if counts.get("error") else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = ap.add_subparsers(dest="command", required=True)
    for name, text in (
        ("plan", "take the waiting deliveries"),
        ("record", "store the outcomes and set the states"),
    ):
        part = commands.add_parser(name, help=text)
        part.add_argument("--run", required=True, help="this run's id: letters, digits, - or _")
        part.add_argument("--folder", type=Path, help="a directory to use as the registry, by hand")
        if name == "plan":
            part.add_argument(
                "--worklist", type=Path, required=True, help="write the work list here"
            )
        else:
            part.add_argument(
                "--results", type=Path, required=True, help="the folder `check` wrote"
            )
    check = commands.add_parser("check", help="read each file and check its answers; holds no key")
    check.add_argument("--worklist", type=Path, required=True, help="the work list `plan` wrote")
    check.add_argument("--out", type=Path, required=True, help="a folder for one result per number")
    args = ap.parse_args(argv)
    try:
        if args.command == "plan":
            return _plan(args.run, args.worklist, args.folder)
        if args.command == "check":
            return _check(args.worklist, args.out)
        return _record(args.run, args.results, args.folder)
    except registry.RegistryError as e:
        # The folder could not be reached. Said as that, and never as "nothing was waiting".
        print(f"The registry folder could not be used: {e}", file=sys.stderr)
        return BAD_USE


if __name__ == "__main__":
    raise SystemExit(main())
