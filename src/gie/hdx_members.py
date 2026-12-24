"""Our copy of who belongs to a provider organisation on HDX: email fingerprints and nothing else.

The provider site lets a person sign in for an organisation when HDX says they belong to it
(ADR-0061). The site never talks to HDX and never holds an HDX key. This module is the other
side: it asks HDX once per organisation, keeps each member's ``email_hash`` and drops the rest
of the answer at once, and builds the small record the site reads.

Rules this module keeps, because HDX's answer describes real people:

* One request only: ``organization_show`` with its users. That answer carries no readable
  address. Nothing here asks for a single user's record.
* Only the fingerprint is kept. No name, user name, id or profile leaves ``reduce_organisation``.
* The key travels in one header, to one https address, and a redirect is never followed.
* An error says which request failed and the status. It never repeats what HDX wrote, the
  address that was asked, or the key.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

SOURCES = ("fixture", "hdx-dev", "hdx-prod")
MAX_MEMBERS = 2000  # the site refuses a longer copy too (api-spike/shared/lib.js)

_FINGERPRINT = re.compile(r"[0-9a-f]{32}")
_SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")  # an organisation's key on the provider site
_HDX_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{1,99}")  # an organisation's name (its id) on HDX
_MOMENT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_ADDRESS = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


class Malformed(ValueError):
    """HDX's answer, or a copy, is not shaped as expected. Never read as "nobody"."""


class Refused(RuntimeError):
    """The request was not made, or HDX did not answer it."""


def fingerprint(email: str) -> str:
    """HDX's ``email_hash`` for an address: MD5 of it, trimmed and lower-cased."""
    if not isinstance(email, str) or not _ADDRESS.fullmatch(email.strip()):
        raise Malformed("not an email address")
    return hashlib.md5(email.strip().lower().encode("utf-8")).hexdigest()


def reduce_organisation(payload: Any) -> list[str]:
    """The fingerprints of an organisation's members, from HDX's ``organization_show`` answer.

    A member counts when HDX has them as ``active`` and they are not an HDX sysadmin: HDX staff
    attached to a provider's organisation are not that provider. A member whose record cannot be
    read stops the reduction. They are named by position, never by anything HDX said about them.
    """
    if not isinstance(payload, dict):
        raise Malformed("HDX's answer is not an organisation")
    users = payload.get("users")
    if not isinstance(users, list):
        raise Malformed("HDX's answer has no list of users: was it asked for with include_users?")
    if len(users) > MAX_MEMBERS:
        raise Malformed(f"HDX's answer lists {len(users)} users, more than {MAX_MEMBERS}")
    kept: set[str] = set()
    for n, user in enumerate(users, start=1):
        where = f"member {n} of {len(users)}"
        if not isinstance(user, dict):
            raise Malformed(f"{where} is not a user record")
        state, sysadmin, email_hash = (
            user.get("state"),
            user.get("sysadmin"),
            user.get("email_hash"),
        )
        if not isinstance(state, str) or not state:
            raise Malformed(f"{where} has no state")
        if not isinstance(sysadmin, bool):
            raise Malformed(f"{where}: sysadmin is not true or false")
        if not isinstance(email_hash, str) or not _FINGERPRINT.fullmatch(email_hash):
            raise Malformed(f"{where} has no email_hash of 32 lower-case hex characters")
        if state == "active" and not sysadmin:
            kept.add(email_hash)
    return sorted(kept)


