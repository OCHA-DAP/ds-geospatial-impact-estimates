"""Deliveries submitted through the provider site, as the pipeline sees them.

The provider site keeps its registry as JSON records on blob (ADR-0044), under
``spike/submissions/``. ``<date>/<organisation>_<event>_<timestamp>.json`` is one delivery,
exactly as the provider sent it. ``_reviews/<same path>`` holds the reviewers' decisions for
it; the last decision is the delivery's state, and no record means it awaits review.

This module answers one question for the pipeline: which deliveries of an event have been
accepted, and which pipeline source does each one feed. It only reads.

A correction is a new delivery that names the one it corrects (``form.corrects``). Once a
correction is accepted, the delivery it corrects no longer counts (ADR-0055): ``superseded``
holds that rule, for this module and for the delivery job.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass

REGISTRY_DIR = "spike/submissions"
REVIEW_DIR = "_reviews"
# The same rule as DELIVERY_REL in api-spike/shared/lib.js. Two copies until the API is Python.
DELIVERY_NAME = re.compile(
    r"^\d{4}-\d{2}-\d{2}/[a-z0-9][a-z0-9_-]{0,140}_\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}-\d{3}Z\.json$"
)
STATES = ("submitted", "accepted", "returned")

# Organisation (the provider site's key) -> the pipeline source its deliveries feed.
# An organisation that is not listed has no adapter: its deliveries can be accepted, but
# nothing can process them until an adapter is written. That is reported, never skipped.
SOURCE_OF = {
    "unosat": "copernicus_ems",  # delivers the Copernicus EMS activation products
    "microsoft_ai_for_good_lab": "microsoft",
    "disha": "disha",
    "oregon_state_university": "osu",
    "humanitarian_openstreetmap_team": "hot_osm",
    "unep_ocha_joint_environment_unit": "unep_debris",
    "reach_initiative": "impact_initiatives",
    "university_of_houston": "uh",
    "wfp_list_cern": "list",
}


class SubmissionError(ValueError):
    """A registry record does not have the shape the pipeline relies on."""


@dataclass(frozen=True)
class Delivery:
    path: str  # under the registry folder
    event: str
    organisation: str
    organisation_name: str
    product: str
    received_at: str
    url: str
    extent_url: str
    state: str  # one of STATES
    decided_at: str | None
    source: str | None  # None: no adapter for this organisation
    corrects: str | None = None  # the path of the delivery this one corrects


def review_state(review: dict | None, *, where: str = "review record") -> tuple[str, str | None]:
    """(state, decided_at) from a review record; ("submitted", None) when there is none."""
    if review is None:
        return "submitted", None
    decisions = review.get("decisions") if isinstance(review, dict) else None
    if not isinstance(decisions, list) or not decisions:
        raise SubmissionError(f"{where}: expected a non-empty 'decisions' list")
    last = decisions[-1]
    if not isinstance(last, dict) or last.get("status") not in ("accepted", "returned"):
        raise SubmissionError(f"{where}: last decision has no valid status")
    return last["status"], last.get("at")


def parse_delivery(path: str, record: dict, review: dict | None) -> Delivery:
    """One delivery from its record and its review record. A malformed record raises."""
    if not DELIVERY_NAME.match(path):
        raise SubmissionError(f"{path}: not a delivery record path")
    form = record.get("form") if isinstance(record, dict) else None
    org = record.get("organisation") if isinstance(record, dict) else None
    if not isinstance(form, dict) or not isinstance(org, dict) or not form.get("event") or not org.get("slug"):
        raise SubmissionError(f"{path}: record has no form.event or no organisation.slug")
    state, decided_at = review_state(review, where=f"{REVIEW_DIR}/{path}")
    corrects = form.get("corrects")
    if corrects is not None:
        _check_corrects(path, corrects)
    return Delivery(
        path=path,
        event=str(form["event"]),
        organisation=str(org["slug"]),
        organisation_name=str(org.get("name") or org["slug"]),
        product=str(form.get("product") or ""),
        received_at=str(record.get("received_at") or ""),
        url=str(form.get("url") or ""),
        extent_url=str(form.get("extent_url") or ""),
        state=state,
        decided_at=decided_at,
        source=SOURCE_OF.get(str(org["slug"])),
        corrects=corrects,
    )


def _check_corrects(path: str, corrects: object) -> None:
    if not isinstance(corrects, str) or not DELIVERY_NAME.match(corrects):
        raise SubmissionError(f"{path} corrects {corrects!r}, which is not a delivery's path")


def _moment(path: str) -> str:
    """When a delivery was submitted: the time in its name, which sorts as text."""
    return path[-29:-5]


def _order(path: str) -> tuple[str, str]:
    """Deliveries in the order they were submitted; the path breaks a tie in one millisecond."""
    return _moment(path), path


def superseded(
    corrects: Mapping[str, object], organisation: Mapping[str, str | None], accepted: Set[str]
) -> tuple[dict[str, str], dict[str, str]]:
    """Which deliveries no longer count, and which corrections are broken (ADR-0055).

    ``corrects`` maps each correction to what its record names as the delivery it corrects,
    ``organisation`` maps every delivery in the registry to its organisation (None when the
    record names none), and ``accepted`` holds the deliveries whose last decision is "accepted".

    Returns ``(out, broken)``. ``out`` maps each delivery that no longer counts to the accepted
    correction that took its place. ``broken`` maps each correction that names no usable
    delivery (one missing from the registry, of another organisation, not earlier, or whose
    record names no organisation) to the reason. A broken correction replaces nothing; what is
    done about it is the caller's to say.

    The rule: a family is a delivery, every correction of it, every correction of those, and
    so on. Once a family holds an accepted correction, the newest accepted one takes the
    family's place, and every member submitted before it is out. A member submitted after it,
    such as a correction waiting for its review, is not: it is checked and reviewed like any
    delivery. So a chain of corrections counts once, and so do two corrections of the same
    delivery. What counts follows the decisions as they stand: when an accepted correction is
    returned later, what it replaced counts again until a correction in the family is accepted.
    """
    broken: dict[str, str] = {}
    valid: dict[str, str] = {}
    for fix, earlier in corrects.items():
        if not isinstance(earlier, str) or not DELIVERY_NAME.match(earlier):
            broken[fix] = f"{fix} corrects {earlier!r}, which is not a delivery's path"
        elif earlier not in organisation:
            broken[fix] = f"{fix} corrects {earlier}, which is not in the registry"
        elif not organisation[earlier] or not organisation.get(fix):
            broken[fix] = (
                f"{fix} corrects {earlier}, and one of the two records names no organisation"
            )
        elif organisation[earlier] != organisation[fix]:
            broken[fix] = f"{fix} corrects {earlier}, a delivery of another organisation"
        elif _moment(earlier) >= _moment(fix):
            broken[fix] = f"{fix} corrects {earlier}, which is not earlier"
        else:
            valid[fix] = earlier

    def first_of(path: str) -> str:
        # Each step goes to an earlier delivery, so this ends; the bound guards that promise.
        for _ in range(len(valid) + 1):
            if path not in valid:
                return path
            path = valid[path]
        raise SubmissionError(f"{path}: its chain of corrections comes back to itself")

    families: dict[str, list[str]] = {}
    for path in organisation:
        families.setdefault(first_of(path), []).append(path)
    out: dict[str, str] = {}
    for members in families.values():
        fixes = [m for m in members if m in valid and m in accepted]
        if not fixes:
            continue
        newest = max(fixes, key=_order)
        out.update({m: newest for m in members if _order(m) < _order(newest)})
    return out, broken


def corrected(deliveries: Iterable[Delivery]) -> dict[str, str]:
    """``superseded`` for parsed deliveries: each that no longer counts, and what replaced it.
    A broken correction raises SubmissionError: what is read here is listed or counted, and a
    broken record must not be counted as if it were fine."""
    deliveries = list(deliveries)
    out, broken = superseded(
        {d.path: d.corrects for d in deliveries if d.corrects},
        {d.path: d.organisation for d in deliveries},
        {d.path for d in deliveries if d.state == "accepted"},
    )
    if broken:
        raise SubmissionError("; ".join(sorted(broken.values())))
    return out


def for_event(deliveries: list[Delivery], event: str) -> list[Delivery]:
    """This event's deliveries, newest first."""
    return sorted((d for d in deliveries if d.event == event), key=lambda d: d.received_at, reverse=True)


