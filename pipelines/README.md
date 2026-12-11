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

`delivery.py` is the start of the route that replaces an adapter per source for new events
(design: `docs/superpowers/specs/2026-12-08-automatic-processing-design.md`). It runs by hand
and touches no storage:

```
uv run python pipelines/delivery.py read LINK --out reading.json
uv run python pipelines/delivery.py specify --reading reading.json --answers answers.json
```

- `read` takes the link to one file on HDX and writes a **reading**: what the file holds, what
  the reader proposes (the event, the damage column, the analysed-area file), or why the file
  was refused. It opens the file in a separate process with an empty environment.
- `specify` takes a reading and a provider's answers and writes the **specification** that the
  processing step will use. An answer that does not fit the reading is refused with the reason.

The code is `src/gie/delivery/`; its tests are `uv run pytest tests/delivery -q`.
