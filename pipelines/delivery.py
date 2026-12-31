"""Read a provider's HDX file, and turn a provider's answers into a specification. By hand.

The two halves of a delivery with no adapter (issue 187; design in
docs/superpowers/specs/2026-12-08-automatic-processing-design.md):

    read       a link to one file on HDX  ->  a reading: what the file holds, what the reader
               proposes, or why the file was refused
    layers     a link to one file on HDX  ->  a listing: every layer of the file and where in
               it the layer sits, for the provider to pick from
    specify    a reading + the answers    ->  the specification the pipeline will process
    normalise  a specification + its file ->  the file's rows, each marked damaged, not damaged
               or not assessed (the first part of the generic step)
    read-stored a copy kept in storage    ->  a reading, by the same rules as `read`
    process    a specification + its file ->  normalise, then place the rows on the event's
               reference buildings and compute the facts per unit (the whole generic step,
               by hand: it reads storage and writes only the folder you name)
    preview    what `process` wrote       ->  a map of the placed delivery and a page to view it

`read`, `layers`, `read-stored` and `normalise` open a file somebody else made. They therefore
run in a separate process that is given nothing of this shell (no storage key, no token) and only
the few GDAL drivers the reader uses. Until the scheduled job exists, run them only on files
that were opened before.

`process` reads storage and writes no pipeline output; every other command touches no storage.
All of them write only the files and folders you name.

Run:
    uv run python pipelines/delivery.py read LINK --out reading.json
    uv run python pipelines/delivery.py specify --reading reading.json --answers answers.json

LINK is the address of one file's page on HDX:
https://data.humdata.org/dataset/<dataset>/resource/<file id>
"""

from __future__ import annotations

import argparse
import glob
import html
import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import geopandas as gpd
import pandas as pd

from gie.delivery import (
    facts,
    listing,
    normalise,
    place,
    preview,
    reading,
    reference,
    specification,
    units,
)
from gie.events import Event, get_event

CHILD_TIMEOUT_S = 600
STOPPED = 3  # the normalising process stopped for a reason written for the provider
STAGE = "dev"  # `process` reads the development storage, and writes nothing to any
CACHE = Path("/tmp/gie_local/generic")  # the local mirror of storage, as gie.localcache keeps it
NEAR_DEGREES = 0.0005  # about 50 m: the buildings around a delivery that it is placed against


# What `read` can be told the provider picked, and the flag for each (gie.delivery.job.picked_in).
PICKED = {
    "area": "--area",
    "layer": "--layer",
    "member": "--member",
    "area_layer": "--area-layer",
    "area_member": "--area-member",
}


def child_command(
    link: str,
    out: Path,
    command: str = "read",
    max_bytes: int | None = None,
    picked: dict[str, str] | None = None,
) -> list[str]:
    """This script again, isolated (-I: no environment variables, no user packages), told to do
    the reading (or, for "layers", the listing) itself and to write it to `out`."""
    script = str(Path(__file__).resolve())
    limit = [] if max_bytes is None else ["--max-bytes", str(max_bytes)]
    for name, value in (picked or {}).items():
        limit += [PICKED[name], value]
    return [
        sys.executable,
        "-I",
        script,
        command,
        link,
        "--in-this-process",
        "--out",
        str(out),
        *limit,
    ]


def child_environment() -> dict[str, str]:
    """All the reading process is started with. Nothing of this shell goes in. GDAL_SKIP takes
    away every driver the reader does not use, so that in that process a file's content cannot
    choose a driver that reads other files or other machines."""
    return {"GDAL_SKIP": ",".join(facts.drivers_to_skip())}


