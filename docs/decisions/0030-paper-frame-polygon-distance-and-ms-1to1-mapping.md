---
status: "accepted"
date: 2026-09-10
deciders: zackarno
amends: 0029-frozen-v3-and-technical-brief
---
# Paper scoring frame: polygon-distance matching on the shared base, Microsoft mapped 1:1

## Context and Problem Statement

The paper scores every product against Copernicus EMS damage points on one shared Overture
building base, so that products can be compared with each other and combined by voting
(ADR-0001). Two implementation choices were never recorded as decisions and were found, during
the 2026-09 internal review of the technical brief, to move the numbers materially:

1. **Where distance is measured from.** Gold `building_flags` stores each Overture building as a
   lon/lat point, so every paper script matched a flagged building to a CEMS point by
   *centroid* distance within the 10 m radius. The brief's appendix table `tbl-frames` asserted
   that centroid and delivered-geometry matching "agree to within 0.005"; the table turned out
   to be the centroid values rounded to two decimals, not a second measurement. A six-product
   run (`artefacts/RQ0-matching-basis/native_rerun/`) shows delivered-geometry scoring runs
   +0.02 to +0.04 precision and +0.11 to +0.19 recall above centroid scoring for every product,
   because a 10 m disc around a centroid is a smaller catch zone than the footprint plus 10 m,
   and CEMS points are digitized onto buildings, not their centres.
2. **How Microsoft's own footprints were mapped onto Overture ids.** Venezuela gold uses
   `ST_Intersects` (`pipelines/harmonize_common.py`): any Overture footprint touching a damaged
   Microsoft polygon is flagged. Because the two footprint sets were drawn independently, this
   bleeds flags onto neighbours: 7,949 delivered polygons in the core become 9,139 flagged base
   buildings (+16%, 1,309 buildings Microsoft never flagged). The Colombia pipeline
   (`harmonize_common_co.py`) already maps 1:1 by point-on-surface containment; the divergence
   was never recorded or back-ported. Measured effect in the core: Microsoft precision
   0.113 -> 0.122, F1 0.191 -> 0.204 (polygon frame); voting rules move <= 0.01 F1.

The paper is unpublished; the brief and the scroll story are in internal review. Fix the frame
now, or document it as a caveat?

## Decision Drivers

* Correctness of the matching rule: a CEMS point on a building should match that building
  regardless of its size.
* Fairness across products: one shared base (so combination rules are defined and finer
  footprint bases are not rewarded) without a rule that penalises one provider's geometry.
* Reproducibility: every number in the paper must come from a frozen artefact under one stated
  frame, and the previous frame must remain reproducible.
* The dashboard/gold must not change (served basis; ADR-0029's OSU v0 pin sets the precedent for
  paper-side overrides).

## Considered Options

1. Keep the centroid frame and the gold Microsoft mapping; delete the false table; add a
   quantified caveat citing the native_rerun folder.
2. Switch the paper to polygon-distance matching on the shared base and map Microsoft 1:1 by
   max-overlap, both as paper-side switches in `lib/gie_paper.py`; refreeze the paper artefacts.
3. Score every product on its delivered geometry (fully native). Rejected: no shared building
   list, so k-of-6 voting and the fusion/null models are undefined, and finer footprint bases
   (UNEP/GBA) would be penalised relative to coarser ones.
4. Change gold itself to the 1:1 rule. Deferred: changes the dashboard basis mid-event; belongs
   with a pipeline release, not a paper revision.

## Decision Outcome

Option 2. Two module constants in `exploratory/paper/artefacts/lib/gie_paper.py` define the
frame — `PAPER_FRAME = "polygon"` and `MS_MAP_RULE = "max_overlap"` — and are deliberately not
environment-driven, so a script cannot run in a mixed frame. `gp.buildings()` replaces the
per-script `points_from_xy(lon, lat)` idiom and returns Overture polygons (from the local base
cache) under the polygon frame; `gp.building_flags()` overrides `ms_dmg` with the frozen id set
`lib/ms_1to1_ids.csv` (built by `lib/build_ms_1to1_ids.py`: largest-overlap building per
Microsoft footprint; ties broken by centroid distance then id; orphans listed in
`ms_1to1_orphans.csv`). A building's *location* for cell assignment (H3) and region
membership is the representative point of its frame geometry — identical to the gold lon/lat
under the centroid frame, an interior point of the footprint under the polygon frame — so every
script uses one convention (`gp.buildings(...).geometry.representative_point()`).

