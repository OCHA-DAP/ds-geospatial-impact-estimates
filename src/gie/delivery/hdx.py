"""From a provider's HDX link to a verified local file.

Three steps, in this order, and nothing here opens the file's contents:

1. ``parse_link`` takes the dataset and the file id out of the link.
2. ``lookup`` asks HDX for the dataset's record (``package_show``, public) and accepts the file
   only when HDX says it is an upload that HDX stores itself.
3. ``download`` streams the file into a folder. It follows a redirect only into HDX's file
   store, under that file's own folder, stops when more bytes arrive than expected, and returns
   the SHA-256 checksum and the size.

A link or a file that cannot be used raises ``HdxError`` with a reason written for the provider.
Anything else (HDX down, a timeout, a full disk) is not caught: that is a crash, not a refusal.
"""

from __future__ import annotations

import hashlib
import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

HDX = "https://data.humdata.org"
# Where HDX keeps uploaded files. A download address redirects here once, to <file id>/<name>.
STORE = "https://s3.us-east-1.amazonaws.com/hdx-production-filestore/resources/"
MAX_BYTES = 500 * 1024 * 1024
USER_AGENT = "delivery-reader/0.1"

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_FILE_PATH = re.compile(rf"^/dataset/([^/]+)/resource/({_UUID})(?:/|/download/[^/]+/?)?$", re.I)
_DATASET_PATH = re.compile(r"^/dataset/[^/]+/?$")
_ID = re.compile(rf"^{_UUID}$", re.I)
_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{1,99}$")  # a dataset's or an organisation's name on HDX
_COUNTRY = re.compile(r"^[a-z]{3}$")  # a country as HDX names it: three letters, lower case
SEARCH_ROWS = 100  # datasets asked for per request
MAX_TEXT_CHARS = 500  # of a title or a period, kept for a page to show


class HdxError(ValueError):
    """The link or the file cannot be used. The message is written for the provider."""


@dataclass(frozen=True)
class Sibling:
    """Another file of the same dataset."""

    resource_id: str
    name: str
    format: str
    bytes: int | None
    is_upload: bool


@dataclass(frozen=True)
class HdxFile:
    dataset_id: str
    resource_id: str
    name: str  # file name: the last part of HDX's download address
    format: str
    bytes: int | None  # as HDX states it; None when HDX states none
    url: str
    record: dict[str, object]  # what HDX states about the dataset, shown to the provider
    siblings: tuple[Sibling, ...]
    modified: str | None = None  # when HDX says the file last changed; None when it says nothing


def parse_link(link: str) -> tuple[str, str]:
    """(dataset name or id, file id) from a link to one file on HDX."""
    try:
        parts = urllib.parse.urlsplit(link.strip())
    except ValueError as e:  # for example a bracket with no end: not an address at all
        raise HdxError(f"not a link to a file on HDX: it cannot be read as an address ({e})") from e
    if parts.scheme != "https" or parts.netloc != urllib.parse.urlsplit(HDX).netloc:
        raise HdxError(f"not a link to a file on HDX: it has to start with {HDX}/dataset/")
    if _DATASET_PATH.match(parts.path):
        raise HdxError(
            "this link is to a whole dataset, not to one file: "
            "open the file's own page on HDX and copy that link"
        )
    found = _FILE_PATH.match(parts.path)
    if not found:
        raise HdxError(
            f"not a link to a file on HDX: expected {HDX}/dataset/<dataset>/resource/<file id>"
        )
    return found.group(1), found.group(2).lower()


def _size(resource: dict) -> int | None:
    size = resource.get("size")
    return size if isinstance(size, int) and not isinstance(size, bool) else None


def _file_name(resource: dict) -> str:
    """The last part of the file's address, or HDX's name for it when the address has none."""
    last = urllib.parse.urlsplit(str(resource.get("url") or "")).path.rsplit("/", 1)[-1]
    return last or str(resource.get("name") or "")


