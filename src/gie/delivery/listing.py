"""The listing: every layer of a provider's HDX file, and where in the file it sits.

A provider picks the damage layer and the analysed area from a listing, whether the two came as
separate files, as two layers of one GeoPackage or as members of one zip. ``read`` goes from a
link to one JSON-ready dict and decides nothing: it does not say which layer is the damage and
which the area.

A listing is not the check of a delivery. ``reading.read`` is that, and it still takes a file
with one layer: nothing here loosens it.

A link or a file that cannot be used gives a listing whose ``refused`` holds the reason; it is
still a result, to be stored and shown. An unexpected error is not caught here, so that a job
that hits one fails instead of telling a provider their file was refused.

The shape of the listing:

    version      1
    file         hdx_dataset, hdx_resource, name, format, bytes, sha256, modified
                 (only hdx_resource when HDX refused; no bytes or sha256 before a download).
                 ``bytes`` and ``modified`` are what HDX stated when the file was read, so a
                 later change on HDX can be seen without reading the file again
    refused      null, or {reason, rule}; rule is "hdx" or "file"
    layers       one entry per layer: ``member``, then the fields of facts.Layer, columns
                 included. ``member`` is the path of the zip member the layer came from, and
                 null when the file is not a zip

A layer is told apart by three things together: the file (``file.hdx_resource``), ``member`` and
``name``. Two members of one zip can hold layers of the same name.

Names of layers, members and columns come from somebody else's file and are shown on a page. One
longer than ``MAX_NAME_CHARS``, or empty, is a refusal: a name cut short would no longer be the
name. ``check`` holds every such rule. ``read`` runs it on what it made, and a file whose listing
would not pass is refused with the reason: so ``read`` never makes a listing that the part of a
job that stores listings would throw out.
"""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import asdict
from pathlib import Path

from gie.delivery import facts, hdx

LISTING_VERSION = 1
MAX_NAME_CHARS = 200
MAX_LISTING_BYTES = 2**20  # as JSON; the Caraballeda file's listing is under 2,000 bytes
RULES = ("hdx", "file")
_FILE_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


class Malformed(ValueError):
    """What was handed over as a listing is not shaped like one."""


def _plain(listing: dict) -> dict:
    """The listing with plain JSON types only, exactly as it will be stored. A value that JSON
    cannot hold raises here, where it was made."""
    return json.loads(json.dumps(listing, allow_nan=False))


def read(
    link: str, *, max_bytes: int = hdx.MAX_BYTES, lookup=hdx.lookup, download=hdx.download
) -> dict:
    """The listing of the HDX file this link points at. The download is removed before it
    returns. ``max_bytes`` is one limit on the file, on each member of a zip as unpacked, and
    on a Parquet file as decoded: a file over it is refused, with the reason."""
    listing: dict = {"version": LISTING_VERSION, "file": {}, "refused": None, "layers": []}

    def refused(reason: str, rule: str) -> dict:
        listing["refused"] = {"reason": reason, "rule": rule}
        return _plain(listing)

    try:
        dataset, resource_id = hdx.parse_link(link)
    except hdx.HdxError as e:
        return refused(str(e), "hdx")
    listing["file"] = {"hdx_resource": resource_id}
    try:
        file = lookup(dataset, resource_id)
    except hdx.HdxError as e:
        return refused(str(e), "hdx")
    listing["file"] = {
        "hdx_dataset": file.dataset_id,
        "hdx_resource": file.resource_id,
        "name": file.name,
        "format": file.format,
        "bytes": file.bytes,
        "modified": file.modified,
    }
    with tempfile.TemporaryDirectory(prefix="listing-") as tmp:
        try:
            path, sha256, size = download(file, Path(tmp) / file.resource_id, max_bytes=max_bytes)
        except hdx.HdxError as e:
            return refused(str(e), "hdx")
        listing["file"].update(bytes=size, sha256=sha256)
        try:
            members = facts.members(path, max_member_bytes=max_bytes, max_decoded_bytes=max_bytes)
        except facts.UnreadableFile as e:
            return refused(str(e), "file")
    listing["layers"] = [{"member": m.member, **asdict(m.layer)} for m in members]
    made = _plain(listing)
    try:
        check(made)
    except Malformed as e:
        listing["layers"] = []
        return refused(f"what the file holds cannot be listed: {e}", "file")
    return made