def _read(
    link: str,
    out: Path | None,
    in_this_process: bool,
    command: str = "read",
    max_bytes: int | None = None,
    picked: dict[str, str] | None = None,
) -> int:
    """`read` and `layers`: both go from a link to one result, in a process of its own.
    `max_bytes` is `layers`' size limit, for a machine with little memory. `picked` is `read`'s:
    what the provider picked of the file (PICKED)."""
    # looked up on each call, so that a test can put a stand-in for either in its place
    do, say, noun = {
        "read": (reading.read, reading.summary, "reading"),
        "layers": (listing.read, listing.summary, "listing"),
    }[command]
    if in_this_process:
        more = {} if max_bytes is None else {"max_bytes": max_bytes}
        more |= picked or {}
        result = do(link, **more)
        if out:
            out.write_text(json.dumps(result, indent=1))
        print(say(result))
        return 0
    with tempfile.TemporaryDirectory(prefix=f"delivery-{noun}-") as tmp:
        target = out or Path(tmp) / f"{noun}.json"
        child = subprocess.run(
            child_command(link, target, command, max_bytes, picked),
            env=child_environment(),
            capture_output=True,
            text=True,
            timeout=CHILD_TIMEOUT_S,
        )
        if child.returncode != 0:
            last = (child.stderr.strip().splitlines() or ["it wrote no error text"])[-1]
            print(f"The {noun} failed. This is an error, not a refusal: {last}", file=sys.stderr)
            return 1
        result = json.loads(target.read_text())
    print(say(result))
    return 0


