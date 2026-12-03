---
status: "accepted"
date: 2026-12-03
deciders: Zack Arno
---

# Rehearsal events are a registry status and are never promoted

## Context and Problem Statement

The full rehearsal (issue 187) needs an event that starts empty and fills as providers submit:
the Venezuela earthquake again, under its own id. It must be visible on the development viewer,
which reads working data (ADR-0047), and it must never appear in published data. But the
publish gate, `promote.py`, copies the whole working tier, the event list included. Without a
rule, the first promote after a rehearsal would publish the rehearsal.

How is an event marked as a rehearsal, and what keeps it out of published data?

## Considered Options

1. A third registry status, `rehearsal`, and `promote.py` holds such events back.
2. A separate registry file for rehearsals, published to a separate place.
3. No marker: remember not to promote while a rehearsal exists, or delete it first.
4. A flag beside the status (`rehearsal: true`).

## Decision Outcome

Option 1.

* `events.yaml` accepts `status: rehearsal`. The viewer already prints the status on the event's
  card, so a rehearsal is labelled as one with no viewer logic.
* `promote.py` skips every file under a rehearsal event's `event=<id>/` partitions and writes
  the published `events.json` without those events. It asks both the registry in the checkout
  and the one on the working tier, so drift between the two cannot let a rehearsal through.
* Option 2 means two registries to load, validate and merge, in the viewer and in every
  pipeline step that takes `--event`.
* Option 3 is a rule nobody enforces. It also blocks unrelated promotes for as long as a
  rehearsal exists.
* Option 4 works, but `status` still has to be set to something, and the pair can disagree
  (`active` with `rehearsal: true`).

### Consequences

* Good, because the promise "a rehearsal never reaches published data" is kept by the publish
  gate itself, and the rule it applies is covered by tests (`tests/test_events.py`).
* Good, because other promotes are unaffected while a rehearsal exists.
* Bad, because `status` now answers two questions: where an event is in its life, and whether
  it is real. A rehearsal has no active or closed state of its own.
* Bad, because the hold-back keys on the status. Changing a rehearsal event's status to
  `active` or `closed` publishes it at the next promote. A test pins the checked-in rehearsal
  event to its status.
* Neutral: `promote.py --dry-run` now reports how many files it would copy and hold back.
