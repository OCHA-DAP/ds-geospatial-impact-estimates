"""The reading: everything code can work out about a provider's HDX file, and what it proposes.

``read`` goes from a link to one JSON-ready dict. It never decides anything: the confirmation
page shows the reading and the provider confirms or changes each proposal. A link or a file that
cannot be used gives a reading whose ``refused`` holds the reason; the reading is still a
result, to be stored and shown. An unexpected error is not caught here, so that a job that hits
one fails instead of telling a provider their file was refused.

The shape of the reading:

    version      1
    file         hdx_dataset, hdx_resource, name, format, bytes, sha256
                 (only hdx_resource when HDX refused; no bytes or sha256 before a download);
                 for a file kept in storage (``read_stored``): source "stored", path, name,
                 bytes, sha256, and the area files are given rather than looked for
    hdx          what HDX states about the dataset: organisation, title, licence, method,
                 caveats, period, countries, dataset_name
    refused      null, or {reason, rule}
    layers       one entry per layer: the fields of facts.Layer, columns included
    proposals    null when refused, else
      event      {value, choices: [{id, name}], rule}
      damage     {mode, column, candidates, marks, rule}
      ids        {column, rule}
      analysed   {area_file, candidates, skipped: [{name, reason}], rule}
                 an area file is {hdx_resource, name, bytes, sha256}
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path, PurePosixPath

from gie.delivery import facts, hdx, proposals
from gie.events import Event, load_events

READING_VERSION = 1
AREA_FILES_TRIED = 3  # at most this many files beside the product are fetched as possible areas

_KIND_WORDS = {
    "building_polygons": "building polygons",
    "points": "points",
    "cells": "grid cells",
    "areas": "large areas",
    "table": "rows",
    "raster": "raster image",
    "other": "shapes of several kinds",
}


def _plain(reading: dict) -> dict:
    """The reading with plain JSON types only (lists, not tuples), exactly as it will be stored.
    A value that JSON cannot hold raises here, where it was made."""
    return json.loads(json.dumps(reading, allow_nan=False))


def _not_the_area(layers: tuple[facts.Layer, ...], layer: facts.Layer) -> str | None:
    """Why a possible area file is not the analysed area of this layer; None when it can be."""
    if len(layers) != 1 or layers[0].kind != "areas":
        return "does not hold a few large areas"
    if layer.extent is None:
        return "this file has no extent to compare"
    if not proposals.covers(layers[0].extent, layer.extent):
        return "does not cover the file's extent"
    return None


def _area_proposal(candidates: list, skipped: list, where: str, what: str) -> dict:
    if len(candidates) == 1:
        rule = f"the only file {where} that {what}"
    elif candidates:
        rule = f"{len(candidates)} files {where} could be the analysed area: the choice is open"
    else:
        rule = f"no file {where} {what}"
    return {
        "area_file": candidates[0] if len(candidates) == 1 else None,
        "candidates": candidates,
        "skipped": skipped,
        "rule": rule,
    }


def _analysed(
    product: hdx.HdxFile,
    layer: facts.Layer,
    folder: Path,
    lookup,
    download,
    area: str | None = None,
) -> dict:
    """Look beside the product for the file that holds the analysed area. ``area`` is the id of
    the file the provider named as the area, when they named one: it is tried first, whatever
    it is called, and checked like any other. A name that looks like an area is only what is
    gone by when nobody said."""
    candidates, skipped = [], []
    asked = [s for s in product.siblings if s.is_upload and s.resource_id == area]
    if area is not None and not asked:
        reason = "the area file that was named is not a file of this dataset"
        skipped.append({"name": area, "reason": reason})
    by_name = asked + [
        s
        for s in product.siblings
        if s.is_upload and proposals.is_area_name(s.name) and s not in asked
    ]
    tried = facts.VECTOR | facts.PARQUET
    named = [s for s in by_name if PurePosixPath(s.name).suffix.lower() in tried]
    for sibling in by_name:  # "did not look" must never read as "found none"
        if sibling not in named:
            suffix = PurePosixPath(sibling.name).suffix.lower() or "file without an extension"
            skipped.append({"name": sibling.name, "reason": f"not tried: a {suffix} file"})
    for sibling in named[:AREA_FILES_TRIED]:
        try:
            file = lookup(product.dataset_id, sibling.resource_id)
            # one folder per file id: two files of a dataset can share a name
            path, sha256, size = download(file, folder / sibling.resource_id)
            layers = facts.read_file(path)
        except (hdx.HdxError, facts.UnreadableFile) as e:
            skipped.append({"name": sibling.name, "reason": str(e)})
            continue
        why_not = _not_the_area(layers, layer)
        if why_not:
            skipped.append({"name": sibling.name, "reason": why_not})
        else:
            candidates.append(
                {
                    "hdx_resource": sibling.resource_id,
                    "name": sibling.name,
                    "bytes": size,
                    "sha256": sha256,
                }
            )
    for sibling in named[AREA_FILES_TRIED:]:
        reason = f"not tried: only the first {AREA_FILES_TRIED} such files are"
        skipped.append({"name": sibling.name, "reason": reason})
    how = (
        "is named like an analysed area"
        if area is None
        else "was named as the area, or is named like one"
    )
    what = f"{how}, holds a few large areas and covers this file"
    return _area_proposal(candidates, skipped, "beside this one", what)


def _propose(layer: facts.Layer, events: dict[str, Event], analysed: dict) -> dict:
    proposed, choices, event_rule = proposals.event_for(layer.extent, events)
    id_column, id_rule = proposals.reference_ids(layer)
    return {
        "event": {
            "value": proposed,
            "choices": [{"id": e, "name": events[e].name} for e in choices],
            "rule": event_rule,
        },
        "damage": asdict(proposals.damage(layer)),
        "ids": {"column": id_column, "rule": id_rule},
        "analysed": analysed,
    }


def _checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(2**20), b""):
            digest.update(block)
    return digest.hexdigest()


def read(
    link: str,
    *,
    events: dict[str, Event] | None = None,
    area: str | None = None,
    lookup=hdx.lookup,
    download=hdx.download,
) -> dict:
    """The reading of the HDX file this link points at. Downloads are removed before it returns.
    ``area`` is the id of the file the provider named as the analysed area, if they named one:
    a file of the same dataset, which is then read as a possible area whatever it is called."""
    events = load_events() if events is None else events
    reading: dict = {
        "version": READING_VERSION,
        "file": {},
        "hdx": {},
        "refused": None,
        "layers": [],
        "proposals": None,
    }

    def refused(reason: str, rule: str) -> dict:
        reading["refused"] = {"reason": reason, "rule": rule}
        return _plain(reading)

    try:
        dataset, resource_id = hdx.parse_link(link)
        reading["file"] = {"hdx_resource": resource_id}
        product = lookup(dataset, resource_id)
    except hdx.HdxError as e:
        return refused(str(e), "hdx")
    reading["file"] = {
        "hdx_dataset": product.dataset_id,
        "hdx_resource": product.resource_id,
        "name": product.name,
        "format": product.format,
    }
    reading["hdx"] = dict(product.record)
    reading["hdx"]["other_files"] = [
        {
            "hdx_resource": s.resource_id,
            "name": s.name,
            "format": s.format,
            "bytes": s.bytes,
            "stored_by_hdx": s.is_upload,
        }
        for s in product.siblings
    ]

    with tempfile.TemporaryDirectory(prefix="delivery-") as tmp:
        folder = Path(tmp)
        try:
            path, sha256, size = download(product, folder / product.resource_id)
        except hdx.HdxError as e:
            return refused(str(e), "hdx")
        reading["file"].update(bytes=size, sha256=sha256)
        try:
            layers = facts.read_file(path)
        except facts.UnreadableFile as e:
            return refused(str(e), "file")
        reading["layers"] = [asdict(layer) for layer in layers]
        no = proposals.refusal(layers)
        if no:
            return refused(*no)
        layer = layers[0]
        reading["proposals"] = _propose(
            layer, events, _analysed(product, layer, folder, lookup, download, area)
        )
    return _plain(reading)


def read_stored(
    path: Path,
    *,
    name: str,
    events: dict[str, Event] | None = None,
    area_files: Sequence[tuple[Path, str]] = (),
) -> dict:
    """The reading of a file kept in storage, such as a copy an adapter reads: by the same rules
    as ``read``, with no HDX record. ``path`` is the local copy and ``name`` its path in storage.
    The possible area files are given, not looked for: each is a local copy and its path in
    storage."""
    events = load_events() if events is None else events
    reading: dict = {
        "version": READING_VERSION,
        "file": {
            "source": "stored",
            "path": name,
            "name": PurePosixPath(name).name,
            "bytes": path.stat().st_size,
            "sha256": _checksum(path),
        },
        "hdx": {},
        "refused": None,
        "layers": [],
        "proposals": None,
    }
    try:
        layers = facts.read_file(path)
    except facts.UnreadableFile as e:
        reading["refused"] = {"reason": str(e), "rule": "file"}
        return _plain(reading)
    reading["layers"] = [asdict(layer) for layer in layers]
    no = proposals.refusal(layers)
    if no:
        reading["refused"] = {"reason": no[0], "rule": no[1]}
        return _plain(reading)
    layer = layers[0]
    candidates, skipped = [], []
    for local, kept in area_files:
        kept_name = PurePosixPath(kept).name
        try:
            why_not = _not_the_area(facts.read_file(local), layer)
        except facts.UnreadableFile as e:
            why_not = str(e)
        if why_not:
            skipped.append({"name": kept_name, "reason": why_not})
        else:
            candidates.append(
                {
                    "source": "stored",
                    "path": kept,
                    "name": kept_name,
                    "bytes": local.stat().st_size,
                    "sha256": _checksum(local),
                }
            )
    what = "was given as its analysed area, holds a few large areas and covers this file"
    reading["proposals"] = _propose(
        layer, events, _area_proposal(candidates, skipped, "given with this one", what)
    )
    return _plain(reading)


def _found(reading: dict) -> str:
    layer = reading["layers"][0]
    words = _KIND_WORDS[layer["kind"]]
    without = int(layer["shapes"].get("missing", 0)) + int(layer["shapes"].get("empty", 0))
    invalid = int(layer["shapes"].get("invalid", 0))
    if without or invalid:  # the count of rows is not the count of things that can be placed
        parts = [f"{layer['rows'] - without - invalid:,} {words}"]
        parts += [f"{without:,} without a shape"] if without else []
        parts += [f"{invalid:,} with an invalid shape"] if invalid else []
        what = f"{layer['driver']}, {layer['rows']:,} rows: {', '.join(parts)}"
    else:
        what = f"{layer['driver']}, {layer['rows']:,} {words}"
    by = reading["hdx"].get("organisation")
    licence = reading["hdx"].get("licence")
    return (
        what + (f", published on HDX by {by}" if by else "") + (f", {licence}" if licence else "")
    )


def summary(reading: dict) -> str:
    """The reading in plain text, as the confirmation page will put it."""
    if reading["refused"]:
        lines = [f"Could not be read: {reading['refused']['reason']}"]
        if reading["layers"]:
            lines.append(f"What we found: {_found(reading)}")
        return "\n".join(lines)
    p = reading["proposals"]
    lines = [f"What we found: {_found(reading)}"]

    names = {c["id"]: c["name"] for c in p["event"]["choices"]}
    if p["event"]["value"]:
        lines.append(f"Event: {names[p['event']['value']]}  ({p['event']['rule']})")
    else:
        lines.append(f"Event: choose one of {', '.join(names.values())}  ({p['event']['rule']})")

    damage = p["damage"]
    if damage["mode"] == "every_row":
        lines.append(
            f"Damage is in: no column. Every row is a damaged building  ({damage['rule']})"
        )
    elif damage["mode"] == "open":
        lines.append(
            f"Damage is in: choose one of {', '.join(damage['candidates'])}  ({damage['rule']})"
        )
    else:
        lines.append(f"Damage is in: {damage['column']}  ({damage['rule']})")
        column = next(c for c in reading["layers"][0]["columns"] if c["name"] == damage["column"])
        if damage["mode"] == "values":
            lines.append("Counts as damaged:")
            for value, mark in damage["marks"].items():
                rows = column["values"][value]
                lines.append(f"    {value:<24} {rows:>9,} rows   {mark.replace('_', ' ')}")
        else:
            low, high = column["range"]
            lines.append(f"Counts as damaged: needs a threshold between {low:g} and {high:g}")

    if p["ids"]["column"]:
        lines.append(f"Reference-building ids are in: {p['ids']['column']}  ({p['ids']['rule']})")

    analysed = p["analysed"]
    if analysed["area_file"]:
        lines.append(
            f"What was analysed: the area in {analysed['area_file']['name']}  ({analysed['rule']})"
        )
    else:
        lines.append(f"What was analysed: the rows themselves, or not stated  ({analysed['rule']})")
    for skipped in analysed["skipped"]:
        lines.append(f"    not used: {skipped['name']} ({skipped['reason']})")
    return "\n".join(lines)