def file_from_record(record: dict, resource_id: str) -> HdxFile:
    """The file with this id, from a dataset record (the ``result`` of ``package_show``)."""
    dataset_id = str(record["id"])
    # ids become folder names and parts of addresses further on: nothing but an id passes
    for an_id in [dataset_id, *(str(r.get("id")) for r in record["resources"])]:
        if not _ID.match(an_id):
            raise HdxError(f"HDX's record holds an id that is not an id: {an_id[:60]!r}")
    found = [r for r in record["resources"] if r.get("id") == resource_id]
    if not found:
        raise HdxError(f"HDX's dataset has no file with that id ({resource_id})")
    res = found[0]
    if res.get("url_type") != "upload":
        raise HdxError(
            "not a file stored by HDX: this one is a link to somewhere else, "
            "and only files uploaded to HDX are read"
        )
    url = str(res.get("url") or "")
    name = _file_name(res)
    if not url.startswith(
        f"{HDX}/dataset/{dataset_id}/resource/{resource_id}/download/"
    ) or name in ("", ".", ".."):
        raise HdxError("HDX gives this file a download address outside HDX's download path")
    method = record.get("methodology")
    changed = res.get("last_modified")
    facts: dict[str, object] = {
        "organisation": (record.get("organization") or {}).get("title"),
        "title": record.get("title"),
        "licence": record.get("license_title") or record.get("license_id"),
        "method": record.get("methodology_other") if method == "Other" else method,
        "caveats": record.get("caveats"),
        "period": record.get("dataset_date"),
        "countries": [g.get("title") for g in record.get("groups") or []],
        "dataset_name": record.get("name"),
    }
    siblings = tuple(
        Sibling(
            resource_id=str(r.get("id")),
            name=_file_name(r),
            format=str(r.get("format") or ""),
            bytes=_size(r),
            is_upload=r.get("url_type") == "upload",
        )
        for r in record["resources"]
        if r.get("id") != resource_id
    )
    return HdxFile(
        dataset_id=dataset_id,
        resource_id=resource_id,
        name=name,
        format=str(res.get("format") or ""),
        bytes=_size(res),
        url=url,
        record=facts,
        siblings=siblings,
        modified=changed if isinstance(changed, str) else None,
    )