Path back: the frozen-v3 state is tagged `paper-frozen-v3-centroid`; setting the two constants
to `"centroid"` / `"intersects"` reproduces it from the same code. The refreeze runs on branch
`paper-polygon-frame`, one script per commit, so every artefact's change is diffable
(`exploratory/paper/artefacts/run_refreeze.sh` and `run_refreeze_figs.sh` are the chain;
`number_ledger.py` lists, per changed CSV cell, the brief lines that quoted the old value).

### Consequences

* Good: the matching rule matches how the reference was made; single-product scores agree with
  delivered-geometry scores to within ~0.01 F1; the "combining roughly doubles F1" result holds
  inside one fair frame (5-of-6 F1 0.38 vs best single 0.20 at r = 10 m).
* Good: no provider is penalised by our mapping; Venezuela and Colombia use the same 1:1 logic.
* Bad: every level in both documents changes (single-product precision 0.07–0.13 instead of
  0.045–0.093 at 10 m; the dial reads 5% -> 79% instead of 3% -> 64%); all tables, figures and
  prose must be re-pointed, and the Hypothesis review threads on the brief reference the old
  numbers.
* Bad: the polygon frame needs the ~640 MB Overture base cache locally; scripts fail loudly
  without it rather than falling back to centroids.
* Neutral: in the building-label lens used by the fusion and null models (a building is
  positive if a CEMS point lies within r of it), the positive set grows by about half
  (2,064 core buildings at 10 m against 1,350), because one point within 10 m of several
  footprints now labels all of them; recall in that lens falls slightly while precision rises.
* Neutral: the rq8 out-of-fold parquet and every figure are gitignored, so the centroid
  frame's copies of those come back only by re-running the tagged scripts. The scene
  head-to-head experiment (`rq2g`) reads per-scene layers from a session scratchpad that no
  longer exists; its frozen CSV is kept and the brief says so.
* Good: the brief now reads every number from the artefact CSVs through
  `exploratory/paper/brief_numbers.py` (inline `{python}` expressions), so the next refreeze
  re-points the prose on render instead of by hand.
* Neutral: the two ADRs numbered 0029 (this repo has a numbering collision) are both left as
  is; this ADR amends the frozen-v3 one. (On 2026-12-14 the CEMS one was renumbered 0057; 0029 is
  now the frozen-v3 one alone.)

## Amendment 2026-09-14: one footprint-mapping rule for every own-footprint product

Checking gold's rules for the other products that delivered their own footprints showed three
rules for three products: Microsoft by `ST_Intersects` (one-to-many), UNEP by centroid nearest
within 20 m, UH by point-on-surface containment. Re-assigning UNEP's and UH's damaged footprints
by largest overlap or IoU changes 3.2% and 0.6% of their assignments respectively (about 1,800
and 180 base buildings). Decision: one rule set, applied identically (`lib/build_footprint_maps.py`,
`FOOTPRINT_MAP_RULE = "iou_1to1"` in `lib/gie_paper.py`):

1. id-keyed deliveries (IMPACT v2, OSU, LIST): join on id;
2. own footprints (Microsoft, UNEP, UH): the overlapping base building with the highest IoU
   (IoU rather than largest area: where the two disagree, area picks a neighbour ~5x the
   footprint's size; they differ for 15 of 8,410 Microsoft footprints);
3. no overlap: the nearest base building within 20 m (gold's tolerance for point deliveries);
4. beyond that, an orphan: counted and listed, mapped to nothing;
5. one assignment per delivered item; several may share a base building (the collapse is counted).

`lib/footprint_map_manifest.csv` records delivered / mapped-by-IoU / snapped / orphans / base ids /
collapsed per product; the brief's Table 1 shows flags as delivered beside flags on the shared
base, so a provider's own count is never silently replaced. Numbers: Microsoft 8,410 -> 8,339
(71 collapsed), UH 76,378 -> 75,294 (1,066 collapsed, 1,031 snapped, 18 orphans), UNEP 96,046 ->
75,814 (20,073 collapsed, 3,067 snapped, 159 orphans; median IoU 0.41, GBA footprints being a
finer building model than Overture's).

## More Information

Evidence: `exploratory/paper/artefacts/RQ0-matching-basis/native_rerun/` (native vs centroid,
shared-base polygon, Microsoft mapping rule, max-overlap diagnostics). Review that surfaced it:
Hypothesis group `ppY7JE2k`, 2026-09-09. Colombia's 1:1 rule: `pipelines/harmonize_common_co.py`
(cites ADR-0015, which concerns IMPACT v2's Overture-twin footprints, not Microsoft).
