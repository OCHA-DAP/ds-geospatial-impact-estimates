"""The job's own logic: which deliveries are waiting, and what each part of the job writes.

Design: docs/superpowers/specs/2026-12-08-automatic-processing-design.md, "From a link to a
preview" and "The job". Three parts, run as three jobs of one workflow:

    plan    holds the registry folder's key. Finds the deliveries nothing has finished, marks
            each as taken, and passes on a work list that names nobody.
    check   holds no key. Reads each delivery's file and checks the provider's answers against
            the reading (pipelines/delivery_job.py starts the reader; the rule is ``check_one``).
    record  holds the folder's key. Stores what ``check`` made beside the delivery, and sets
            the delivery's state.

This is the first part of the job: it stops once the answers are checked. Placing a delivery
on the reference buildings, and its preview, come next.

What it writes, all inside the registry folder (ADR-0044). <delivery> is a delivery's own path,
``<date>/<organisation>_<event>_<time>.json``:

    _states/<delivery>               {delivery, states: [{state, at, run, reason?}, ...]}
                                     appended to, never rewritten; the last entry is the state
    _work/<delivery, no .json>/      reading.json, and spec.json when the answers fit
    _runs/<run>.json                 {run, taken: {"1": <delivery>, ...}}

A delivery's path holds its organisation's key, and this repository's logs and the files passed
between jobs are public. So the work list carries a number per delivery and never its path:
``_runs/<run>.json`` is the only place that says which number is which delivery, and only the
parts that hold the folder's key can read it.
"""

from __future__ import annotations

import re
from collections import Counter

from gie.delivery import specification
from gie.submissions import DELIVERY_NAME, REVIEW_DIR, review_state, superseded

STATES_DIR = "_states"
WORK_DIR = "_work"
RUNS_DIR = "_runs"
SHORT_FORM = 2  # form.version of a record that carries answers (ADR-0051)
MAX_TRIES = 3  # how often a delivery is taken again after an error of ours, or a run that died
# What `check` can say about a delivery, and the state each becomes.
STATE_OF = {
    "fits": "checked",
    "could_not_be_read": "could_not_be_read",
    "could_not_be_processed": "could_not_be_processed",
    "error": "error",
}
RUN_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class JobError(RuntimeError):
    """The job cannot go on: what it was handed does not fit what the registry folder holds."""


class ReadFailed(RuntimeError):
    """The reader did not produce a reading. An error of ours, never a refusal of the file."""


def state_path(delivery: str) -> str:
    return f"{STATES_DIR}/{delivery}"


def work_path(delivery: str) -> str:
    return f"{WORK_DIR}/{delivery.removesuffix('.json')}"


def _run_path(run: str) -> str:
    if not RUN_ID.fullmatch(run):
        raise JobError(f"a run's id is letters, digits, - or _, at most 64 of them: {run!r}")
    return f"{RUNS_DIR}/{run}.json"


def _state(
    registry, delivery: str, state: str, *, now: str, run: str, reason: str | None = None
) -> None:
    record = registry.get(state_path(delivery)) or {"delivery": delivery, "states": []}
    entry = {"state": state, "at": now, "run": run}
    if reason is not None:
        entry["reason"] = reason
    record["states"].append(entry)
    registry.put(state_path(delivery), record)


def _oldest_first(delivery: str) -> tuple[str, str]:
    """The folder's date, then the moment in the name: no delivery waits behind a later one."""
    return delivery[:10], delivery[-29:]


def _corrected(registry, names: set[str], records: dict[str, dict | None]) -> dict[str, str]:
    """Each delivery that an accepted correction has replaced (ADR-0055; the rule is
    gie.submissions.superseded). Reads the review records of the corrections only. A broken
    correction or review record raises SubmissionError: the job stops rather than guess."""
    corrects: dict[str, str] = {}
    organisation: dict[str, str | None] = {}
    for path, record in records.items():
        record = record or {}
        organisation[path] = (record.get("organisation") or {}).get("slug")
        earlier = (record.get("form") or {}).get("corrects")
        if earlier is not None:
            corrects[path] = earlier
    accepted = set()
    for fix in corrects:
        review = f"{REVIEW_DIR}/{fix}"
        if review in names and review_state(registry.get(review), where=review)[0] == "accepted":
            accepted.add(fix)
    return superseded(corrects, organisation, accepted)


