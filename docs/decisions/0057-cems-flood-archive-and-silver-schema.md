---
status: "proposed"
date: 2026-09-01
deciders: Zack Arno
---

# CEMS flood archive: corpus-level bronze plus era-normalized silver with per-polygon acquisition metadata

> **Superseded in part by [ADR-0036](0036-flood-label-gold-v2-water-and-flood-geometries.md):**
> the gold label schema described here is replaced by gold v2 (per-kind
> geometries, `label_source`, `sensor_class`). The silver decisions below
> stand.
>
> **Numbered 0029 until 2026-12-14.** 0029 was used twice. The other one, on manuscript v3,
> kept the number, because frozen documents cite it as ADR-0029.

## Context and Problem Statement

We archived every CEMS Rapid Mapping flood vector package (2012 to present,
~2,900 zips) to build flood-extent training labels for ML. CEMS history spans
two portals and five naming/schema eras, and the imagery acquisition
datetime, which the labels cannot exist without, lives in a different place
per era (per-feature attributes, the portal API, or nowhere in the package).
How do we store and harmonize this so labels are usable and provenance
survives? Evidence: `exploratory/0005-cems-flood-feasibility/`.

## Decision Drivers

* Labels need per-polygon acquisition date/time; multiple images and
  digitizations exist per activation, product, and even polygon.
* Upstream demonstrably loses history (7 legacy activations already
  unavailable, 2 corrupted objects, 2 dead links).
* Five schema eras; any attribute mapping we write will contain mistakes.
* This is a general historical corpus, not event-scoped project data.

## Considered Options

* **Bronze**: (a) full original zips; (b) selective range-download of needed
  layers only (~10% of bytes); (c) extracted layers only, re-fetch on demand.
* **Keying**: (a) corpus layout in the `global` container keyed by
  activation code; (b) the repo's event-keyed `projects` layout.
* **Silver acquisition datetime**: (a) only exact values, drop the rest
  (rejected); (b) **keep every row**, best available value per era with
  explicit precision/method columns (CHOSEN); (c) delivery time as a proxy
  everywhere (rejected).
* **Era mapping**: (a) full canonical schema only; (b) thin canonical columns
  plus raw attributes preserved verbatim.

## Decision Outcome

Bronze = **full original zips** in `global/copernicus_ems/flood/bronze/`,
flat `code=EMSRnnn/` partitioning, with a transparency ledger (`_meta/`)
holding one row per target including explicitly-unavailable ones, per-zip
sha256 + member inventory, and an append-only transfer journal. Storage is
cheap (~31 GB); the zips are the insurance against upstream loss; flat
partitioning because legacy filenames resist reliable parsing, so parsed
metadata lives in the ledger where mistakes are one-line fixes.

Silver = three GeoParquet tables partitioned by code (`observed_event`,
`coverage`, `sources`), built only from bronze. Acquisition metadata is
**best-available-with-honesty**: `acq_datetime`/`acq_window_*` plus
`acq_precision` (minute | date | window) and `acq_method` (attribute |
source_table | api | api_window | window), so consumers filter to the
precision they can tolerate instead of receiving silently degraded dates.
The primary mechanism for 2017+ is the package's own `source` DBF
(`dmg_src_id` -> `src_id` join; per-image sensor + minute timestamp), which
makes era C/D minute-precise in-package. External catalog matching was
considered and retracted as a primary mechanism: it proposed a Sentinel-1
pass for a product actually derived from RADARSAT-2 (absent from public
catalogs) — it survives only as an optional cross-check. Canonical columns are thin;
every source attribute is preserved verbatim in `attrs_json`, so no era
mapping error is destructive. All monitorings/versions are kept (flood
evolution is signal), and `coverage` ships from day one because "no flood
polygon" is only interpretable next to "what was observed".

### Consequences

* Good: labels carry defensible provenance; re-harmonization never requires
  re-scraping CEMS; interrupted or wrong runs are recoverable from bronze.
* Bad: consumers must respect `acq_precision` (a naive reader could treat
  window mid-points as exact); two copies of the geometry exist (zip +
  parquet); the `products.parquet` ledger becomes a load-bearing interface.
* Rejected options, in short: selective download saved bandwidth we did not
  need and forfeited the archive insurance; event-keying does not fit 302
  activations with no `events.yaml` entries; exact-only acquisition dates
  would discard the 2017-23 era entirely; delivery-as-proxy would fabricate
  precision we do not have.
