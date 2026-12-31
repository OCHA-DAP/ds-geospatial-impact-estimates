"""The listing job's own logic: which HDX files have no listing yet, and what each part writes.

A listing is every layer of one HDX file (gie.delivery.listing). This job makes them ahead of
time for the files of our provider organisations, so that a provider who comes to pick a layer
finds the list already there. Three parts, run as three jobs of one workflow, split as the
delivery job is (gie.delivery.job):

    plan    holds the registry folder's key. Asks HDX which datasets each listed organisation
            has in the countries of the events that take deliveries (HDX's public search: no
            key, and no file is opened), keeps a copy of the answer, and takes the files that
            have no listing or that changed on HDX since. Only a dataset in an open event's
            country, dated from the day the event began to a year after, has its files taken:
            nothing is downloaded that no event could use.
    read    holds no key. Lists each taken file (pipelines/listing_job.py starts the reader).
    record  holds the folder's key. Checks each listing's shape and stores it.

What it writes, all inside the registry folder (ADR-0044):

    _hdx_datasets/<organisation>.json   {organisation, hdx_organisation, fetched_at, asked_for,
                                        datasets: [{id, name, title, period, countries,
                                        country_codes, events, files: [{id, name, format,
                                        bytes, modified, stored_by_hdx}]}]}: what HDX lists
                                        for it in the countries asked for. ``asked_for`` is
                                        the events the run was given; ``events`` the ones a
                                        dataset fits by country and time (none: not read)
    _listings/<HDX file id>.json        {resource, link, state, at, run, tries, stated, listing,
                                        reason}: one file's listing, or where it stands
    _listing_runs/<run>.json            {run, taken: {"1": <HDX file id>, ...}}; only for a
                                        run that took a file, so that a run with nothing to
                                        do adds no record

Where a file stands, in ``state``:

    (no record)   nobody asked for a listing of it
    wanted        somebody asked. The provider site writes this, for a link it was given
    reading       a run took it
    done          ``listing`` holds its listing. A file that cannot be read is done too: its
                  listing says why (``listing.refused``)
    failed        an error of ours, in ``reason``. It is taken again, MAX_TRIES times in all

``stated`` is what HDX's search said about the file when it was taken (bytes and modified). A
file is read again when HDX says something else: that is how a changed file is noticed without
downloading it. Any other producer of listings writes the same record, which is all the
provider site reads.

The work list and the workflow's log are public. They carry a number and an HDX link per file,
and never our own key for an organisation. The links are to public datasets, and HDX shows who
published each: so which organisations' files are read can be worked out from the work list.
"""

from __future__ import annotations

import datetime
import re
from collections import Counter
from collections.abc import Callable
from pathlib import PurePosixPath

from gie.delivery import facts, hdx, listing
from gie.delivery.job import MAX_TRIES, RUN_ID, JobError, ReadFailed

ORGANISATIONS = "_hdx_organisations.json"  # our list of provider organisations (ADR-0061)
DATASETS_DIR = "_hdx_datasets"
LISTINGS_DIR = "_listings"
RUNS_DIR = "_listing_runs"
MAX_FILES_PER_RUN = 25  # a first run over an organisation with many files is spread over runs
STATES = ("wanted", "reading", "done", "failed")
_KEY = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")  # an organisation's key on the provider site
_PERIOD = re.compile(r"\[(\d{4}-\d{2}-\d{2})\S* TO (?:(\d{4}-\d{2}-\d{2})\S*|\*)\]")
FITS_FOR_DAYS = 366  # a dataset fits an event when its period begins within a year of the onset
READ = facts.VECTOR | facts.TABLE | facts.PARQUET | facts.RASTER | {".zip"}


def datasets_path(organisation: str) -> str:
    return f"{DATASETS_DIR}/{organisation}.json"


def listing_path(resource: str) -> str:
    return f"{LISTINGS_DIR}/{resource}.json"


def _run_path(run: str) -> str:
    if not RUN_ID.fullmatch(run):
        raise JobError(f"a run's id is letters, digits, - or _, at most 64 of them: {run!r}")
    return f"{RUNS_DIR}/{run}.json"


def _organisations(registry) -> dict[str, str]:
    """Our provider organisations: each one's key, with its name on HDX. No list is none
    listed, which is a state. A list or a record that is not shaped as expected raises, so a
    broken list is never read as "none"."""
    found = registry.get(ORGANISATIONS)
    if found is None:
        return {}
    keys = found.get("organisations") if isinstance(found, dict) else None
    # a key becomes part of a record's name: nothing but a key passes
    if not isinstance(keys, list) or not all(
        isinstance(k, str) and _KEY.fullmatch(k) for k in keys
    ):
        raise JobError(f'{ORGANISATIONS} is malformed: expected {{"organisations": [key, ...]}}')
    names = {}
    for key in keys:
        record = registry.get(f"_organisations/{key}.json")
        link = record.get("hdx") if isinstance(record, dict) else None
        name = link.get("organisation") if isinstance(link, dict) else None
        if not isinstance(name, str):
            raise JobError(
                f"an organisation on the list of provider organisations has no record, or its "
                f"record is not linked to an organisation on HDX: {key}"
            )
        names[key] = name
    return names