def accepted_for_event(deliveries: list[Delivery], event: str) -> list[Delivery]:
    """This event's accepted deliveries that still count, newest first. Pass every delivery,
    not only this event's: a correction can move a delivery to another event.

    Newest first means by when each was submitted. It is not the order of a line, where a
    correction takes the place of what it corrects (ADR-0055); nothing here computes that yet,
    so nothing may read this order as precedence."""
    out = corrected(deliveries)
    return [d for d in for_event(deliveries, event) if d.state == "accepted" and d.path not in out]


def load(settings) -> list[Delivery]:
    """Every delivery in the provider registry, with its review state. Reads blob storage."""
    from azure.storage.blob import BlobServiceClient

    base = f"{settings.project_prefix}/{REGISTRY_DIR}/"
    container = BlobServiceClient(f"https://{settings.account_host}", credential=settings.sas_token()).get_container_client(
        settings.container
    )
    names = {b.name[len(base):] for b in container.list_blobs(name_starts_with=base)}

    def read(rel: str) -> dict:
        return json.loads(container.download_blob(base + rel).readall())

    out = []
    for rel in sorted(n for n in names if DELIVERY_NAME.match(n)):
        review_rel = f"{REVIEW_DIR}/{rel}"
        out.append(parse_delivery(rel, read(rel), read(review_rel) if review_rel in names else None))
    return out
