"""What the provider site has handed to the pipeline for an event.

Lists the event's deliveries by review state. Accepted deliveries are the pipeline's work;
each is shown with the source it feeds, or flagged when its organisation has no adapter. A
delivery an accepted correction replaced is counted apart: it is no longer the pipeline's work
(ADR-0055). A broken correction stops the listing instead of being counted as if it were fine.
Read-only: it runs nothing and writes nothing. Running accepted deliveries through the
adapters is not built yet (issue 187).

Run: uv run --group etl python pipelines/submission_queue.py --event 20260624-ve-earthquake-rehearsal
"""

from __future__ import annotations

import argparse

from gie import submissions
from gie.config import load_settings
from gie.events import require_event


def summary(every: list[submissions.Delivery], event: str) -> list[str]:
    """The lines to print for an event. Pass every delivery: a correction can move one to
    another event, and the rule for what counts reads them all."""
    replaced = submissions.corrected(every)
    rows = submissions.for_event(every, event)
    counting = [d for d in rows if d.path not in replaced]
    by_state = {s: [d for d in counting if d.state == s] for s in submissions.STATES}
    ready = [d for d in by_state["accepted"] if d.source]
    no_adapter = [d for d in by_state["accepted"] if not d.source]

    lines = [f"event {event}: {len(rows)} deliveries"]
    lines.append(f"  accepted, feeding a known source: {len(ready)}")
    for d in ready:
        when, who = d.received_at[:16], d.organisation_name
        lines.append(f"    {when}  {who}  ->  {d.source}  |  {d.product}")
    lines.append(f"  accepted, but the organisation has no adapter: {len(no_adapter)}")
    for d in no_adapter:
        when, who = d.received_at[:16], d.organisation_name
        lines.append(f"    {when}  {who} ({d.organisation})  |  {d.product}")
    lines.append(f"  awaiting review: {len(by_state['submitted'])}")
    lines.append(f"  returned to the provider: {len(by_state['returned'])}")
    lines.append(f"  replaced by an accepted correction: {len(rows) - len(counting)}")
    if ready or no_adapter:
        lines.append(
            "Nothing was run. Processing accepted deliveries is not built yet (issue 187)."
        )
    return lines


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--event", required=True, help="event id from events.yaml")
    event = require_event(ap.parse_args(argv).event)
    for line in summary(submissions.load(load_settings("dev")), event):
        print(line)


if __name__ == "__main__":
    main()
