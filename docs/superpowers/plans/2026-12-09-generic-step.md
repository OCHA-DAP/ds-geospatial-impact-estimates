# Generic step (slice 2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Process one delivery with no code per provider: normalise its file from the
specification, place it on the event's reference buildings, compute its facts per unit in gold's
shape, compare the result with today's adapters on the stored Venezuela files, and draw a preview
map of one placed delivery.

**Architecture:** Pure functions in `src/gie/delivery/` (`normalise`, `place`, `units`,
`reference`), tested offline on small made-up data. The provider's file is opened only by the
key-less child process that already reads files (`pipelines/delivery.py`). The parent reads the
child's output and the event's reference buildings, places, and writes local files. A comparison
script runs the same functions on the stored copies the adapters read, and checks the numbers
against today's gold unit by unit. Nothing is written to shared storage.

**Tech Stack:** Python 3.12 (uv), geopandas/shapely/pyproj, the `h3` package, pyarrow, DuckDB
(only in pipeline scripts, for reading storage), tippecanoe (preview only).

**Spec:** `docs/superpowers/specs/2026-12-08-automatic-processing-design.md` (approved
2026-12-08), sections "The specification", "The generic step", "How it is tested", "Build
order" item 2. Version rules: `docs/superpowers/specs/2026-12-08-delivery-versions-design.md`
(draft); step 2 needs only its analysed-set rule, which the approved design also states.

**Branch:** `feat/generic-step`, cut from `feat/reader-parquet` (583e022, pull request #211, on top
of #210), in a new worktree `.claude/worktrees/generic-step`. Task 1 changes how the reader opens
files, which #211 also changed; basing on it avoids a conflict.

## Global Constraints

- Run Python with `uv run`; storage access needs `uv run --group etl`. `src/gie/delivery/` imports
  no storage module (`gie.config`, `gie.db`, `ocha_stratus`), so its tests run offline in the
  default environment.
- A provider's file is opened only in the child process (`sys.executable -I`, empty environment,
  `GDAL_SKIP` from `facts.drivers_to_skip()`). Hand runs in step 2 open only the stored copies
  the adapters already read and the 28 inspected files.
- Step 2 writes nothing to shared storage. Every output goes to a local `--out` folder. So the
  design's "the file itself is kept" (beside the delivery, then in `bronze`) comes with step 3,
  where deliveries are first stored; step 2 works on copies that are already in `bronze`.
- Existing pipelines are not changed: `harmonize_*`, `ingest_*`, `build_*`, `stage_serving.py`,
  `promote.py`. Shared files changed: `src/gie/events.py` and `events.yaml` (one optional field),
  `pipelines/delivery.py`, `pipelines/README.md`.
- Rule values: ids join only when at least **95%** of the delivery's ids are in the event's
  buildings; points snap to the nearest building within **20 m**, measured in metres; a unit's
  damage is extrapolated only when analysed buildings are at least **25%** of exposed buildings;
  H3 resolution **8**; lon/lat rounded to **6** decimals.
- Damage is one of `damaged`, `not_damaged`, `not_assessed`. On one building, damaged wins over
  not damaged, and either wins over not assessed.
