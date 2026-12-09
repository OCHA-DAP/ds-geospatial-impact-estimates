# Pipelines

ETL over the medallion layout in Azure Blob, run with DuckDB (`gie.db.connect`).

```
bronze/   raw, as-received per source (never mutated; audit trail)
silver/   normalized to a common schema, cleaned, partitioned source=…/adm0=…
gold/     aggregated damage-fact table, ready for the viewer
```

Each source gets a small **adapter** that turns its native format (building
footprints with damage attributes, Copernicus EMS polygons, damage rasters)
into the common silver schema, then into the gold damage-fact table at the H3
grid and admin levels. See `docs/decisions/0001` for the harmonization model
and `docs/decisions/0002` for the engine/storage rationale.

Adapters land here as they are built (`microsoft.py`, `copernicus_ems.py`, …).

## Deliveries from the provider site, with no adapter

`delivery.py` is the route that replaces an adapter per source for new events (design:
`docs/superpowers/specs/2026-12-08-automatic-processing-design.md`). It runs by hand:

```
uv run python pipelines/delivery.py read LINK --out reading.json
uv run python pipelines/delivery.py specify --reading reading.json --answers answers.json
uv run python pipelines/delivery.py read-stored --file FILE --name STORED_PATH \
    [--area LOCAL=STORED_PATH ...] --out reading.json
uv run python pipelines/delivery.py normalise --spec spec.json --file FILE [--area AREA] --out DIR
uv run --group etl python pipelines/delivery.py process --spec spec.json --file FILE [--area AREA] \
    --source NAME --out DIR [--located FILE]
uv run python pipelines/delivery.py preview --out DIR [--located FILE]
```

- `read` takes the link to one file on HDX and writes a **reading**: what the file holds, what
  the reader proposes (the event, the damage column, the analysed-area file), or why the file
  was refused. It opens the file in a separate process with an empty environment.
- `specify` takes a reading and a provider's answers and writes the **specification** that the
  processing step will use. An answer that does not fit the reading is refused with the reason.
- `read-stored` reads a copy kept in storage (such as a file an adapter reads) by the same rules
  as `read`, in the same separate process. `--name` is its path in storage; each `--area` pairs
  the local copy of a possible area file with its path in storage.
- `normalise` marks each row of the file damaged, not damaged or not assessed, by the
  specification, in the same separate process. It touches no storage.
- `process` is the whole **generic step**: it normalises, then places the rows on the event's
  reference buildings (read from development storage, never written) and writes the buildings
  it matched, the facts per H3 cell and admin unit in gold's shape, and a summary to `DIR`.
  Exit 0 with those files, 1 with the reason the delivery could not be used, 2 for an error.
  It keeps the event's located buildings (each one's H3 cell and admin units) beside `DIR` as
  `located-<event>.parquet`, with a digest of the buildings and admin areas they were made
  from; a kept set made from another set is made again. `--located` names that file instead:
  a named file is never overwritten, and a mismatch stops with 2. Every command that writes
  into `DIR` first removes the files an earlier run left there.
- `preview` maps what `process` wrote: `preview.pmtiles` and `index.html` in `DIR` (it needs
  tippecanoe). Serve `DIR` over HTTP (`python -m http.server`) and open the page.

`read`, `read-stored`, `specify`, `normalise` and `preview` touch no storage; `process` only reads
it. The code is
`src/gie/delivery/`; its tests are `uv run pytest tests/delivery -q`.
