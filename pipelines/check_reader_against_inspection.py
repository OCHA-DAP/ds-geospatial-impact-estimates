r"""The delivery reader's exit test: its facts against the inspection of 2026-12-07.

On 2026-12-07, 28 files of 8 HDX datasets were inspected by hand-run throwaway code, and what was
found for each was recorded. That record is not in this repository (it names providers' files);
it is in the maintainer's main checkout, in docs/provider-sign-in/file-inspection-2026-12-07/.
This script reads the same 28 files with `pipelines/delivery.py read` and compares.

Two safeguards, because this runs by hand on a machine that holds storage keys:

- Before anything is read, HDX's current record of every file is compared with the record stored
  on the day of the inspection (size and last-modified time). If any file changed, nothing is
  read: a changed file is one that was never opened before.
- Every reading goes through `delivery.py read`, so through the separate process with an empty
  environment. This process opens no file.

It prints one numbered line per file and no dataset or file name.

Run:
    uv run python pipelines/check_reader_against_inspection.py --inspection DIR \
        --expect-cells ID8 ID8

`--expect-cells` takes the first 8 characters of the ids of the files that hold grid cells which
the inspection took for buildings: for those the reader has to say "cells".

Exit code 0: every file agrees. 1: a file differs. 2: HDX's copy of a file changed; nothing read.
"""

from __future__ import annotations

import argparse
import csv
import json
import ssl
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from gie.delivery import hdx

DELIVERY = Path(__file__).resolve().parent / "delivery.py"

# How the inspection's description of a layer ("mode") starts -> the reader's kind.
KIND_OF_MODE = (
    ("building-sized polygons", "building_polygons"),
    ("points", "points"),
    ("equal-sized cells", "cells"),
    ("a few large shapes", "areas"),
    ("large polygons", "areas"),
    ("table with no coordinates", "table"),
    ("a coloured picture", "raster"),
    ("class raster", "raster"),
    ("continuous raster", "raster"),
)


def _fetch_json(url: str) -> dict:
    import certifi

    https = urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where()))
    opener = urllib.request.build_opener(https, hdx.OnlyTo(hdx.HDX + "/"))
    opener.addheaders = [("User-Agent", hdx.USER_AGENT)]
    with opener.open(url, timeout=60) as response:
        return json.load(response)


def changed_on_hdx(files: list[tuple[str, str]], records: Path, fetch_json=None) -> list[str]:
    """One line per file whose size or last-modified time on HDX differs from the stored record."""
    out = []
    current: dict[str, dict] = {}
    for number, (dataset, file_id) in enumerate(files, 1):
        stored = json.loads((records / f"{dataset}.json").read_text())["result"]["resources"]
        if dataset not in current:
            fetch = fetch_json or _fetch_json
            answer = fetch(f"{hdx.HDX}/api/3/action/package_show?id={dataset}")
            current[dataset] = {r["id"]: r for r in answer["result"]["resources"]}
        then = next(r for r in stored if r["id"] == file_id)
        now = current[dataset].get(file_id)
        if now is None:
            out.append(f"file {number:02}: no longer on HDX")
        elif (now.get("size"), now.get("last_modified")) != (
            then.get("size"),
            then.get("last_modified"),
        ):
            out.append(
                f"file {number:02}: changed on HDX since the inspection "
                f"(size {then.get('size')} -> {now.get('size')}, "
                f"modified {then.get('last_modified')} -> {now.get('last_modified')})"
            )
    return out


def expected_kind(mode: str) -> str:
    for start, kind in KIND_OF_MODE:
        if mode.startswith(start):
            return kind
    raise ValueError(
        f"the inspection describes a layer in a way this script does not know: {mode!r}"
    )


def differences(reading: dict, record: dict, kind: str) -> list[str]:
    """What the reading says differently from the inspection's record of the same file."""
    if not reading["layers"]:
        return [f"not read: {(reading['refused'] or {}).get('reason')}"]
    if len(reading["layers"]) != 1:
        return [f"{len(reading['layers'])} layers != 1"]
    layer = reading["layers"][0]
    out = []
    if layer["kind"] != kind:
        out.append(f"kind {layer['kind']} != {kind}")
    if kind == "raster":
        return out
    if layer["rows"] != record["rows"]:
        out.append(f"rows {layer['rows']} != {record['rows']}")
    ours, theirs = (
        sorted(c["name"] for c in layer["columns"]),
        sorted(c["col"] for c in record["columns"]),
    )
    if ours != theirs:
        out.append(f"columns {ours} != {theirs}")
    box = record.get("bbox4326")
    both = layer["extent"] is not None and box is not None
    far = both and any(abs(a - b) > 0.001 for a, b in zip(layer["extent"], box, strict=True))
    if far or (layer["extent"] is None) != (box is None):
        out.append(f"extent {layer['extent']} != {box}")
    if layer["geometry"] and layer["driver"] != "CSV" and layer["crs"] != record["crs"]:
        out.append(f"coordinate system {layer['crs']} != {record['crs']}")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--inspection", type=Path, required=True, help="the folder of the inspection record"
    )
    ap.add_argument("--expect-cells", nargs="*", default=[], metavar="ID8")
    ap.add_argument("--keep", type=Path, help="keep the readings in this folder")
    args = ap.parse_args(argv)

    with open(args.inspection / "downloads.tsv", newline="") as handle:
        rows = [(r[0], r[1]) for r in csv.reader(handle, delimiter="\t")]
    report = json.loads((args.inspection / "report.json").read_text())
    recorded = {
        key.split(" | ")[1]: recs for files in report.values() for key, recs in files.items()
    }

    changed = changed_on_hdx(rows, args.inspection / "hdx-records")
    if changed:
        print("\n".join(changed))
        print(
            f"{len(changed)} of {len(rows)} files changed on HDX since the inspection. "
            "Nothing was read."
        )
        return 2
    print(
        f"HDX still holds all {len(rows)} files as they were inspected "
        "(size and last-modified time)."
    )

    differing = 0
    with tempfile.TemporaryDirectory(prefix="reader-check-") as tmp:
        folder = args.keep or Path(tmp)
        folder.mkdir(parents=True, exist_ok=True)
        for number, (dataset, file_id) in enumerate(rows, 1):
            out = folder / f"{number:02}.json"
            link = f"{hdx.HDX}/dataset/{dataset}/resource/{file_id}"
            done = subprocess.run(
                [sys.executable, str(DELIVERY), "read", link, "--out", str(out)],
                capture_output=True,
                text=True,
            )
            if done.returncode != 0:
                differing += 1
                last = (done.stderr.strip().splitlines() or ["no error text"])[-1]
                print(f"file {number:02}: the reading failed: {last}")
                continue
            record = next(r for r in recorded[file_id[:8]] if "zip_members" not in r)
            kind = "cells" if file_id[:8] in args.expect_cells else expected_kind(record["mode"])
            found = differences(json.loads(out.read_text()), record, kind)
            differing += bool(found)
            print(f"file {number:02}: " + ("; ".join(found) if found else f"ok ({kind})"))
    print(f"{len(rows)} files: {len(rows) - differing} ok, {differing} differ")
    return 1 if differing else 0


if __name__ == "__main__":
    raise SystemExit(main())