def _days(period: object) -> tuple[datetime.date, datetime.date] | None:
    """The first and last day of a dataset's period as HDX writes it, "[2026-06-24T00:00:00 TO
    2026-06-27T23:59:59]". One with no end ("TO *") runs on; one that is written some other
    way has no days, and fits no event."""
    found = _PERIOD.fullmatch(period) if isinstance(period, str) else None
    if not found:
        return None
    try:
        first = datetime.date.fromisoformat(found.group(1))
        last = datetime.date.fromisoformat(found.group(2)) if found.group(2) else datetime.date.max
    except ValueError:
        return None
    return first, last


def _fits(dataset: dict, events: list[dict]) -> list[str]:
    """The events this dataset could be a delivery for: one of its countries is the event's,
    and its period reaches the day the event began and begins within a year of it. Days, not
    calendar years: imagery of a late-December event is dated in January."""
    days = _days(dataset["period"])
    if days is None:
        return []
    fitting = []
    for event in events:
        onset = datetime.date.fromisoformat(event["onset"])
        in_time = days[1] >= onset and days[0] <= onset + datetime.timedelta(days=FITS_FOR_DAYS)
        if in_time and set(event["countries"]) & set(dataset["country_codes"]):
            fitting.append(event["id"])
    return fitting


def _copy(
    organisation: str, hdx_name: str, packages: list[dict], now: str, events: list[dict]
) -> dict:
    datasets = [hdx.dataset_summary(package) for package in packages]
    for dataset in datasets:
        # the search was for one organisation; anything else in the answer is not kept as its
        if dataset.pop("organisation") != hdx_name:
            raise JobError(
                f"HDX's search for one organisation returned a dataset of another: "
                f"{dataset['name']}"
            )
        dataset["events"] = _fits(dataset, events)
    return {
        "organisation": organisation,
        "hdx_organisation": hdx_name,
        "fetched_at": now,
        "asked_for": events,
        "datasets": datasets,
    }


def _can_be_listed(file: dict) -> bool:
    return (
        file["stored_by_hdx"]
        and PurePosixPath(file["name"]).suffix.lower() in READ
        and (file["bytes"] is None or file["bytes"] <= hdx.MAX_BYTES)
    )