def _name(value: object, what: str) -> None:
    if not isinstance(value, str) or not 0 < len(value) <= MAX_NAME_CHARS:
        raise Malformed(f"{what} is not a name of 1 to {MAX_NAME_CHARS} characters")


def check(value: object) -> None:
    """Raise ``Malformed`` unless ``value`` is shaped like a listing. The part of a job that
    holds a key stores a listing made by the part that opened somebody else's file, so it
    checks what it was handed before it keeps it: the shape, every name, and the size."""
    if not isinstance(value, dict) or set(value) != {"version", "file", "refused", "layers"}:
        raise Malformed("it is not a record of version, file, refused and layers")
    if value["version"] != LISTING_VERSION:
        raise Malformed(f"its version is not {LISTING_VERSION}")
    file, refused, layers = value["file"], value["refused"], value["layers"]
    if not isinstance(file, dict):
        raise Malformed("file is not a record")
    if "hdx_resource" in file and not (
        isinstance(file["hdx_resource"], str) and _FILE_ID.fullmatch(file["hdx_resource"])
    ):
        raise Malformed("file.hdx_resource is not a file's id on HDX")
    if refused is not None and not (
        isinstance(refused, dict)
        and set(refused) == {"reason", "rule"}
        and isinstance(refused["reason"], str)
        and refused["rule"] in RULES
    ):
        raise Malformed(f"refused is not null or a reason with one of the rules {RULES}")
    if not isinstance(layers, list) or (refused and layers):
        raise Malformed("layers is not a list, or a refused file has layers")
    seen = set()
    for layer in layers:
        if not isinstance(layer, dict):
            raise Malformed("a layer is not a record")
        if layer.get("member") is not None:
            _name(layer["member"], "a layer's member")
        _name(layer.get("name"), "a layer's name")
        rows = layer.get("rows")
        if not isinstance(rows, int) or isinstance(rows, bool) or rows < 0:
            raise Malformed("a layer's rows is not a count")
        if layer.get("kind") not in facts.KINDS:
            raise Malformed("a layer's kind is not one this reader gives")
        if not isinstance(layer.get("columns"), list):
            raise Malformed("a layer's columns is not a list")
        for column in layer["columns"]:
            _name(column.get("name") if isinstance(column, dict) else None, "a column's name")
        if (layer["member"], layer["name"]) in seen:
            raise Malformed("two layers have the same member and name")
        seen.add((layer["member"], layer["name"]))
    try:
        size = len(json.dumps(value, allow_nan=False))
    except (TypeError, ValueError) as e:
        raise Malformed(f"it cannot be written as JSON: {e}") from e
    if size > MAX_LISTING_BYTES:
        raise Malformed(f"it is larger than {MAX_LISTING_BYTES} bytes as JSON")


def summary(listing: dict) -> str:
    """The listing in plain text: the file, then one line per layer."""
    if listing["refused"]:
        return f"Could not be read: {listing['refused']['reason']}"
    lines = [f"{listing['file']['name']}: {len(listing['layers'])} layer(s)"]
    for layer in listing["layers"]:
        place = f"{layer['member']} > " if layer["member"] else ""
        shapes = ", ".join(f"{n} {kind}" for kind, n in layer["geometry"].items()) or "no shapes"
        lines.append(
            f"  {place}{layer['name']}: {layer['rows']} rows ({shapes}), "
            f"{len(layer['columns'])} columns"
        )
    return "\n".join(lines)