def _read_stored(
    file: Path, name: str, areas: list[str], out: Path | None, in_this_process: bool
) -> int:
    """A reading of a copy kept in storage. Each of `areas` is LOCAL=STORED: the local copy of a
    possible area file and its path in storage."""
    if in_this_process:
        pairs = [(Path(a.split("=", 1)[0]), a.split("=", 1)[1]) for a in areas]
        result = reading.read_stored(file, name=name, area_files=pairs)
        if out:
            out.write_text(json.dumps(result, indent=1))
        print(reading.summary(result))
        return 0
    with tempfile.TemporaryDirectory(prefix="delivery-reading-") as tmp:
        target = out or Path(tmp) / "reading.json"
        script = str(Path(__file__).resolve())
        command = [sys.executable, "-I", script, "read-stored", "--file", str(file)]
        command += ["--name", name]
        for area in areas:
            command += ["--area", area]
        command += ["--out", str(target), "--in-this-process"]
        child = subprocess.run(
            command,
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


OUTPUTS = (  # every file normalise, process and preview write into the folder they are given
    "delivered.parquet",
    "area.parquet",
    "stopped.json",
    "buildings.parquet",
    "facts.parquet",
    "summary.json",
    "index.html",
    "preview.pmtiles",
    "buildings.geojson",
    "area.geojson",
)


def _normalise(spec: Path, file: Path, area: Path | None, out: Path, in_this_process: bool) -> int:
    """0: the marked rows are in `out`. 1: stopped, with the reason for the provider. 2: an error
    of ours, not a reason to give anyone. Every command that writes into `out` starts here, so the
    files of an earlier run are taken away first, by name: a run that stops leaves no numbers."""
    if not in_this_process:
        for name in OUTPUTS:
            (out / name).unlink(missing_ok=True)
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


def load_event(event_id: str) -> Event:
    return get_event(event_id)


def _country(event: Event) -> str:
    if len(event.countries) != 1:
        raise ValueError(
            f"event {event.event_id} spans {event.countries}: the generic step reads the "
            "reference buildings of one country"
        )
    return event.countries[0]


def load_reference(event: Event) -> tuple[gpd.GeoDataFrame, set[str]]:
    """The event's reference buildings, one row per id, in EPSG:4326, and the regions its set
    holds. Read only, through the local mirror that gie.localcache verifies against storage.
    Storage is imported here and in load_admin only, so the reading process never loads it."""
    from gie import localcache
    from gie.config import load_settings

    settings = load_settings(STAGE)
    prefix = settings.blob_path(
        "silver", "source=overture", f"adm0={_country(event)}", event=event.event_id
    )
    root = CACHE / event.event_id / "overture"
    files = sorted(glob.glob(localcache.local_base(settings, prefix, str(root), STAGE)))
    regions = {Path(f).parent.name.removeprefix("region=") for f in files}
    parts = [gpd.read_parquet(f, columns=["id", "geometry"]) for f in files]
    # regions are fetched by their bounding boxes, so they overlap: one row per building id
    buildings = pd.concat(parts, ignore_index=True).drop_duplicates("id").reset_index(drop=True)
    return gpd.GeoDataFrame(buildings, geometry="geometry", crs=parts[0].crs).to_crs(4326), regions


def load_admin(event: Event) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """The country's deepest admin layer and its first-level layer, in EPSG:4326. Read only."""
    from gie import codab, localcache
    from gie.config import load_settings

    settings = load_settings(STAGE)
    adm0 = _country(event)

    def layer(level: int) -> gpd.GeoDataFrame:
        path = localcache.local(
            settings,
            "bronze",
            "source=codab",
            f"adm0={adm0}",
            f"adm{level}.parquet",
            event=None,
            stage=STAGE,
            timeout_s=300,
        )
        return gpd.read_parquet(path).to_crs(4326)

    return layer(codab.deepest_level(settings, adm0, stage=STAGE)), layer(1)


def _near(buildings: gpd.GeoDataFrame, shapes: gpd.GeoSeries) -> gpd.GeoDataFrame:
    """The buildings around the delivered and area shapes: all of them when no row has a shape."""
    present = shapes[shapes.notna() & ~shapes.is_empty]
    if present.empty:
        return buildings
    west, south, east, north = present.total_bounds
    pad = NEAR_DEGREES
    return buildings.cx[west - pad : east + pad, south - pad : north + pad]


class LocatedMismatch(Exception):
    """A located-buildings file named with --located was made from another reference set."""


def _located(
    buildings: gpd.GeoDataFrame, admin: gpd.GeoDataFrame, cache: Path, *, named: bool
) -> pd.DataFrame:
    """Every building of the event with its H3 cell and admin units, kept in `cache` with the
    digest of the buildings and admin areas it was made from (units.reference_digest). A kept
    set whose digest differs is made again, unless the file was named with --located (`named`):
    a file somebody named is never overwritten, and that stops with LocatedMismatch instead."""
    digest = units.reference_digest(buildings, admin)
    if cache.exists():
        kept = pd.read_parquet(cache)
        if kept.attrs.get("reference") == digest:
            return kept
        if named:
            raise LocatedMismatch(
                f"the located buildings at {cache} were made from another reference set than "
                "the event's: name another file with --located, or leave the option out"
            )
        print(
            f"The located buildings at {cache} were made from another reference set: making "
            "them again",
            file=sys.stderr,
        )
    located = units.locate(buildings, admin)
    located.attrs["reference"] = digest
    cache.parent.mkdir(parents=True, exist_ok=True)
    located.to_parquet(cache)
    return located


def _process(
    spec_file: Path, file: Path, area: Path | None, source: str, out: Path, located: Path | None
) -> int:
    """0: the facts are in `out`. 1: stopped, with the reason. 2: an error of ours."""
    code = _normalise(spec_file, file, area, out, in_this_process=False)
    if code:
        return code
    spec = json.loads(spec_file.read_text())
    event = load_event(spec["event"])
    delivered = gpd.read_parquet(out / "delivered.parquet")  # what the separate process wrote
    shapes_area = gpd.read_parquet(out / "area.parquet") if area else None
    buildings, regions = load_reference(event)
    deepest, adm1 = load_admin(event)
    named = adm1.assign(
        region=adm1["adm1_name"].astype(str).str.strip().str.lower().str.replace(" ", "_")
    )  # as ingest_overture.py names its region folders
    shapes = [delivered.geometry] + ([shapes_area.geometry] if shapes_area is not None else [])
    shapes = gpd.GeoSeries(pd.concat(shapes, ignore_index=True), crs=4326)
    try:
        needed = reference.regions_needed(shapes, named, regions, id_column="region")
        if needed:
            raise reference.ReferenceMissing(
                f"the event's reference buildings lack the regions {', '.join(needed)}: "
                "fetching a region is added with build step 3"
            )
        placed = place.place(
            delivered,
            shapes_area,
            _near(buildings, shapes),
            analysed=spec["analysed"]["mode"],
            known_ids=set(buildings["id"]),  # ids are matched against the whole set
        )
    except (reference.ReferenceMissing, place.PlacementError) as e:
        print(f"Could not be placed: {e}", file=sys.stderr)
        return 1
    cache = located or out.parent / f"located-{event.event_id}.parquet"
    try:
        per_unit = units.facts(
            _located(buildings, deepest, cache, named=located is not None),
            placed,
            source=source,
            ingested_at=pd.Timestamp.now("UTC"),
        )
    except (LocatedMismatch, units.NotLocated) as e:
        print(f"Counting failed. This is an error, not a refusal: {e}", file=sys.stderr)
        return 2
    placed.buildings.to_parquet(out / "buildings.parquet")
    per_unit.to_parquet(out / "facts.parquet")
    summary = {
        "event": event.event_id,
        "source": source,
        "rows": len(delivered),
        "rows_matched": placed.rows_matched,
        "rows_unmatched": placed.rows_unmatched,
        "method": placed.method,
        "notes": list(placed.notes),
        "analysed": placed.analysed,
        "buildings_damaged": int(placed.buildings["damaged"].sum()),
        "buildings_analysed": None
        if placed.analysed == "not_stated"
        else int(placed.buildings["analysed"].sum()),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary))
    return 0


