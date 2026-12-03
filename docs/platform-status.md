# Damage Analysis Platform: where it stands

A plain-language status page for the platform work in this repository. Each benchmark is a
tag on `main`, so `git log <tag>..main` lists everything done since. Newest first.
"Damage Analysis Platform" is a working name ([candidates](platform-naming.md)).

## Benchmark: submission rehearsal v1

Tag `submission-rehearsal-v1`, 2026-12-03.

Changed since the tag, same day: the provider pages link back to the viewer; the development
viewer reads working data instead of published data (ADR-0047). The sections below are kept
current.

**In short:** an organisation can register, sign in with an emailed link, and submit a damage
analysis as links to its files on HDX. The submission is stored. Nothing happens to it after
that: nobody reviews it, no pipeline reads it, and it never reaches the viewer. That second
half is the next piece of work.

### What works

- **Provider site**, live at https://cda-submission-test.unocha.org. A provider can register
  an organisation, sign in with a link sent to their address (no password), join an
  organisation that already exists, submit a delivery as two HDX links (the product and its
  analysed extent), see their organisation's deliveries, submit a newer version, and sign out.
- **Rehearsed.** On 2026-12-02 ten Venezuela providers were played through all of that on the
  live site. One bug was found and fixed ([#185](https://github.com/OCHA-DAP/ds-geospatial-impact-estimates/issues/185)).
- **Stored.** Organisations, members and deliveries are JSON records on the team's
  development storage (ADR-0044).
- **Reachable.** The hub page and the development viewer both link to the provider site, and
  the provider site links back to the viewer.

### What is where

| What | Address | Deploys | State |
|---|---|---|---|
| Provider site | https://cda-submission-test.unocha.org | `cda-deploy.yml`, on every push to `main` that touches `provider-site/` or `api-spike/` | Current |
| Viewer, development copy | https://ashy-sea-03134990f.7.azurestaticapps.net | `swa-deploy.yml`, on every push to `main` that touches `web/` | Current code, working data ([ADR-0047](decisions/0047-development-viewer-reads-staging-tier.md)). The only viewer that shows the "For data providers" link |
| Viewer, publicly linked | https://chd-ds-geospatial-impact-viewer.azurewebsites.net | `azure-deploy.yml`, by hand | The build of 2026-07-24, published data. Same Venezuela viewer, without the event list or Colombia. Its deploy fails ([#11](https://github.com/OCHA-DAP/ds-geospatial-impact-estimates/issues/11)) |
| Hub, story and briefing pages | https://ocha-dap.github.io/ds-geospatial-impact-estimates/ | `deploy-pages.yml`, on every push to `main` that touches `pages/` | Current |

### Decisions on record

- [ADR-0043](decisions/0043-identity-seam-email-proof-now-un-idp-later.md): sign-in sits
  behind one seam. Emailed proof now, the UN identity provider later.
- [ADR-0044](decisions/0044-registry-store-and-api-runtime.md): the registry is a set of blob
  records behind an interface now, Postgres later.
- [ADR-0045](decisions/0045-provider-site-hosting-standard-static-web-app.md): the provider
  site has its own Standard Static Web App. It holds the checklist for moving hostnames.
- [ADR-0046](decisions/0046-trunk-branch-is-main.md): the trunk branch is `main`.
- [ADR-0047](decisions/0047-development-viewer-reads-staging-tier.md): the development viewer
  reads the working data tier, so working data has a stable address.
- Design: [provider registry](superpowers/specs/2026-11-27-provider-registry-design.md).

### What does not exist yet

- **Review.** Nobody can mark a submission as reviewed, accepted or returned.
- **Processing.** Nothing reads a submission. The pipeline is one hand-written adapter per
  source, each with its own download addresses, so a new provider still means new code. The
  form already captures how to read a product (format, damage values, confidence), and the
  design intends that to replace the adapters. No code does that yet.
- **A rehearsal event.** The viewer lists the Venezuela and Colombia earthquakes. There is no
  empty event that fills up as submissions arrive.
- **UN sign-in.** Requested from IT, not available yet. The emailed link is the interim route.

### Known debt

- **The public viewer cannot be redeployed** ([#11](https://github.com/OCHA-DAP/ds-geospatial-impact-estimates/issues/11)). It serves its build of 24 July, which
  is fine for Venezuela: the same viewer, without the event list, Colombia and a few later
  touches. It matters the day the public viewer has to change.
- **The provider API is still the proof-of-concept code.** It is Node where the team writes
  Python, and its folders and page addresses still say "spike" (`api-spike/`, `/form-spike/`).
  The rewrite is [#188](https://github.com/OCHA-DAP/ds-geospatial-impact-estimates/issues/188), scoped as a like-for-like port.
- **Hardening before real use.** The proof of concept is for colleagues to try with test
  data. The items its November security review deferred to the real build are not scheduled.
- **Viewer dependencies are behind** ([#198](https://github.com/OCHA-DAP/ds-geospatial-impact-estimates/issues/198)). The map library and the build tool each
  need a major-version update. That needs a regression pass of the viewer.
- **Published data is behind working data.** The published event list, last written on
  2026-08-17, still calls both earthquakes active, and Colombia has unpublished changes.
  No viewer with event support reads published data now, so this waits for the next promote.
- **Hostnames are temporary.** The provider site is on a test name and the viewer has none of
  its own. ADR-0045 lists what to change when they move.
- **Token issuer.** It returned 503 once on 2026-12-02 ([#189](https://github.com/OCHA-DAP/ds-geospatial-impact-estimates/issues/189)).

### Next: the full rehearsal ([#187](https://github.com/OCHA-DAP/ds-geospatial-impact-estimates/issues/187))

Proposed, not yet agreed. Each step is its own branch and pull request.

1. **A rehearsal event the viewer can show.** An empty "Venezuela rehearsal" event that never
   reaches what the public sees. The development viewer now reads working data (ADR-0047), so
   it can show one. Still needed: a rule that holds a rehearsal event back from promotion,
   because a promote copies the whole working tier.
2. **Review gate.** A status on each submission and a way for named reviewers to accept or
   return it.
3. **Processing link.** A script that takes the accepted submissions of an event, picks the
   adapter for each provider, and runs the usual pipeline chain. Run by a person at first.
4. **The rehearsal itself.** One provider end to end, then all ten. Done when every rehearsal
   delivery shows in the rehearsal viewer and the event can be reset and run again.