- Facts use gold's long format: `source, method, unit_type, unit_id, unit_name, metric, value,
  ingested_at`, with `method = "generic_overture_v1"` and the five metrics `exposed_buildings`,
  `analysed_buildings`, `coverage_fraction`, `damaged_detected`, `damaged_extrapolated`. The area
  metrics are not computed.
- The comparison's specifications and report stay outside the repository (they hold our reading
  of each provider's file, the call the versions design made). Public text names rules, not
  providers' quirks.
- No AI attribution in commits. New files formatted with `ruff format`; existing files keep their
  formatting.

## Review Focus

1. A delivery whose shapes land on no reference building (a wrong coordinate-system label, the
   wrong event): placement stops with a reason, never reports 0 damaged. Test in Task 5.
2. Ids from another Overture release, so fewer than 95% match: rows with shapes are placed by
   shape and the result says so; rows without shapes stop with the share. Tests in Task 5.
3. Several rows on one building with different marks, and overlapping delivered polygons: the
   precedence rule decides. Test in Task 5.
4. A point exactly at 20 m, and buildings sharing a wall: the boundaries are inclusive and
   containment counts no neighbour. Tests in Task 5.
5. An area file of several polygons with a hole, and a building whose centre is in no admin
   unit: the building counts in its H3 cell only. Tests in Tasks 5 and 6.

---

### Task 0: Workspace and three facts to check

- [ ] **Step 1:** create the worktree and branch:
  `git -C <repo> worktree add .claude/worktrees/generic-step -b feat/generic-step feat/reader-parquet`.
  Run `uv run pytest tests/delivery -q`. Expected: 182 passed.
- [ ] **Step 2:** check that Overture release `2026-06-17.0` can still be fetched (the design asks
  for this first): list `release/2026-06-17.0/theme=buildings/` in the public bucket
  `overturemaps-us-west-2` without credentials. Record the answer in the ledger. If it is gone,
  Task 4 says so in the event's record and nothing else changes in step 2, because Venezuela's
  set is already stored.
- [ ] **Step 3:** `tippecanoe --version` and `which tippecanoe`. Record the version (Task 10 pins
  it). If it is missing, Task 10 stops and says so.

### Task 1: Open a file once, for facts and for frames

**Files:** Modify `src/gie/delivery/facts.py`; Test `tests/delivery/test_facts.py`.

**Interfaces:**
- Produces: `Frame(name: str, driver: str, frame: pd.DataFrame)` (a frozen dataclass; a
  GeoDataFrame in EPSG:4326 for vector and point layers, a DataFrame for a table without
  coordinates) and `frames(path: Path, *, max_member_bytes=hdx.MAX_BYTES) -> tuple[Frame, ...]`.
  `read_file(path)` becomes `tuple(_describe(f) for f in frames(path))` and keeps its behaviour.

- [ ] **Step 1:** write the failing tests:
  `test_frames_returns_a_geopackage_in_degrees` (a GeoPackage in EPSG:32619: one `Frame`, its
  frame's CRS is EPSG:4326 and its row count is the file's);
  `test_frames_returns_csv_points_from_the_same_columns_the_facts_use` (the lon/lat CSV builder:
  point geometry, x equal to the longitude column);
  `test_frames_of_a_zip_member_equal_the_member_on_its_own`;
  `test_frames_refuses_what_read_file_refuses` (parametrised over the pointer, the decoy CSV and a
  cut-short Parquet file: the same `UnreadableFile` message from both functions).
- [ ] **Step 2:** run them; expected: fail on the missing name `frames`.
- [ ] **Step 3:** split each `_read_*` function at the point where it has a frame: it returns the
  frame, and `_describe(frame)` builds the `Layer` from it. No check moves or changes order.
- [ ] **Step 4:** run `uv run pytest tests/delivery -q`. Expected: all pass, the 182 old ones
  unchanged.
- [ ] **Step 5:** run the exit test with `--keep` and compare the 28 readings with the ones kept
  for #211. Expected: 28 of 28 identical.
- [ ] **Step 6:** commit: `Delivery reader: open a file once, for its facts and for its frames`.

### Task 2: Stored copies and ids in the specification

**Files:** Modify `src/gie/delivery/reading.py`, `src/gie/delivery/specification.py`; Test
`tests/delivery/test_reading.py`, `tests/delivery/test_specification.py`,
`tests/delivery/samples.py`.

**Interfaces:**
- Consumes: `facts.read_file`, `proposals.*`.
- Produces: `reading.read_stored(path: Path, *, name: str, events: dict, area_files: Sequence[tuple[Path, str]] = ()) -> dict`,
  a reading of a file kept in storage, whose `file` is `{"source": "stored", "path": name,
  "name", "bytes", "sha256"}`; `area_files` are tried as candidates by the same rules as HDX
  neighbours. The specification's `file` and `analysed` area file gain `"source": "hdx" |
  "stored"` (stored: `"path"` in place of the two HDX ids), and the specification gains
  `"ids": {"column": str} | None`: the reader's proposal unless the answers say `"ids": null` or
  name another column. `SPEC_VERSION` stays 1: no specification is stored anywhere yet.

- [ ] **Step 1:** write the failing tests:
  `test_a_stored_file_reads_like_the_same_file_from_hdx` (same layers and proposals as `read()`
  with `fake_hdx`);
  `test_a_stored_area_file_is_found_by_the_same_rules`;
  `test_the_specification_carries_where_the_file_is_kept` (`source`, `path`, no HDX ids);
  `test_ids_default_to_the_reader_proposal`;
  `test_the_answers_can_say_the_rows_carry_no_ids` (`"ids": None` gives `None`);
  `test_an_id_column_that_is_not_in_the_file_is_refused`;
  `test_check_refuses_a_stored_specification_for_a_different_file` (other sha256).
- [ ] **Step 2:** run; expected: fail on `read_stored` and the new keys.
- [ ] **Step 3:** implement. The HDX path keeps its keys and adds `"source": "hdx"`.
- [ ] **Step 4:** `uv run pytest tests/delivery -q`; expected: all pass.
- [ ] **Step 5:** commit: `Specification: files kept in storage, and the column of reference ids`.

### Task 3: Normalise, in the key-less process

**Files:** Create `src/gie/delivery/normalise.py`; Modify `pipelines/delivery.py`; Test
`tests/delivery/test_normalise.py`, `tests/delivery/test_cli.py`.

**Interfaces:**
- Consumes: `facts.frames`, `text.value_text`, the specification of Task 2.
- Produces: `class NormaliseError(ValueError)` (a reason for the provider);
  `normalise(spec: dict, path: Path) -> gpd.GeoDataFrame` with columns `row` (int), `damage` (one
  of the three marks), `ref_id` (str or None), `geometry` (EPSG:4326; None for a row with an id
  and no shape); `normalise_area(spec: dict, path: Path) -> gpd.GeoDataFrame` (the area file's
  polygons, EPSG:4326). Command `delivery.py normalise --spec S --file F [--area A] --out DIR`,
  run only as a child, writing `DIR/delivered.parquet` and `DIR/area.parquet`.

- [ ] **Step 1:** write the failing tests:
  `test_a_changed_file_stops_before_anything_is_read` (bytes or sha256 differ: `NormaliseError`
  saying the file changed);
  `test_values_are_marked_as_the_specification_says` (values matched through `value_text`, so a
  float column `1.0` matches the answer `"1"`);
  `test_a_missing_value_is_not_assessed`;
  `test_a_threshold_counts_its_boundary` (`at_least 0.5`: 0.5 is damaged; `at_most 0.5`: 0.5 is
  damaged, 0.51 is not);
  `test_every_row_is_damaged`;
  `test_a_value_the_specification_does_not_mark_stops` (a reason naming the value and column);
  `test_a_missing_damage_column_stops`;
  `test_reference_ids_are_text` (ids written through `value_text`);
  `test_the_area_file_becomes_its_polygons_in_degrees`;
  `test_normalise_runs_in_a_child_with_an_empty_environment` (the planted-key pattern of
  `test_cli.py`).
- [ ] **Step 2:** run; expected: fail on the missing module.
- [ ] **Step 3:** implement. Every answer is checked against the file again (the design: "the
  generic step trusts nothing in it"). The parent never opens the provider's file.
- [ ] **Step 4:** `uv run pytest tests/delivery -q`; expected: all pass.
- [ ] **Step 5:** commit: `Generic step: normalise a delivery from its specification`.

### Task 4: The event's reference buildings

**Files:** Create `src/gie/delivery/reference.py`; Modify `src/gie/events.py`, `events.yaml`;
Test `tests/delivery/test_reference.py`, `tests/test_events.py`.

**Interfaces:**
- Produces: `class ReferenceMissing(ValueError)`;
  `regions_needed(shapes: gpd.GeoSeries, adm1: gpd.GeoDataFrame, have: set[str]) -> list[str]`,
  the adm1 ids that the delivered shapes intersect and the event's set lacks, sorted.
  `Event.overture_release: str | None = None`, read by `load_events` and carried into
  `events.json` by `asdict`; `events.yaml` gets `overture_release: "2026-06-17.0"` on the
  Venezuela, Colombia and rehearsal events.

- [ ] **Step 1:** write the failing tests:
  `test_no_region_is_needed_when_the_set_has_them_all`;
  `test_the_regions_a_delivery_touches_and_the_set_lacks_are_named`;
  `test_an_event_records_its_overture_release` (and an event without the field loads with None).
- [ ] **Step 2:** run; expected: fail.
- [ ] **Step 3:** implement. In step 2 a missing region stops the delivery with
  `ReferenceMissing` naming the regions; fetching them comes with step 3, where the rehearsal
  event needs it. Venezuela's set is complete, so this path is covered by these tests only.
- [ ] **Step 4:** `uv run pytest tests/delivery tests/test_events.py -q`; expected: all pass.
- [ ] **Step 5:** commit: `Events record their Overture release; a delivery names the regions it lacks`.

### Task 5: Place a delivery on the reference buildings

**Files:** Create `src/gie/delivery/place.py`; Test `tests/delivery/test_place.py`.

**Interfaces:**
- Consumes: the frames of Task 3; a reference GeoDataFrame `[id, geometry]` (EPSG:4326, one row
  per id).
- Produces: `ID_MATCH_MIN = 0.95`, `SNAP_M = 20.0`, `class PlacementError(ValueError)`,
  `Placed` (frozen dataclass: `buildings: pd.DataFrame[id, damaged: bool, analysed: bool]` for
  every building matched or analysed; `rows_matched` and `rows_unmatched`, each a dict mark →
  count; `method`: `"ids" | "shapes" | "points"`; `notes: tuple[str, ...]`; `analysed`: the
  confirmed mode), and
  `place(delivered: gpd.GeoDataFrame, area: gpd.GeoDataFrame | None, buildings: gpd.GeoDataFrame, *, analysed: str) -> Placed`.

Rules, from the design: ids join when the share of the delivery's distinct ids found in
`buildings.id` is at least 95%; below that, rows with shapes are placed by shape with a note
giving the share, and rows without shapes stop. A polygon is placed on the building that
contains its representative point (`representative_point()`, the same as `ST_PointOnSurface`).
A point is placed on the nearest building within 20 m, measured in the delivery's UTM zone
(`estimate_utm_crs()`); ties go to the smaller id. Analysed: an area file gives the buildings
whose centroid lies in the area; the rows give the buildings matched by a damaged or not damaged
row; not stated gives none. A building whose rows are all not assessed is never analysed
(Ruling: when a building also has a damaged or not damaged row, the precedence rule decides and
it is analysed).

- [ ] **Step 1:** write the failing tests, each on a hand-made set of about ten buildings:
  `test_ids_join_when_enough_of_them_match`;
  `test_too_few_ids_fall_back_to_shapes_and_say_so` (the note gives the share);
  `test_too_few_ids_without_shapes_stop_with_the_share`;
  `test_a_polygon_lands_on_the_building_holding_its_inside_point`;
  `test_a_polygon_counts_no_neighbour_it_only_touches` (shared wall);
  `test_a_polygon_whose_inside_point_falls_between_buildings_is_unmatched`;
  `test_a_point_within_20_m_snaps_and_at_21_m_does_not` (20.0 m exactly snaps);
  `test_a_point_goes_to_the_nearest_of_two_buildings`;
  `test_damaged_wins_on_one_building` (damaged + not damaged; not damaged + not assessed);
  `test_the_area_file_gives_the_analysed_buildings_by_centroid` (an area of two polygons, one with
  a hole);
  `test_the_rows_give_the_analysed_buildings`;
  `test_not_stated_gives_no_analysed_buildings`;
  `test_a_building_with_only_not_assessed_rows_is_not_analysed`;
  `test_nothing_matched_stops_with_a_reason` (shapes in metres labelled degrees, so they land far
  away: `PlacementError` naming the row count, never 0 damaged);
  `test_matched_and_unmatched_rows_are_counted_by_mark`.
- [ ] **Step 2:** run; expected: fail on the missing module.
- [ ] **Step 3:** implement with geopandas joins (`sjoin`, `sjoin_nearest(max_distance=...)`).
- [ ] **Step 4:** `uv run pytest tests/delivery -q`; expected: all pass.
- [ ] **Step 5:** commit: `Generic step: place a delivery on the event's reference buildings`.