LABELS = {"damaged": "damaged", "not_damaged": "not damaged", "not_assessed": "not assessed"}
HOW = {"ids": "by their ids", "shapes": "by their shapes", "points": "by their points, within 20 m"}


def _rows_line(summary: dict) -> str:
    """How many of the delivery's rows found a building, how, and those that found none."""
    matched, unmatched = summary["rows_matched"], summary["rows_unmatched"]
    found = sum(matched.values())
    line = f"{found:,} of {found + sum(unmatched.values()):,} rows found a building, "
    line += f"{HOW[summary['method']]}."
    if unmatched:
        none = [f"{unmatched[mark]:,} {LABELS[mark]}" for mark in LABELS if mark in unmatched]
        line += f" Rows that found none: {', '.join(none)}."
    return line


def _preview(out: Path, located: Path | None) -> int:
    """0: the map and its page are in `out`. 2: something it needs is missing, said plainly."""
    tool = shutil.which("tippecanoe")
    if tool is None:
        print(
            "The preview needs tippecanoe, which is not installed here (brew install tippecanoe)",
            file=sys.stderr,
        )
        return 2
    summary = json.loads((out / "summary.json").read_text())
    cache = located or out.parent / f"located-{summary['event']}.parquet"
    if not cache.exists():
        print(
            f"The event's located buildings are not at {cache}: run `process` first, or name "
            "them with --located",
            file=sys.stderr,
        )
        return 2
    points = preview.preview_features(
        pd.read_parquet(out / "buildings.parquet"), pd.read_parquet(cache)
    )
    area = gpd.read_parquet(out / "area.parquet") if (out / "area.parquet").exists() else None
    summary["tippecanoe"] = preview.tile(points, area, out, tippecanoe=tool)
    west, south, east, north = (area if area is not None else points).total_bounds
    damaged, analysed = summary["buildings_damaged"], summary["buildings_analysed"]
    if analysed is None:
        counts = f"{damaged:,} damaged buildings; no analysed set was stated"
    else:
        counts = f"{damaged:,} damaged of {analysed:,} analysed buildings"
    page = (Path(__file__).resolve().parent / "preview_page.html").read_text()
    for key, value in (
        ("__TITLE__", html.escape(f"{summary['source']}, {summary['event']}")),
        ("__SUMMARY__", html.escape(counts)),
        ("__ROWS__", html.escape(_rows_line(summary))),
        ("__NOTES__", "".join(f"<li>{html.escape(note)}</li>" for note in summary["notes"])),
        ("__BOUNDS__", json.dumps([[west, south], [east, north]])),
    ):
        page = page.replace(key, value)
    (out / "index.html").write_text(page)
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    print(f"Preview: {out / 'index.html'} (serve the folder over HTTP: python -m http.server)")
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
        "--area",
        help="the id of the HDX file the provider named as the analysed area: a file of the "
        "same dataset (or this file itself), read as a possible area whatever it is called",
    )
    read.add_argument("--layer", help="the layer the provider picked as the damage, by its name")
    read.add_argument("--member", help="the zip member that layer is in, for a file in a zip")
    read.add_argument("--area-layer", help="the layer of the area file that is the area")
    read.add_argument("--area-member", help="the zip member that layer is in")
    read.add_argument(
        "--in-this-process",
        action="store_true",
        help="do the reading in this process (what the separate process is started with)",
    )
    layers = commands.add_parser("layers", help="list every layer of one HDX file")
    layers.add_argument("link", help="the link to one file on HDX")
    layers.add_argument("--out", type=Path, help="write the listing (JSON) here")
    layers.add_argument(
        "--max-bytes",
        type=int,
        help="refuse a file larger than this, as downloaded or as unpacked from a zip",
    )
    layers.add_argument(
        "--in-this-process",
        action="store_true",
        help="do the listing in this process (what the separate process is started with)",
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
    stored = commands.add_parser(
        "read-stored", help="read a copy kept in storage into a reading (in a separate process)"
    )
    stored.add_argument("--file", type=Path, required=True, help="the local copy of the file")
    stored.add_argument("--name", required=True, help="its path in storage")
    stored.add_argument(
        "--area",
        action="append",
        default=[],
        metavar="LOCAL=STORED",
        help="a possible area file: its local copy and its path in storage (repeatable)",
    )
    stored.add_argument("--out", type=Path, help="write the reading (JSON) here")
    stored.add_argument(
        "--in-this-process",
        action="store_true",
        help="do the reading in this process (what the separate process is started with)",
    )
    proc = commands.add_parser(
        "process", help="normalise, place and compute the facts of one delivery, by hand"
    )
    proc.add_argument("--spec", type=Path, required=True, help="a specification (JSON)")
    proc.add_argument("--file", type=Path, required=True, help="the local copy of its file")
    proc.add_argument("--area", type=Path, help="the local copy of its area file, if it has one")
    proc.add_argument("--source", required=True, help="the name its facts are written under")
    proc.add_argument("--out", type=Path, required=True, help="a folder for what it writes")
    proc.add_argument(
        "--located",
        type=Path,
        help="where the event's located buildings are kept (default: beside --out)",
    )
    show = commands.add_parser("preview", help="map one processed delivery and write a page")
    show.add_argument("--out", type=Path, required=True, help="the folder `process` wrote")
    show.add_argument(
        "--located",
        type=Path,
        help="the event's located buildings (default: beside --out, as `process` keeps them)",
    )
    args = ap.parse_args(argv)
    if args.command == "read":
        picked = {name: getattr(args, name) for name in PICKED if getattr(args, name)}
        return _read(args.link, args.out, args.in_this_process, picked=picked)
    if args.command == "layers":
        return _read(args.link, args.out, args.in_this_process, "layers", args.max_bytes)
    if args.command == "preview":
        return _preview(args.out, args.located)
    if args.command == "read-stored":
        return _read_stored(args.file, args.name, args.area, args.out, args.in_this_process)
    if args.command == "normalise":
        return _normalise(args.spec, args.file, args.area, args.out, args.in_this_process)
    if args.command == "process":
        return _process(args.spec, args.file, args.area, args.source, args.out, args.located)
    return _specify(args.reading, args.answers, args.out)


if __name__ == "__main__":
    raise SystemExit(main())
