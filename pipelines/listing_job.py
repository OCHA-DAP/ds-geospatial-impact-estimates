"""The listing job, one command per part (gie.delivery.listing_job).

    plan    asks HDX which datasets our provider organisations hold in the countries of the
            events that take deliveries, keeps a copy of the answer, and takes the files of
            the datasets that fit an event's country and time and have no listing yet, or
            that changed on HDX
    read    lists the layers of each taken file
    record  checks each listing and stores it

Each command is one job of .github/workflows/listing-job.yml. What they may hold differs, and
that is the point of the split:

    plan, record   the registry folder's key (GIE_REGISTRY_SAS), and they open no provider's file
    read           no key at all. It refuses to start if it finds one

The workflow's log is public, and so are the files passed between its jobs. These commands print
counts and outcomes. They never print our key for an organisation, a reason, or anything read
from a file. The work list holds links to public HDX datasets, and HDX shows who published each.

By hand, `--folder DIR` points plan and record at a directory instead of storage.

    uv run --group job python pipelines/listing_job.py plan --run RUN --worklist worklist.json
    uv run python pipelines/listing_job.py read --worklist worklist.json --out results
    uv run --group job python pipelines/listing_job.py record --run RUN --results results
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from gie.delivery import hdx, job, listing_job, registry
from gie.events import Event, load_events

DELIVERY = Path(__file__).resolve().parent / "delivery.py"
READ_TIMEOUT_S = 900
BAD_USE = 2  # the command cannot start as it was called
# A variable with one of these names is a storage key. `read` must not hold any.
KEYS = (registry.KEY_VARIABLE, "DSCI_AZ_BLOB_")
TAKES_DELIVERIES = ("active", "rehearsal")  # as gie.delivery.proposals has it


def _registry(folder: Path | None):
    return registry.FolderRegistry(folder) if folder else registry.from_environment()


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def open_events(events: dict[str, Event] | None = None) -> list[dict]:
    """The events that take deliveries, as the job needs them: each one's countries as HDX
    names them (the registry writes "VE", HDX "ven") and the day it began. A country the
    registry names and no list of countries has is an error, never an event left out."""
    import pycountry  # in the job's dependency group: plan is the only part that needs it

    found = []
    for event in (load_events() if events is None else events).values():
        if event.status not in TAKES_DELIVERIES:
            continue
        countries = []
        for code in event.countries:
            country = pycountry.countries.get(alpha_2=code)
            if country is None:
                raise ValueError(f"event {event.event_id} names a country no list has: {code}")
            countries.append(country.alpha_3.lower())
        found.append({"id": event.event_id, "countries": sorted(countries), "onset": event.onset})
    return found


def _plan(run: str, worklist: Path, folder: Path | None) -> int:
    asked = []

    def search(name: str, countries: list[str]) -> list[dict]:
        asked.append(name)
        return hdx.organisation_datasets(name, countries)

    events = open_events()
    taken = listing_job.plan(_registry(folder), run=run, now=_now(), search=search, events=events)
    worklist.write_text(json.dumps(taken, indent=1))
    # Counts only: which organisations, and which files are whose, is in the registry folder.
    n = len(events)
    print(f"{n} {'event that takes' if n == 1 else 'events that take'} deliveries")
    print(f"{_count(len(asked), 'organisation', 'organisations')} asked about")
    print(f"{_count(len(taken), 'file', 'files')} taken")
    return 0


def _list(link: str, folder: Path) -> dict:
    """One listing, by pipelines/delivery.py, which opens the file in a process of its own with
    an empty environment. Raises ReadFailed when no listing comes back."""
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "listing.json"
    command = [sys.executable, str(DELIVERY), "layers", link, "--out", str(out)]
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


def _read(worklist: Path, out: Path) -> int:
    held = sorted(name for name in os.environ if name.startswith(KEYS))
    if held:
        print(
            "read opens providers' files and must hold no storage key. "
            f"It holds: {', '.join(held)}",
            file=sys.stderr,
        )
        return BAD_USE
    out.mkdir(parents=True, exist_ok=True)
    for item in json.loads(worklist.read_text()):
        number = int(item["n"])
        result = listing_job.list_one(item, read=lambda link, n=number: _list(link, out / str(n)))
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
    counts = listing_job.record(_registry(folder), run=run, results=found, now=_now())
    print(", ".join(f"{n} {state}" for state, n in sorted(counts.items())) or "nothing to record")
    # A file that failed is recorded like any outcome, and it also ends the run red: the failed
    # run is what tells the maintainer. The file is taken again by the next run.
    return 1 if counts.get("failed") else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = ap.add_subparsers(dest="command", required=True)
    for name, text in (
        ("plan", "take the files that need a listing"),
        ("record", "check the listings and store them"),
    ):
        part = commands.add_parser(name, help=text)
        part.add_argument("--run", required=True, help="this run's id: letters, digits, - or _")
        part.add_argument("--folder", type=Path, help="a directory to use as the registry, by hand")
        if name == "plan":
            part.add_argument(
                "--worklist", type=Path, required=True, help="write the work list here"
            )
        else:
            part.add_argument("--results", type=Path, required=True, help="the folder `read` wrote")
    read = commands.add_parser("read", help="list each file's layers; holds no key")
    read.add_argument("--worklist", type=Path, required=True, help="the work list `plan` wrote")
    read.add_argument("--out", type=Path, required=True, help="a folder for one result per number")
    args = ap.parse_args(argv)
    try:
        if args.command == "plan":
            return _plan(args.run, args.worklist, args.folder)
        if args.command == "read":
            return _read(args.worklist, args.out)
        return _record(args.run, args.results, args.folder)
    except registry.RegistryError as e:
        # The folder could not be reached. Said as that, and never as "nothing needed a listing".
        print(f"The registry folder could not be used: {e}", file=sys.stderr)
        return BAD_USE


if __name__ == "__main__":
    raise SystemExit(main())
