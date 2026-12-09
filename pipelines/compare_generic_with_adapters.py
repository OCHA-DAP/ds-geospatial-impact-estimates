r"""Compare the generic step with today's adapters, unit by unit, on the stored Venezuela files.

Build step 2's test (design: docs/superpowers/specs/2026-12-08-automatic-processing-design.md,
"How it is tested"): the generic step runs on the copies the adapters read, with a specification
that states what each adapter assumes, and its facts are compared with today's gold.

The specifications stay outside the repository, because they hold our reading of each provider's
file (`--specs DIR`): one `<source>.json` per source,

    {"file": "<the copy's path in storage>", "area": "<path>" or null, "answers": {...}}

beside `expected.md`, the differences expected before the first run, each with its cause.

Rules of the run:
- The gate first: `exposed_buildings` depends on no source, so it must equal gold in every unit
  before any other number is compared. If it does not, the run stops and lists the units.
- A difference is traced only when a switch back to today's rule, for that source alone,
  reproduces gold (`--rule SOURCE:RULE`): `any_overlap` places a polygon on every building it
  touches (Venezuela's Microsoft adapter), `degrees` snaps points within 20 / 111,320 degrees
  ranked by distance in degrees (today's snap), `ids_unchecked` joins ids whatever share matches
  (OSU and LIST today). The switches live in this script alone.
- Hand-run rule: only the copies the adapters already read are opened, each read and normalised
  in the separate process that holds no key. Storage is read, never written.

Run (`uv run --group etl`):
    python pipelines/compare_generic_with_adapters.py --specs DIR --out DIR [--sources S ...]
        [--rule SOURCE:RULE ...] [--readings-only]
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from pathlib import Path

import delivery  # pipelines/delivery.py, beside this script
import geopandas as gpd
import numpy as np
import pandas as pd

from gie.delivery import place, specification, units

EVENT = "20260624-ve-earthquake"
SOURCES = ("microsoft", "impact_initiatives", "hot_osm", "osu", "disha", "uh")
LEFT_OUT = {
    "copernicus_ems": "several product files, area blocks, and an analysed area built from three "
    "layers: no one specification describes it",
    "list": "a raster, made of two files: rasters come with build step 5",
    "unep_debris": "amounts (tonnes) per building: amounts come with build step 5",
}
RULES = ("any_overlap", "degrees", "ids_unchecked")
KEY = ["source", "unit_type", "unit_id", "metric"]
SNAP_DEGREES = place.SNAP_M / 111320.0  # today's snap buffer, in degrees


def compare_units(ours: pd.DataFrame, gold: pd.DataFrame) -> pd.DataFrame:
    """One row per source, grain, unit and metric whose value differs, with both values. A unit
    on one side only differs; a null on both sides is the same."""
    sources = set(ours["source"])
    theirs = gold[gold["source"].isin(sources) & gold["metric"].isin(units.METRICS)]
    both = ours[[*KEY, "value"]].merge(
        theirs[[*KEY, "value"]], on=KEY, how="outer", suffixes=("_ours", "_gold")
    )
    a, b = both["value_ours"].astype("float64"), both["value_gold"].astype("float64")
    same = (a.isna() & b.isna()) | np.isclose(a, b, rtol=1e-9, atol=1e-9, equal_nan=False)
    found = both[~same].rename(columns={"value_ours": "ours", "value_gold": "gold"})
    return found.sort_values(KEY).reset_index(drop=True)


def gate(differences: pd.DataFrame) -> pd.DataFrame:
    """The differences in exposed buildings, which no rule of a source can explain."""
    return differences[differences["metric"] == "exposed_buildings"]


def any_overlap(polygons: gpd.GeoDataFrame, buildings: gpd.GeoDataFrame) -> pd.DataFrame:
    """Today's Venezuela Microsoft rule: every building a delivered polygon intersects."""
    hit = gpd.sjoin(
        gpd.GeoDataFrame({"_row": polygons.index}, geometry=polygons.geometry),
        buildings[["id", "geometry"]],
        predicate="intersects",
        how="inner",
    )
    return pd.DataFrame({"row": hit["_row"].to_numpy(), "id": hit["id"].to_numpy()})