def member_copy(
    *,
    organisation: str,
    hdx_organisation: str,
    source: str,
    fingerprints: list[str],
    fetched_at: str,
) -> dict[str, Any]:
    """The record the provider site reads at ``_hdx_members/<organisation>.json``.

    ``source`` says where the members came from, so that made-up members or a development copy
    of HDX are never taken for HDX itself.
    """
    if not isinstance(organisation, str) or not _SLUG.fullmatch(organisation):
        raise Malformed("organisation is not an organisation's key on the provider site")
    if not isinstance(hdx_organisation, str) or not _HDX_NAME.fullmatch(hdx_organisation):
        raise Malformed("hdx_organisation is not an organisation's name on HDX")
    if source not in SOURCES:
        raise Malformed(f"source must be one of: {', '.join(SOURCES)}")
    if not isinstance(fetched_at, str) or not _MOMENT.fullmatch(fetched_at):
        raise Malformed("fetched_at must be a moment like 2026-12-23T10:00:00Z")
    if not isinstance(fingerprints, list) or len(fingerprints) > MAX_MEMBERS:
        raise Malformed(f"fingerprints must be a list of at most {MAX_MEMBERS}")
    for n, value in enumerate(fingerprints, start=1):
        if not isinstance(value, str) or not _FINGERPRINT.fullmatch(value):
            raise Malformed(
                f"fingerprint {n} of {len(fingerprints)} is not 32 lower-case hex characters"
            )
    return {
        "organisation": organisation,
        "hdx_organisation": hdx_organisation,
        "source": source,
        "fetched_at": fetched_at,
        "fingerprints": sorted(set(fingerprints)),
    }


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the Authorization header to another address. None is followed."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise Refused(f"HDX answered with a redirect (HTTP {code}); it was not followed")


def _site(base_url: str) -> str:
    """The address the key may be sent to: a plain https site, and nothing more specific."""
    parts = urllib.parse.urlsplit(base_url if isinstance(base_url, str) else "")
    plain = parts.scheme == "https" and parts.hostname and parts.netloc == parts.hostname
    if not plain or parts.path not in ("", "/") or parts.query or parts.fragment:
        raise Refused("the HDX address must be a plain https site, like https://example.org")
    return f"https://{parts.hostname}"


def fetch_organisation(
    base_url: str, token: str, hdx_organisation: str, *, opener: Any = None
) -> dict[str, Any]:
    """HDX's ``organization_show`` answer for one organisation, with its users.

    The caller passes it straight to ``reduce_organisation`` and keeps nothing else of it.
    """
    site = _site(base_url)
    if not isinstance(token, str) or not token.strip():
        raise Refused("no HDX key was given")
    if not isinstance(hdx_organisation, str) or not _HDX_NAME.fullmatch(hdx_organisation):
        raise Malformed("hdx_organisation is not an organisation's name on HDX")
    asked = f"organization_show for {hdx_organisation}"
    request = urllib.request.Request(
        f"{site}/api/3/action/organization_show",
        data=json.dumps(
            {"id": hdx_organisation, "include_users": True, "include_datasets": False}
        ).encode("utf-8"),
        headers={
            "Authorization": token.strip(),
            "Content-Type": "application/json",
            "User-Agent": "members-refresh",
        },
        method="POST",
    )
    opener = opener or urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(request, timeout=60) as response:
            raw = response.read()
    except urllib.error.HTTPError as e:
        # The status only. HDX's reply can name people, so none of it is repeated.
        raise Refused(f"{asked}: HDX refused or failed, HTTP {e.code}") from None
    except urllib.error.URLError as e:
        # The reason can carry the address that was asked, so only its kind is said.
        kind = type(e.reason).__name__ if not isinstance(e.reason, str) else "URLError"
        raise Refused(f"{asked}: HDX could not be reached ({kind})") from None
    try:
        answer = json.loads(raw)
    except ValueError:
        raise Malformed(f"{asked}: HDX's answer is not JSON") from None
    result = answer.get("result") if isinstance(answer, dict) else None
    if (
        not isinstance(answer, dict)
        or answer.get("success") is not True
        or not isinstance(result, dict)
    ):
        raise Malformed(f"{asked}: HDX's answer is not a successful result")
    if result.get("name") != hdx_organisation:
        raise Malformed(f"{asked}: HDX answered about another organisation")
    return result
