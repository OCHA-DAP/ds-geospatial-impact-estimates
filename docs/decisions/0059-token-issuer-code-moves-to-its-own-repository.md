---
status: "accepted"
date: 2026-12-17
deciders: Zack Arno
consulted: Tristan Downing
---

# The token issuer's code moves to its own repository

Amends [ADR-0022](0022-keyless-sas-token-issuer.md), which named `token-issuer/` in this
repository as the home of the issuer's code and deploy script.

## Context and Problem Statement

The shared token issuer (`chd-ds-token-issuer`) started here because this viewer was its
first user. It now serves five apps from three repositories. People adding an app for
another project had to find a folder in the damage viewer's repository, and from
15 October to 17 December 2026 nobody on the team could deploy it; that went unnoticed
for two months in part because the service had no owner and no checks of its own.

Its allow-list is also a security control this repository was not set up for: an entry
makes a storage folder public, and nothing here required a second person to approve one.

## Considered Options

1. Keep `token-issuer/` here and require review on this repository's `main`.
2. Move it to its own repository with required code-owner review.

## Decision Outcome

Option 2. The code and its history moved to
[`OCHA-DAP/ds-token-issuer`](https://github.com/OCHA-DAP/ds-token-issuer) on
17 December 2026, and `token-issuer/` is removed here. The reasoning, the review rule and
the new deploy route are recorded there (its ADR-0002 and ADR-0003; ADR-0022 continues as
its ADR-0001).

Nothing this repository's apps depend on changed: the same Function App, the same
address (`https://chd-ds-token-issuer.azurewebsites.net/api/token`), the same response.
The viewer, its backend (`api/main.py`) and the two flood-label pages keep working
without a change.

Option 1 was rejected because required review on this `main` would slow all the viewer's
work to protect one folder, and the service would still look like part of one product.

### Consequences

* Good, because adding or removing an app (for example retiring `cems-flood-labels`) is
  a pull request in one known place, approved by a code owner.
* Good, because the issuer has its own tests, a check of the live service and a deploy
  that undoes itself on failure.
* Bad, because a change that needs both a new allow-list entry and a page here is now two
  pull requests in two repositories, and the entry must be deployed before the page works.