def degrees_nearest(points: gpd.GeoDataFrame, buildings: gpd.GeoDataFrame) -> pd.DataFrame:
    """Today's snap: the buildings within a buffer of 20 / 111,320 degrees, the nearest by
    distance in degrees."""
    zones = gpd.GeoDataFrame(
        {"_row": points.index, "_point": points.geometry.to_numpy()},
        geometry=points.geometry.buffer(SNAP_DEGREES),
        crs=points.crs,
    )
    hit = gpd.sjoin(zones, buildings[["id", "geometry"]], predicate="intersects", how="inner")
    shapes = buildings.set_index("id").geometry
    hit["_d"] = [shapes[i].distance(p) for i, p in zip(hit["id"], hit["_point"], strict=True)]
    hit = hit.sort_values(["_row", "_d", "id"]).drop_duplicates("_row")
    return pd.DataFrame({"row": hit["_row"].to_numpy(), "id": hit["id"].to_numpy()})


@contextlib.contextmanager
def todays(rules: set[str]):
    """Place with today's rules in place of the generic ones, for one source's run."""
    saved = (place._by_inside_point, place._by_nearest, place.ID_MATCH_MIN)
    try:
        if "any_overlap" in rules:
            place._by_inside_point = any_overlap
        if "degrees" in rules:
            place._by_nearest = degrees_nearest
        if "ids_unchecked" in rules:
            place.ID_MATCH_MIN = 0.0
        yield
    finally:
        place._by_inside_point, place._by_nearest, place.ID_MATCH_MIN = saved


def _fetch(settings, path: str, folder: Path) -> Path:
    """A local copy of one stored file, in a folder of its own."""
    from gie import localcache

    folder.mkdir(parents=True, exist_ok=True)
    target = folder / Path(path).name
    if not target.exists():
        localcache.fetch(path, str(target), settings, delivery.STAGE, timeout_s=600)
    return target


def _one(source: str, conf: dict, settings, work: Path, rules: set[str], readings_only: bool):
    """The facts of one source by the generic step, with its summary; None in readings-only."""
    folder = work / source
    file = _fetch(settings, conf["file"], folder / "file")
    area = _fetch(settings, conf["area"], folder / "area") if conf.get("area") else None
    reading_file = folder / "reading.json"
    areas = [f"{area}={conf['area']}"] if area else []
    if delivery._read_stored(file, conf["file"], areas, reading_file, False):
        raise RuntimeError(f"{source}: the reading failed")
    if readings_only:
        return None
    reading = json.loads(reading_file.read_text())
    spec = specification.build(reading, conf["answers"])
    spec_file = folder / "spec.json"
    spec_file.write_text(json.dumps(spec, indent=1))
    out = folder / "out"
    if delivery._normalise(spec_file, file, area, out, False):
        raise RuntimeError(f"{source}: normalising stopped; see above")
    delivered = gpd.read_parquet(out / "delivered.parquet")
    shapes_area = gpd.read_parquet(out / "area.parquet") if area else None
    event = delivery.load_event(EVENT)
    buildings, _ = delivery.load_reference(event)
    deepest, _ = delivery.load_admin(event)
    shapes = [delivered.geometry] + ([shapes_area.geometry] if shapes_area is not None else [])
    near = delivery._near(buildings, gpd.GeoSeries(pd.concat(shapes, ignore_index=True), crs=4326))
    with todays(rules):
        placed = place.place(
            delivered,
            shapes_area,
            near,
            analysed=spec["analysed"]["mode"],
            known_ids=set(buildings["id"]),  # as `process` matches them
        )
    located = delivery._located(buildings, deepest, work / f"located-{EVENT}.parquet", named=False)
    facts = units.facts(located, placed, source=source, ingested_at=pd.Timestamp.now("UTC"))
    summary = {
        "event": EVENT,
        "source": source,
        "rows_matched": placed.rows_matched,
        "rows_unmatched": placed.rows_unmatched,
        "method": placed.method,
        "notes": list(placed.notes),
        "rules": sorted(rules),
        "buildings_damaged": int(placed.buildings["damaged"].sum()),
        "buildings_analysed": None
        if placed.analysed == "not_stated"
        else int(placed.buildings["analysed"].sum()),
    }
    # kept as `process` keeps them, so that `delivery.py preview` can map a compared source
    placed.buildings.to_parquet(out / "buildings.parquet")
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    return facts, summary