class OnlyTo(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to an address that starts with ``prefix``; refuse any other."""

    def __init__(self, prefix: str):
        self.prefix = prefix

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith(self.prefix):
            # the query part of a storage address is a temporary key: never repeat it
            raise HdxError("refused a redirect to " + newurl.split("?")[0].split("#")[0])
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener(redirect_prefix: str) -> urllib.request.OpenerDirector:
    import certifi  # the list of trusted certificates; it opens no data file

    https = urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where()))
    opener = urllib.request.build_opener(https, OnlyTo(redirect_prefix))
    opener.addheaders = [("User-Agent", USER_AGENT)]
    return opener


def _fetch_json(url: str) -> dict:
    with _opener(HDX + "/").open(url, timeout=30) as response:
        return json.load(response)


def _open_stream(url: str, redirect_prefix: str) -> Iterator[bytes]:
    with _opener(redirect_prefix).open(url, timeout=120) as response:
        while chunk := response.read(1 << 20):
            yield chunk


def lookup(
    dataset: str, resource_id: str, *, fetch_json: Callable[[str], dict] | None = None
) -> HdxFile:
    """Ask HDX for the dataset's record and return the file, checked. Reads no file."""
    url = f"{HDX}/api/3/action/package_show?id={urllib.parse.quote(dataset, safe='')}"
    try:
        answer = (fetch_json or _fetch_json)(url)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise HdxError(
                "HDX has no dataset at this link: "
                "check the link, or whether the dataset was removed"
            ) from e
        if e.code == 403:
            raise HdxError(
                "HDX does not let this dataset be read: "
                "it may be private, and only public datasets are read"
            ) from e
        raise
    return file_from_record(answer["result"], resource_id)


def _text(value: object) -> str | None:
    return None if value is None else str(value)[:MAX_TEXT_CHARS]


def dataset_summary(record: dict) -> dict:
    """What our copy of an organisation's datasets keeps of one dataset record: enough to show
    it and to tell whether a file changed. Ids and names become parts of addresses and of
    records' names further on, so nothing but an id or a name passes."""
    dataset_id, name = str(record.get("id")), str(record.get("name"))
    if not _ID.match(dataset_id) or not _NAME.match(name):
        raise HdxError(
            f"HDX's search returned a dataset whose id or name is not one: {dataset_id[:60]!r}"
        )
    files = []
    for res in record.get("resources") or []:
        if not _ID.match(str(res.get("id"))):
            raise HdxError(
                f"HDX's dataset {name} holds a file whose id is not an id: "
                f"{str(res.get('id'))[:60]!r}"
            )
        changed = res.get("last_modified")
        files.append(
            {
                "id": str(res["id"]).lower(),
                "name": _file_name(res)[:MAX_TEXT_CHARS],
                "format": str(res.get("format") or "")[:MAX_TEXT_CHARS],
                "bytes": _size(res),
                "modified": changed if isinstance(changed, str) else None,
                "stored_by_hdx": res.get("url_type") == "upload",
            }
        )
    return {
        "id": dataset_id.lower(),
        "name": name,
        "title": _text(record.get("title")),
        "period": _text(record.get("dataset_date")),
        "countries": [_text(g.get("title")) for g in record.get("groups") or []],
        "country_codes": [str(g.get("name") or "")[:10] for g in record.get("groups") or []],
        "organisation": (record.get("organization") or {}).get("name"),
        "files": files,
    }


def organisation_datasets(
    name: str, countries: Sequence[str], *, fetch_json: Callable[[str], dict] | None = None
) -> list[dict]:
    """The public datasets HDX lists for the organisation with this name on HDX, in any of
    these countries (as HDX names them: "ven"), as HDX's own records. HDX's public search: no
    key, and no file is read."""
    if not _NAME.match(name):
        raise HdxError(f"not an organisation's name on HDX: {name[:60]!r}")
    if not countries or not all(isinstance(c, str) and _COUNTRY.match(c) for c in countries):
        raise HdxError(f"not a list of countries as HDX names them: {list(countries)[:5]!r}")
    wanted = urllib.parse.quote(f"organization:{name} AND groups:({' OR '.join(countries)})")
    found: list[dict] = []
    while True:
        url = f"{HDX}/api/3/action/package_search?fq={wanted}&rows={SEARCH_ROWS}&start={len(found)}"
        result = (fetch_json or _fetch_json)(url)["result"]
        found += result["results"]
        if not result["results"] or len(found) >= result["count"]:
            return found


def download(
    file: HdxFile,
    folder: Path,
    *,
    open_stream: Callable[[str, str], Iterator[bytes]] | None = None,
    max_bytes: int = MAX_BYTES,
) -> tuple[Path, str, int]:
    """Stream the file into ``folder``; return (path, sha256, bytes). A refused or failed
    download leaves no file behind."""
    if file.bytes is not None and file.bytes > max_bytes:
        raise HdxError(
            f"the file is larger than the {max_bytes} bytes this reader takes: "
            f"HDX states {file.bytes} bytes"
        )
    limit = file.bytes if file.bytes is not None else max_bytes
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / file.name
    digest = hashlib.sha256()
    got = 0
    try:
        with open(path, "wb") as out:
            for chunk in (open_stream or _open_stream)(file.url, STORE + file.resource_id + "/"):
                got += len(chunk)
                if got > limit:
                    if file.bytes is not None:
                        raise HdxError(
                            f"more than the {file.bytes} bytes HDX states for this file "
                            "arrived; stopped"
                        )
                    raise HdxError(
                        f"the file is larger than the {max_bytes} bytes this reader takes; stopped"
                    )
                digest.update(chunk)
                out.write(chunk)
        if file.bytes is not None and got != file.bytes:
            raise HdxError(
                f"HDX states {file.bytes} bytes for this file and {got} arrived: "
                "the file may be changing, try again later"
            )
    except urllib.error.HTTPError as e:
        path.unlink(missing_ok=True)
        if e.code in (403, 404):
            raise HdxError(
                f"HDX did not serve the file (HTTP {e.code}): it may have been removed"
            ) from e
        raise
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path, digest.hexdigest(), got
