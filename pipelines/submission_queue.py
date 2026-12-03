"""What the provider site has handed to the pipeline for an event.

Lists the event's deliveries by review state. Accepted deliveries are the pipeline's work;
each is shown with the source it feeds, or flagged when its organisation has no adapter.
Read-only: it runs nothing and writes nothing. Running accepted deliveries through the
adapters is not built yet (issue 187).

Run: uv run --group etl python pipelines/submission_queue.py --event 20260624-ve-earthquake-rehearsal
"""

from __future__ import annotations

import argparse

from gie import submissions
from gie.config import load_settings
from gie.events import require_event


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--event", required=True, help="event id from events.yaml")
    event = require_event(ap.parse_args(argv).event)

    rows = submissions.for_event(submissions.load(load_settings("dev")), event)
    by_state = {s: [d for d in rows if d.state == s] for s in submissions.STATES}
    ready = [d for d in by_state["accepted"] if d.source]
    no_adapter = [d for d in by_state["accepted"] if not d.source]

    print(f"event {event}: {len(rows)} deliveries")
    print(f"  accepted, feeding a known source: {len(ready)}")
    for d in ready:
        print(f"    {d.received_at[:16]}  {d.organisation_name}  ->  {d.source}  |  {d.product}")
    print(f"  accepted, but the organisation has no adapter: {len(no_adapter)}")
    for d in no_adapter:
        print(f"    {d.received_at[:16]}  {d.organisation_name} ({d.organisation})  |  {d.product}")
    print(f"  awaiting review: {len(by_state['submitted'])}")
    print(f"  returned to the provider: {len(by_state['returned'])}")
    if ready or no_adapter:
        print("Nothing was run. Processing accepted deliveries is not built yet (issue 187).")


if __name__ == "__main__":
    main()
