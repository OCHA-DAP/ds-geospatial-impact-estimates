"""Make our copy of who belongs to a provider organisation on HDX (ADR-0061).

Writes one small record, `<out>/_hdx_members/<organisation>.json`, holding email fingerprints
and nothing else about anyone. The provider site reads that record from its registry folder; it
never talks to HDX. Two ways to make it:

  fixture   from a list of addresses of ours (test members), one per line in a file
  hdx       from HDX's development site, with the key in HDX_DEV_API_TOKEN and the site's
            address in HDX_DEV_URL (both in .env, never on the command line)

It prints how many fingerprints it wrote: no address, no fingerprint, no key. It refuses to
write the record, or to read the list of addresses, anywhere git would track: this repository
is public. Putting the record in the registry folder is a separate step, done by hand.

Run:
  uv run python pipelines/hdx_members.py fixture --organisation <key> --hdx-organisation <name> \
      --addresses <file outside git> --out <folder outside git>
  uv run python pipelines/hdx_members.py hdx --organisation <key> --hdx-organisation <name> \
      --out <folder outside git>
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

from gie import hdx_members

REPO = Path(__file__).resolve().parents[1]


def _git(folder: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(folder), *args],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "LC_ALL": "C"},
    )


def _outside_git(path: Path, what: str) -> Path:
    """`path`, once it is certain git will not track it: in no repository, or ignored by its own.

    The repository asked is the one the path is in, which need not be this one: another checkout
    of it (the main one, when this runs from a worktree) is as public. If git cannot say, the
    answer is no.
    """
    path = path.expanduser().resolve()
    here = next(p for p in (path, *path.parents) if p.is_dir())  # the nearest folder that exists
    try:
        inside = _git(here, "rev-parse", "--is-inside-work-tree")
        if inside.returncode != 0 and "not a git repository" in inside.stderr:
            return path
        ignored = _git(here, "check-ignore", "-q", str(path)).returncode
    except OSError as e:
        raise SystemExit(
            f"git could not be asked whether it would track {what} ({type(e).__name__}). "
            "Nothing was read or written."
        ) from None
    if inside.returncode != 0 or inside.stdout.strip() != "true" or ignored != 0:
        raise SystemExit(
            f"{what} is inside a git repository that would track it, or git could not say. "
            "Use a path outside any repository, or one git ignores. Nothing was read or written."
        )
    return path


def _fixture_fingerprints(addresses: Path) -> list[str]:
    found = []
    for n, line in enumerate(addresses.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            found.append(hdx_members.fingerprint(line))
        except hdx_members.Malformed:
            # The line is not repeated: the file holds addresses.
            raise SystemExit(f"line {n} of the list of addresses is not an email address") from None
    return found


def _hdx_fingerprints(hdx_organisation: str) -> list[str]:
    load_dotenv(REPO / ".env")
    site, token = os.environ.get("HDX_DEV_URL"), os.environ.get("HDX_DEV_API_TOKEN")
    missing = [n for n, v in (("HDX_DEV_URL", site), ("HDX_DEV_API_TOKEN", token)) if not v]
    if missing:
        raise SystemExit(f"not set in the environment or .env: {', '.join(missing)}")
    return hdx_members.reduce_organisation(
        hdx_members.fetch_organisation(site, token, hdx_organisation)
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("how", choices=["fixture", "hdx"])
    parser.add_argument("--organisation", required=True, help="the organisation's key on the site")
    parser.add_argument("--hdx-organisation", required=True, help="its name (id) on HDX")
    parser.add_argument("--addresses", type=Path, help="fixture: a file of addresses, one a line")
    parser.add_argument("--out", type=Path, required=True, help="a folder git does not track")
    args = parser.parse_args(argv)

    out = _outside_git(args.out, "--out")
    try:
        if args.how == "fixture":
            if args.addresses is None:
                raise SystemExit("fixture needs --addresses")
            source = "fixture"
            fingerprints = _fixture_fingerprints(_outside_git(args.addresses, "--addresses"))
        else:
            source = "hdx-dev"
            fingerprints = _hdx_fingerprints(args.hdx_organisation)
        copy = hdx_members.member_copy(
            organisation=args.organisation,
            hdx_organisation=args.hdx_organisation,
            source=source,
            fingerprints=fingerprints,
            fetched_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
    except (hdx_members.Malformed, hdx_members.Refused) as e:
        raise SystemExit(f"no copy was written: {e}") from None

    target = out / "_hdx_members" / f"{copy['organisation']}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(copy, indent=2) + "\n", encoding="utf-8")
    target.chmod(0o600)
    print(
        f"{copy['organisation']} ({copy['source']}): {len(copy['fingerprints'])} fingerprints "
        f"written to {target}"
    )


if __name__ == "__main__":
    main(sys.argv[1:])
