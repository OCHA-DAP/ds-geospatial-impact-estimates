---
status: "accepted"
date: 2026-12-03
deciders: Zack Arno
---

# The development viewer reads the staging data tier

Changes the tier statement in ADR-0023 (a push to the trunk deployed the Static Web App's
production environment on the prod token tier).

## Context and Problem Statement

The viewer has two hosts. Since 2026-12-02 the public pages link the App Service viewer and the
Static Web App is the development copy (PR 184). Its production environment still read the
published data tier (`platinum-prod`); only its pull request previews read the working tier
(`platinum`). So working data had no stable address: it could be looked at only while a pull
request was open. The full rehearsal (issue 187) needs exactly that: an event that exists on
working data only, and a viewer that stays up while it fills. The arrangement also left the
development copy showing stale facts. Both 2026 earthquakes were closed on the working tier on
2026-11-23, and the published event list, last written on 2026-08-17, still said active.

## Considered Options

1. The development viewer reads the working tier in every environment.
2. Keep its production environment on the published tier and add a long-lived named
   environment for the working tier.
3. Keep the tiers as they are and promote rehearsal data, with a flag that hides it.

## Decision Outcome

Option 1. `swa-deploy.yml` builds with `tier=staging` for pushes and pull requests alike.

* Option 2 keeps a current-code view of published data, but adds a second address to explain
  and a branch whose only job is to carry an environment. A Free-plan app has three preview
  environments and this would hold one for good.
* Option 3 sends rehearsal data through the publish gate, which is the one thing a rehearsal
  must not do.

### Consequences

* Good, because working data has a stable address: what the pipeline writes shows on the
  development viewer without a pull request, and never on the public viewer.
* Good, because a rehearsal event needs no special handling in the viewer.
* Bad, because no viewer with the current code shows the published tier any more. Checking a
  promote means reading the published files, or building one preview with `tier=prod`.
* Bad, because this has to be reversed before the Static Web App becomes the public viewer
  again. The workflow's header says so.
* Neutral: `promote.py` is unchanged and still copies the whole working tier. Anything on it,
  a rehearsal event included, is published by the next promote unless it is held back. That
  rule belongs to the rehearsal work (issue 187).