### Task 6: Units and facts in gold's shape

**Files:** Create `src/gie/delivery/units.py`; Test `tests/delivery/test_units.py`.

**Interfaces:**
- Produces: `METHOD = "generic_overture_v1"`, `H3_RES = 8`,
  `locate(buildings: gpd.GeoDataFrame, admin: gpd.GeoDataFrame) -> pd.DataFrame` with `id, lon,
  lat, h3, adm0_id, adm0_name, …` down to the deepest level in `admin`, and
  `facts(located: pd.DataFrame, placed: Placed, *, source: str) -> pd.DataFrame` in gold's long
  format, for `h3` and every admin level present.

Rules, as `pipelines/harmonize_common.py:420-480` computes them: the centroid of each building;
`lon, lat` rounded to 6 decimals; `h3` from the unrounded centroid at resolution 8; the admin
unit of the deepest layer that contains the centroid, higher levels from that unit's columns;
`exposed_buildings = count`; `analysed_buildings = sum(analysed)`, or null when the confirmed
analysed mode is not stated; `coverage_fraction = analysed / exposed`; `damaged_detected =
sum(damaged)`, analysed or not; `damaged_extrapolated = damaged / analysed × exposed` when
`analysed ≥ 0.25 × exposed`, else null. Admin grains leave out buildings with no admin unit; the
H3 grain keeps them.

