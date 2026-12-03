"""Deliveries submitted through the provider site, as the pipeline sees them.

The provider site keeps its registry as JSON records on blob (ADR-0044), under
``spike/submissions/``. ``<date>/<organisation>_<event>_<timestamp>.json`` is one delivery,
exactly as the provider sent it. ``_reviews/<same path>`` holds the reviewers' decisions for
it; the last decision is the delivery's state, and no record means it awaits review.

This module answers one question for the pipeline: which deliveries of an event have been
accepted, and which pipeline source does each one feed. It only reads.
"""

from __future__ import annotations

import json
import re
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
    )


def for_event(deliveries: list[Delivery], event: str) -> list[Delivery]:
    """This event's deliveries, newest first."""
    return sorted((d for d in deliveries if d.event == event), key=lambda d: d.received_at, reverse=True)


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