def plan(registry, *, run: str, now: str) -> list[dict]:
    """Take every short-form delivery that has no outcome yet. Returns the work list, which may
    be published: ``[{n, link, answers}]``, with no path, organisation or address.

    A delivery is taken when nothing has taken it, when a run took it and died (only one run
    exists at a time, so a delivery found "checking" was left by a dead one), or when it ended
    in an error of ours, up to MAX_TRIES times. After that it stays an error for a person to
    look at.

    A delivery that an accepted correction has replaced is not taken (ADR-0055). The run's
    record says which, and what replaced each, under "left_out"; nothing is written on the
    delivery itself, so it is taken again if that correction is later returned."""
    names = registry.names()
    with_state = {n[len(STATES_DIR) + 1 :] for n in names if n.startswith(f"{STATES_DIR}/")}
    records = {n: registry.get(n) for n in names if DELIVERY_NAME.match(n)}
    corrected = _corrected(registry, set(names), records)
    taken: dict[str, str] = {}
    left_out: dict[str, str] = {}
    worklist: list[dict] = []
    for delivery in sorted((n for n in names if DELIVERY_NAME.match(n)), key=_oldest_first):
        states = registry.get(state_path(delivery))["states"] if delivery in with_state else []
        last = states[-1]["state"] if states else None
        if last not in (None, "checking", "error"):
            continue  # it has its outcome
        if delivery in corrected:
            left_out[delivery] = corrected[delivery]
            continue
        tries = max(sum(s["state"] == kind for s in states) for kind in ("checking", "error"))
        if tries >= MAX_TRIES:
            if last == "checking":  # never leave a delivery saying it is being checked
                reason = f"the job took this delivery {tries} times and never finished"
                _state(registry, delivery, "error", now=now, run=run, reason=reason)
            continue
        form = (records.get(delivery) or {}).get("form") or {}
        if form.get("version") != SHORT_FORM:
            continue  # a record of the long form carries no answers: only a reviewer looks at it
        link, answers = form.get("url"), form.get("answers")
        if not (isinstance(link, str) and link and isinstance(answers, dict)):
            reason = "the delivery's record has no link or no answers"
            _state(registry, delivery, "error", now=now, run=run, reason=reason)
            continue
        number = len(worklist) + 1
        taken[str(number)] = delivery
        worklist.append({"n": number, "link": link, "answers": answers})
        _state(registry, delivery, "checking", now=now, run=run)
    run_record: dict = {"run": run, "taken": taken}
    if left_out:
        run_record["left_out"] = left_out
    registry.put(_run_path(run), run_record)
    return worklist


def check_one(item: dict, *, read, build) -> dict:
    """What one delivery's file says about its answers. ``read(link)`` returns a reading or
    raises ReadFailed; ``build(reading, answers)`` returns a specification or raises
    SpecificationError (gie.delivery.specification.build). This holds no key and no path."""
    try:
        reading = read(item["link"])
    except ReadFailed as e:
        return {"outcome": "error", "reason": str(e)}
    if reading.get("version") != specification.READING_VERSION:
        # The reader and the specification come from one checkout, so this is a mistake of ours.
        # specification.build would refuse it too, in words meant for a person at the command line.
        reason = (
            f"the reader made a reading of version {reading.get('version')!r}, and a specification "
            f"is built from version {specification.READING_VERSION}"
        )
        return {"outcome": "error", "reason": reason}
    if reading.get("refused"):
        return {
            "outcome": "could_not_be_read",
            "reason": reading["refused"]["reason"],
            "reading": reading,
        }
    try:
        spec = build(reading, item["answers"])
    except specification.SpecificationError as e:
        return {"outcome": "could_not_be_processed", "reason": str(e), "reading": reading}
    return {"outcome": "fits", "reading": reading, "spec": spec}


def record(registry, *, run: str, results: dict[int, dict], now: str) -> dict[str, int]:
    """Store what ``check`` made for each delivery the run took, and set its state. Returns how
    many deliveries ended in each state. A delivery the run took and that came back with
    nothing is an error of ours: it is never left saying that it is being checked.

    Everything is looked at before anything is written, so a result that cannot be placed
    stops the whole record and leaves the folder as it was."""
    planned = registry.get(_run_path(run))
    if planned is None:
        raise JobError(f"the registry folder holds no plan for run {run}: nothing can be recorded")
    taken: dict[str, str] = planned["taken"]
    for number, result in results.items():
        if str(number) not in taken:
            raise JobError(
                f"a result came back for number {number}, which run {run} did not hand out"
            )
        if result.get("outcome") not in STATE_OF:
            raise JobError(
                f"number {number} came back with an outcome this job does not know: "
                f"{result.get('outcome')!r}"
            )
        if result["outcome"] == "fits" and not isinstance(result.get("spec"), dict):
            raise JobError(f"number {number} came back as fitting, with no specification")
    counts: Counter[str] = Counter()
    for number, delivery in taken.items():
        result = results.get(int(number)) or {
            "outcome": "error",
            "reason": "the reading part of the job did not finish for this delivery",
        }
        if result.get("reading") is not None:
            registry.put(f"{work_path(delivery)}/reading.json", result["reading"])
        if result["outcome"] == "fits":
            registry.put(f"{work_path(delivery)}/spec.json", result["spec"])
        state = STATE_OF[result["outcome"]]
        _state(registry, delivery, state, now=now, run=run, reason=result.get("reason"))
        counts[state] += 1
    return dict(counts)