- [ ] **Step 1:** write the failing tests, on five buildings in two units, with every expected
  value worked out by hand in the test:
  `test_each_building_gets_its_h3_cell_and_admin_unit_from_its_centroid`;
  `test_a_building_outside_every_admin_unit_counts_in_h3_only`;
  `test_the_five_metrics_per_unit`;
  `test_extrapolation_starts_at_exactly_25_percent` (25% gives a value, 24.9% gives null);
  `test_not_stated_gives_null_analysed_coverage_and_extrapolated_but_counts_damage`;
  `test_the_long_format_matches_gold` (the columns and their order, `method`, `unit_type`
  values).
- [ ] **Step 2:** run; expected: fail.
- [ ] **Step 3:** implement with the `h3` package (`h3.latlng_to_cell(lat, lng, 8)`), which gives
  the same cells as the DuckDB extension gold uses.
- [ ] **Step 4:** `uv run pytest tests/delivery -q`; expected: all pass.
- [ ] **Step 5:** commit: `Generic step: facts per unit in gold's shape`.

### Task 7: The `process` command

**Files:** Modify `pipelines/delivery.py`, `pipelines/README.md`; Test `tests/delivery/test_cli.py`.

**Interfaces:**
- Consumes: Tasks 3 to 6.
- Produces: `delivery.py process --spec S --file F [--area A] --event E --out DIR`. The child
  normalises; the parent loads the event's reference buildings within the delivery's extent plus
  a 50 m margin, checks `regions_needed`, places, locates every building of the event (cached in
  `DIR/../located-<event>.parquet`), and writes `DIR/buildings.parquet`, `DIR/facts.parquet` and
  `DIR/summary.json` (rows matched and unmatched by mark, buildings damaged and analysed, the
  method, the notes). Storage is read through two functions,
  `load_reference(event, bbox)` and `load_admin(event)`, the only code that imports `gie.db`; tests
  replace them.
  Exit 0 with outputs; 1 with the reason for `NormaliseError`, `PlacementError` and
  `ReferenceMissing`; a crash for anything else.