def plan(
    registry,
    *,
    run: str,
    now: str,
    search: Callable[[str, list[str]], list[dict]],
    events: list[dict],
) -> list[dict]:
    """Take the files that need a listing. Returns the work list, which may be published:
    ``[{n, link}]``. ``events`` is the events that take deliveries, as ``{id, countries, onset}``
    with countries as HDX names them. ``search(name, countries)`` returns HDX's dataset records
    for an organisation in those countries (gie.delivery.hdx.organisation_datasets). With no
    event there is nothing to ask HDX for, and each copy says so.

    Only the files of a dataset that fits an event, by country and time, are taken. A file
    somebody asked for is taken whatever its dataset.

    Every organisation is asked about, and every answer checked, before anything is written:
    an answer that cannot be used stops the run and leaves the folder as it was.

    A file is taken when somebody asked for it, when it has no listing, when HDX states another
    size or change date than when it was last taken, when a run took it and died, or when it
    failed, up to MAX_TRIES times. A run takes at most MAX_FILES_PER_RUN files: those somebody
    asked for first, then the most recently changed."""
    run_path = _run_path(run)
    listed = _organisations(registry)
    countries = sorted({country for event in events for country in event["countries"]})
    copies = {
        key: _copy(key, name, search(name, countries) if countries else [], now, events)
        for key, name in listed.items()
    }
    records = {}
    for name in registry.names():
        if name.startswith(f"{LISTINGS_DIR}/"):
            record = registry.get(name)
            if not isinstance(record, dict) or record.get("state") not in STATES:
                raise JobError(f"{name} is malformed: it has none of the states {STATES}")
            records[name[len(LISTINGS_DIR) + 1 : -len(".json")]] = record

    candidates: dict[str, dict] = {}
    for copy in copies.values():
        for dataset in (d for d in copy["datasets"] if d["events"]):
            for file in filter(_can_be_listed, dataset["files"]):
                candidates[file["id"]] = {
                    "link": f"{hdx.HDX}/dataset/{dataset['name']}/resource/{file['id']}",
                    "stated": {"bytes": file["bytes"], "modified": file["modified"]},
                }
    wanted = [resource for resource, record in records.items() if record["state"] == "wanted"]
    for resource in wanted:
        link = records[resource].get("link")
        try:
            asked_for = hdx.parse_link(link)[1] if isinstance(link, str) else None
        except hdx.HdxError:
            asked_for = None
        if asked_for != resource:
            raise JobError(f"{listing_path(resource)} is malformed: its link is not to that file")
        candidates.setdefault(resource, {"link": link, "stated": None})

    newest_first = sorted(
        (r for r in candidates if r not in wanted),
        key=lambda r: (candidates[r]["stated"] or {}).get("modified") or "",
        reverse=True,
    )
    taken: dict[str, str] = {}
    worklist: list[dict] = []
    to_write: dict[str, dict] = {}
    for resource in [*sorted(wanted), *newest_first]:
        previous, candidate = records.get(resource), candidates[resource]
        if previous is None or previous["state"] == "wanted":
            tries = 1
        elif candidate["stated"] is not None and previous.get("stated") != candidate["stated"]:
            tries = 1  # HDX states another size or change date: the file is another file now
        elif previous["state"] == "done":
            continue
        elif previous["tries"] >= MAX_TRIES:
            if previous["state"] == "reading":  # never leave a file saying it is being read
                reason = f"the job took this file {previous['tries']} times and never finished"
                to_write[resource] = {**previous, "state": "failed", "at": now, "reason": reason}
            continue
        else:
            tries = previous["tries"] + 1
        if len(worklist) >= MAX_FILES_PER_RUN:
            continue
        number = len(worklist) + 1
        taken[str(number)] = resource
        worklist.append({"n": number, "link": candidate["link"]})
        to_write[resource] = {
            "resource": resource,
            "link": candidate["link"],
            "state": "reading",
            "at": now,
            "run": run,
            "tries": tries,
            "stated": candidate["stated"],
            "listing": None,
            "reason": None,
        }
    for key, copy in copies.items():
        registry.put(datasets_path(key), copy)
    for resource, record in to_write.items():
        registry.put(listing_path(resource), record)
    if taken:
        registry.put(run_path, {"run": run, "taken": taken})
    return worklist


def list_one(item: dict, *, read: Callable[[str], dict]) -> dict:
    """One file's listing, as a result. ``read(link)`` returns a listing or raises ReadFailed.
    A file that cannot be read is listed: its listing says why. This holds no key."""
    try:
        return {"outcome": "listed", "listing": read(item["link"])}
    except ReadFailed as e:
        return {"outcome": "error", "reason": str(e)}


def record(registry, *, run: str, results: dict[int, dict], now: str) -> dict[str, int]:
    """Store what ``read`` made for each file the run took. Returns how many files ended in
    each state. A file the run took and that came back with nothing is an error of ours: it is
    never left saying that it is being read.

    A result that does not fit the plan (a number the run did not hand out, an outcome this job
    does not know) stops the record before anything is written. A listing was made by the part
    that opens somebody else's file, so it is checked here: its shape, and that it is a listing
    of the file handed out under its number and of no other. One that does not pass is not
    kept, and its file is failed with the reason: the other files of the run are stored."""
    planned = registry.get(_run_path(run))
    if planned is None:
        raise JobError(f"the registry folder holds no plan for run {run}: nothing can be recorded")
    taken: dict[str, str] = planned["taken"]
    for number, result in results.items():
        if str(number) not in taken:
            raise JobError(
                f"a result came back for number {number}, which run {run} did not hand out"
            )
        if result.get("outcome") not in ("listed", "error"):
            raise JobError(
                f"number {number} came back with an outcome this job does not know: "
                f"{result.get('outcome')!r}"
            )
    counts: Counter[str] = Counter()
    for number, resource in taken.items():
        result = results.get(int(number)) or {
            "outcome": "error",
            "reason": "the reading part of the job did not finish for this file",
        }
        if result["outcome"] == "listed":
            try:
                listing.check(result.get("listing"))
            except listing.Malformed as e:
                reason = f"the listing that came back is not shaped like one: {e}"
                result = {"outcome": "error", "reason": reason}
            else:
                if result["listing"]["file"].get("hdx_resource") != resource:
                    reason = "the listing that came back is a listing of another file"
                    result = {"outcome": "error", "reason": reason}
        listed = result["outcome"] == "listed"
        entry = {
            **registry.get(listing_path(resource)),
            "state": "done" if listed else "failed",
            "at": now,
            "listing": result["listing"] if listed else None,
            "reason": None if listed else result.get("reason"),
        }
        registry.put(listing_path(resource), entry)
        counts[entry["state"]] += 1
    return dict(counts)
