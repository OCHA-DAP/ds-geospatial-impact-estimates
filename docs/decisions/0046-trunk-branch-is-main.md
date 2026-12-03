---
status: "accepted"
date: 2026-12-02
deciders: Zack Arno
---

# The trunk branch is `main`; `v1` renamed

Supersedes the trunk statements in ADR-0023 and ADR-0026 ("`v1` because that is this repo's trunk").

## Context and Problem Statement

The repository was created with an empty `main` (one "Initial commit") and all work went to a
branch called `v1`, which became the de facto trunk: every pull request targeted it and every
deploy workflow fired off it. Nobody outside the project expects that. Each new collaborator,
tool and agent session had to be told "trunk is `v1`, not `main`", and the empty `main` was a
standing trap (a clone that checks out the default branch of a fork, a workflow template that
assumes `main`, a Static Web App link created by the portal on `main`).

## Considered Options

1. Rename `v1` to `main` on GitHub and rebind everything that names the branch.
2. Keep `v1` and delete the empty `main` so the trap at least disappears.
3. Keep both and merge `v1` into `main` on a cadence.

## Decision Outcome

Option 1, done on 2026-12-02. The empty `main` (an ancestor of `v1`, so nothing was lost) was
deleted and `v1` renamed through GitHub's branch rename, which retargets open pull requests and
redirects old links. In the same change the deploy workflows (`cda-deploy.yml`, `swa-deploy.yml`,
`deploy-pages.yml`, `update-vantor-tracker.yml`), the publish scripts and the READMEs name
`main`. The two Static Web Apps deploy by deployment token, so the branch the action calls
production is the one in the workflow (`production_branch`); the `branch` recorded on the Azure
resources was not touched, because changing it through the CLI is the operation that
regenerates the deployment key; the first deploy from `main` updated it to `main` by itself. The App Service workflow is manual and binds to
no branch. The `github-pages` environment's branch policy was moved to `main`.

Accepted ADRs and dated plans that say `v1` are history and were not edited.

### Consequences

* Good, because the default expectation holds: trunk is `main`.
* Bad, because every local clone and worktree created before the rename has to switch
  (`git branch -m v1 main && git fetch -p && git branch -u origin/main`).
* Bad, because old command lines and notes that say `v1` fail until updated; GitHub's redirect
  covers links, not local git.