- [ ] **Step 1:** write the failing tests (storage functions replaced by fixtures):
  `test_process_writes_the_three_outputs`;
  `test_process_stops_with_the_reason_when_the_file_changed`;
  `test_process_names_the_missing_regions`;
  `test_the_parent_never_opens_the_provider_file` (the parent's file-open calls go only to the
  child's output).
- [ ] **Step 2:** run; expected: fail.
- [ ] **Step 3:** implement; add the command to `pipelines/README.md`.
- [ ] **Step 4:** `uv run pytest tests/delivery -q`; expected: all pass.
- [ ] **Step 5:** commit: `Generic step: one command to process a delivery by hand`.

### Task 8: The comparison with today's adapters

**Files:** Create `pipelines/compare_generic_with_adapters.py`; Test
`tests/delivery/test_compare.py`. Outside the repository: a folder of specifications
(`<source>.json`: the answers and the storage paths of the file and area file) and
`expected.md`, beside the 2026-12-07 inspection record.

**Interfaces:**
- Produces: `compare_units(ours: pd.DataFrame, gold: pd.DataFrame) -> pd.DataFrame` (one row per
  source, grain, unit and metric that differ, with both values) and the command
  `compare_generic_with_adapters.py --specs DIR --event 20260624-ve-earthquake --out DIR [--rule SOURCE:RULE ...]`.

Sources compared, from the survey of 2026-12-09: the five whose adapter fits one specification
(`impact_initiatives`, `hot_osm`, `osu`, `disha`, `uh`) and `microsoft`, which fits apart from its
placement. Left out, each with its reason in the report: `copernicus_ems` (several files, blocks,
an analysed area built from three layers), `list` (raster, two files), `unep_debris` (amounts,
build step 5).

Rules for the run:
- **Expected differences are written in `expected.md` before the first run:** Microsoft is placed
  by any overlap today and by the inside point here (ADR-0030 measured about 16% more buildings
  by overlap); today's id join never checks the match share, so a share under 95% changes the
  method; today's 20 m is computed in degrees; the shape fallback below 95% is new. Copernicus
  measures its analysed area by footprint overlap, but it is not compared here.
- **The gate first:** `exposed_buildings` depends on no source, so it must equal gold in every
  unit of every grain before any other number is compared. If it does not, the run stops and lists
  the units.
- **A difference is traced only by a toggle that reproduces gold** for that source, implemented
  in the comparison script alone: `microsoft:any_overlap`, `points:degrees`,
  `ids:unchecked`, `centroid:gold_lonlat`.
- **Microsoft's input is settled first:** silver can come from the merged file or from five HDX
  areas, and the ledger does not say which ran last. If silver's own metadata cannot settle it,
  Microsoft is reported as unsettled.

- [ ] **Step 1:** write the failing tests of the pure parts:
  `test_identical_facts_have_no_difference`;
  `test_a_difference_names_source_grain_unit_and_metric`;
  `test_the_gate_stops_on_any_exposed_difference`.
- [ ] **Step 2:** run; expected: fail.
- [ ] **Step 3:** implement; write the specifications and `expected.md` outside the repository.
- [ ] **Step 4:** `uv run pytest tests/delivery -q`; expected: all pass.
- [ ] **Step 5:** run by hand with `uv run --group etl`; read every difference; trace each with a
  toggle or record it as a bug. Expected: the gate passes; differences only where `expected.md`
  said.
- [ ] **Step 6:** commit (script and tests only): `Generic step: compare its facts with today's adapters`.

### Task 9: The decision record

**Files:** Create `docs/decisions/0050-specification-and-generic-step-replace-adapters.md`.

- [ ] **Step 1:** write it in the MADR form of `docs/decisions/`: the context (two hand-built
  pipelines, a new event needs code per provider); the options (an adapter per provider; asking
  providers to convert to a fixed schema; a specification read from the file and confirmed by the
  provider, with one generic step); the choice and why; what it costs (Microsoft's Venezuela
  numbers move to the inside-point rule; the two existing events keep their adapters); the
  comparison's result from Task 8, described by rule.
- [ ] **Step 2:** commit: `ADR-0050: a specification and one generic step replace per-provider adapters`.

### Task 10: The preview map (last, separable)

**Files:** Create `src/gie/delivery/preview.py`, `pipelines/preview_page.html`; Modify
`pipelines/delivery.py`; Test `tests/delivery/test_preview.py`.

**Interfaces:**
- Consumes: `DIR/buildings.parquet`, `DIR/located-<event>.parquet`, `DIR/area.parquet`.
- Produces: `preview_features(buildings: pd.DataFrame, located: pd.DataFrame) -> gpd.GeoDataFrame`
  (one point per building, at its centroid, with `damaged` and `analysed`) and the command
  `delivery.py preview --out DIR`, which writes `DIR/preview.pmtiles` with tippecanoe (two layers,
  `buildings` and `area`, zoom 10 to 15, no dropping) and `DIR/index.html`, a page that shows the
  tiles over a plain basemap. Its counts come from `summary.json`.

- [ ] **Step 1:** write the failing tests:
  `test_each_placed_building_becomes_one_point_with_its_marks`;
  `test_preview_stops_and_says_so_when_tippecanoe_is_missing`.
- [ ] **Step 2:** run; expected: fail.
- [ ] **Step 3:** implement. Record the tippecanoe version in `summary.json`.
- [ ] **Step 4:** `uv run pytest tests/delivery -q`; expected: all pass. Then by hand: process one
  compared source and open `DIR/index.html` through `python -m http.server`.
- [ ] **Step 5:** commit: `Generic step: a preview map of one placed delivery`.

### Finish

One fresh reviewer reads the whole branch (the `executing-plans` process). Then a pull request
stacked on #211, with the comparison's result by rule.