def _gold(settings) -> pd.DataFrame:
    from gie import localcache

    path = localcache.local(
        settings,
        "gold",
        "model=common",
        "adm0=VE",
        "facts.parquet",
        event=EVENT,
        stage=delivery.STAGE,
        timeout_s=600,
    )
    return pd.read_parquet(path)


def _report(results: dict, differences: pd.DataFrame, out: Path) -> str:
    lines = ["# The generic step against today's adapters", "", f"Event: {EVENT}", ""]
    for source, reason in LEFT_OUT.items():
        lines.append(f"- {source}: not compared ({reason})")
    lines.append("")
    for source, summary in results.items():
        mine = differences[differences["source"] == source]
        lines.append(f"## {source}")
        lines.append(f"- rules switched to today's: {', '.join(summary['rules']) or 'none'}")
        lines.append(
            f"- method: {summary['method']}; notes: {'; '.join(summary['notes']) or 'none'}"
        )
        lines.append(
            f"- rows matched {summary['rows_matched']}, unmatched {summary['rows_unmatched']}"
        )
        if mine.empty:
            lines.append("- every unit equals gold")
        for (grain, metric), group in mine.groupby(["unit_type", "metric"]):
            ours, gold = group["ours"].sum(), group["gold"].sum()
            lines.append(
                f"- {grain} {metric}: {len(group)} units differ; ours {ours:,.0f}, gold {gold:,.0f}"
            )
        lines.append("")
    text = "\n".join(lines)
    (out / "report.md").write_text(text)
    differences.to_csv(out / "differences.csv", index=False)
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--specs", type=Path, required=True, help="the folder of specifications")
    ap.add_argument("--out", type=Path, required=True, help="a folder for copies and results")
    ap.add_argument("--sources", nargs="*", default=list(SOURCES), choices=SOURCES)
    ap.add_argument("--rule", action="append", default=[], metavar="SOURCE:RULE")
    ap.add_argument("--readings-only", action="store_true", help="read the files, compare nothing")
    args = ap.parse_args(argv)
    if not (args.specs / "expected.md").exists() and not args.readings_only:
        print(
            "Write expected.md in the specifications folder before the first run.", file=sys.stderr
        )
        return 2
    rules: dict[str, set[str]] = {}
    for item in args.rule:
        source, _, rule = item.partition(":")
        if source not in SOURCES or rule not in RULES:
            ap.error(f"--rule {item}: a source of {SOURCES} and a rule of {RULES}")
        rules.setdefault(source, set()).add(rule)
    from gie.config import load_settings

    settings = load_settings(delivery.STAGE)
    args.out.mkdir(parents=True, exist_ok=True)
    results, parts = {}, []
    for source in args.sources:
        conf = json.loads((args.specs / f"{source}.json").read_text())
        done = _one(source, conf, settings, args.out, rules.get(source, set()), args.readings_only)
        if done:
            parts.append(done[0])
            results[source] = done[1]
    if args.readings_only:
        return 0
    differences = compare_units(pd.concat(parts, ignore_index=True), _gold(settings))
    held = gate(differences)
    if not held.empty:
        held.to_csv(args.out / "gate.csv", index=False)
        print(
            f"The gate fails: exposed buildings differ in {len(held)} units (gate.csv).",
            file=sys.stderr,
        )
        return 1
    print(_report(results, differences, args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
