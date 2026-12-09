"""Read a provider's HDX file, and turn a provider's answers into a specification. By hand.

The two halves of a delivery with no adapter (issue 187; design in
docs/superpowers/specs/2026-12-08-automatic-processing-design.md):

    read       a link to one file on HDX  ->  a reading: what the file holds, what the reader
               proposes, or why the file was refused
    specify    a reading + the answers    ->  the specification the pipeline will process
    normalise  a specification + its file ->  the file's rows, each marked damaged, not damaged
               or not assessed (the first part of the generic step)

`read` and `normalise` open a file somebody else made. They therefore run in a separate process
that is given nothing of this shell (no storage key, no token) and only the few GDAL drivers the
reader uses. Until the scheduled job exists, run them only on files that were opened before.

It touches no storage and no pipeline output: it reads from HDX and writes the files you name.

Run:
    uv run python pipelines/delivery.py read LINK --out reading.json
    uv run python pipelines/delivery.py specify --reading reading.json --answers answers.json

LINK is the address of one file's page on HDX:
https://data.humdata.org/dataset/<dataset>/resource/<file id>
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from gie.delivery import facts, normalise, reading, specification

CHILD_TIMEOUT_S = 600
STOPPED = 3  # the normalising process stopped for a reason written for the provider


def child_command(link: str, out: Path) -> list[str]:
    """This script again, isolated (-I: no environment variables, no user packages), told to do
    the reading itself and to write it to `out`."""
    script = str(Path(__file__).resolve())
    return [sys.executable, "-I", script, "read", link, "--in-this-process", "--out", str(out)]


def child_environment() -> dict[str, str]:
    """All the reading process is started with. Nothing of this shell goes in. GDAL_SKIP takes
    away every driver the reader does not use, so that in that process a file's content cannot
    choose a driver that reads other files or other machines."""
    return {"GDAL_SKIP": ",".join(facts.drivers_to_skip())}


def _read(link: str, out: Path | None, in_this_process: bool) -> int:
    if in_this_process:
        result = reading.read(link)
        if out:
            out.write_text(json.dumps(result, indent=1))
        print(reading.summary(result))
        return 0
    with tempfile.TemporaryDirectory(prefix="delivery-reading-") as tmp:
        target = out or Path(tmp) / "reading.json"
        child = subprocess.run(
            child_command(link, target),
            env=child_environment(),
            capture_output=True,
            text=True,
            timeout=CHILD_TIMEOUT_S,
        )
        if child.returncode != 0:
            last = (child.stderr.strip().splitlines() or ["it wrote no error text"])[-1]
            print(f"The reading failed. This is an error, not a refusal: {last}", file=sys.stderr)
            return 1
        result = json.loads(target.read_text())
    print(reading.summary(result))
    return 0


def normalise_command(spec: Path, file: Path, area: Path | None, out: Path) -> list[str]:
    """This script again, isolated as for `read`, told to normalise in that process."""
    script = str(Path(__file__).resolve())
    command = [sys.executable, "-I", script, "normalise", "--spec", str(spec), "--file", str(file)]
    if area:
        command += ["--area", str(area)]
    return command + ["--out", str(out), "--in-this-process"]


def _normalise(spec: Path, file: Path, area: Path | None, out: Path, in_this_process: bool) -> int:
    """0: the marked rows are in `out`. 1: stopped, with the reason for the provider. 2: an error
    of ours, not a reason to give anyone."""
    if in_this_process:
        specification_ = json.loads(spec.read_text())
        out.mkdir(parents=True, exist_ok=True)
        try:
            rows = normalise.normalise(specification_, file)
            shapes = normalise.normalise_area(specification_, area) if area else None
        except normalise.NormaliseError as e:
            (out / "stopped.json").write_text(json.dumps({"reason": str(e)}))
            return STOPPED
        rows.to_parquet(out / "delivered.parquet")
        if shapes is not None:
            shapes.to_parquet(out / "area.parquet")
        summary = {
            "rows": len(rows),
            "marks": dict(Counter(rows["damage"])),
            "with_id": int(rows["ref_id"].notna().sum()),
            "with_shape": int(rows.geometry.notna().sum()),
        }
        print(json.dumps(summary))
        return 0
    child = subprocess.run(
        normalise_command(spec, file, area, out),
        env=child_environment(),
        capture_output=True,
        text=True,
        timeout=CHILD_TIMEOUT_S,
    )
    if child.returncode == STOPPED:
        reason = json.loads((out / "stopped.json").read_text())["reason"]
        print(f"Could not be normalised: {reason}", file=sys.stderr)
        return 1
    if child.returncode != 0:
        last = (child.stderr.strip().splitlines() or ["it wrote no error text"])[-1]
        print(f"Normalising failed. This is an error, not a refusal: {last}", file=sys.stderr)
        return 2
    print(child.stdout.strip())
    return 0


def _specify(reading_file: Path, answers_file: Path, out: Path | None) -> int:
    try:
        spec = specification.build(
            json.loads(reading_file.read_text()), json.loads(answers_file.read_text())
        )
    except specification.SpecificationError as e:
        print(f"The answers do not fit the reading: {e}", file=sys.stderr)
        return 1
    text = json.dumps(spec, indent=1)
    if out:
        out.write_text(text)
    else:
        print(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = ap.add_subparsers(dest="command", required=True)
    read = commands.add_parser("read", help="read one HDX file into a reading")
    read.add_argument("link", help="the link to one file on HDX")
    read.add_argument("--out", type=Path, help="write the reading (JSON) here")
    read.add_argument(
        "--in-this-process",
        action="store_true",
        help="do the reading in this process (what the separate process is started with)",
    )
    specify = commands.add_parser(
        "specify", help="build a specification from a reading and answers"
    )
    specify.add_argument("--reading", type=Path, required=True, help="a reading written by `read`")
    specify.add_argument(
        "--answers", type=Path, required=True, help="the provider's answers (JSON)"
    )
    specify.add_argument(
        "--out", type=Path, help="write the specification here (default: print it)"
    )
    norm = commands.add_parser(
        "normalise", help="mark a delivery's rows by its specification (in a separate process)"
    )
    norm.add_argument("--spec", type=Path, required=True, help="a specification (JSON)")
    norm.add_argument("--file", type=Path, required=True, help="the local copy of its file")
    norm.add_argument("--area", type=Path, help="the local copy of its area file, if it has one")
    norm.add_argument("--out", type=Path, required=True, help="a folder for what it writes")
    norm.add_argument(
        "--in-this-process",
        action="store_true",
        help="normalise in this process (what the separate process is started with)",
    )
    args = ap.parse_args(argv)
    if args.command == "read":
        return _read(args.link, args.out, args.in_this_process)
    if args.command == "normalise":
        return _normalise(args.spec, args.file, args.area, args.out, args.in_this_process)
    return _specify(args.reading, args.answers, args.out)


if __name__ == "__main__":
    raise SystemExit(main())
