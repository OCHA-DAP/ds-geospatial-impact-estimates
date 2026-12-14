# Damage Analysis Platform: where it stands

A plain-language status page for the platform work in this repository. Each benchmark is a
tag on `main`, so `git log <tag>..main` lists everything done since. Newest first.
"Damage Analysis Platform" is a working name ([candidates](platform-naming.md)).

## Benchmark: submission rehearsal v1

Tag `submission-rehearsal-v1`, 2026-12-03.

Changed since the tag, same day: the provider pages link back to the viewer; the development
viewer reads working data instead of published data (ADR-0047); deliveries can be reviewed; an
empty rehearsal event exists (ADR-0048). The sections below are kept current.

**In short:** an organisation can register, sign in with an emailed link, and submit a damage
analysis as links to its files on HDX. A reviewer can accept it or return it. The pipeline can
see which deliveries were accepted. It cannot yet process one: no accepted delivery reaches
the viewer. That is the next piece of work, and it is larger than a script.

### What works

- **Provider site**, live at https://cda-submission-test.unocha.org. A provider can register
  an organisation, sign in with a link sent to their address (no password), ask to join an
  organisation that already exists and be let in by one of its members (ADR-0053), submit a
  delivery as a link to its file on HDX and four
  answers (the event, the damage column, what its values mean, which buildings were analysed:
  ADR-0051), see their organisation's deliveries, correct a returned one, and sign out.
- **Data contracts.** Optional. An organisation's members save its answers to three of the
  four questions on their organisation page, and a reviewer can save them for it. That
  organisation's form then arrives filled in (ADR-0052, ADR-0054).
- **Rehearsed.** On 2026-12-02 ten Venezuela providers were played through all of that on the
  live site. One bug was found and fixed ([#185](https://github.com/OCHA-DAP/ds-geospatial-impact-estimates/issues/185)).
- **Stored.** Organisations, members and deliveries are JSON records on the team's
  development storage (ADR-0044).
- **Reviewed.** A reviewer named by the team accepts a delivery, or returns it with a note.
  The provider sees the outcome on their organisation page. The decision is kept beside the
  delivery, which is never altered (`provider-site/README.md`).
- **Visible to the pipeline.** `pipelines/submission_queue.py --event <id>` lists an event's
  deliveries by review state and names the source each accepted one feeds.
- **A rehearsal event.** "Venezuela rehearsal" is on the development viewer, empty, labelled
  as a rehearsal, and selectable in the provider form. A promote never publishes it.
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
- [ADR-0048](decisions/0048-rehearsal-events-registry-status-never-promoted.md): a rehearsal
  is a registry status, and the publish gate holds such events back.
- Design: [provider registry](superpowers/specs/2026-11-27-provider-registry-design.md).

### What does not exist yet

- **Processing an accepted delivery.** There are two hand-built pipelines: Venezuela with nine
  fixed sources and Colombia with two. Only the Copernicus EMS chain accepts another event.
  The Venezuela common model stops unless all nine sources are present, so an event cannot
  fill source by source. Several sources are ingested from files on a laptop, not from the
  HDX link in the submission. The form records how to read a product (the damage column, what
  its values mean, which buildings were analysed), and the design intends that to replace the
  adapters. Nothing on the site reads a delivery's file or checks its answers against it yet. The findings and the options are on [#187](https://github.com/OCHA-DAP/ds-geospatial-impact-estimates/issues/187).
- **Telling the provider.** A decision shows on the organisation page. No mail is sent.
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
- **The provider API's event list is a copy** of the event registry
  (`api-spike/shared/events.json`). A new event has to be added in both places; a test fails
  the provider site's deploy while they differ.
- **Hostnames are temporary.** The provider site is on a test name and the viewer has none of
  its own. ADR-0045 lists what to change when they move.
- **Token issuer.** It returned 503 once on 2026-12-02 ([#189](https://github.com/OCHA-DAP/ds-geospatial-impact-estimates/issues/189)).

### Next: the full rehearsal ([#187](https://github.com/OCHA-DAP/ds-geospatial-impact-estimates/issues/187))

1. **A rehearsal event the viewer can show.** Done.
2. **Review gate.** Done.
3. **Processing link.** The reading half is done. The running half needs a decision, because
   the pipeline cannot process one source of a new event today. The options on the issue:
   replay the Venezuela results source by source, or make the common model and the adapters
   work for any event and any subset of sources, one slice at a time.
4. **The rehearsal itself.** One test provider has gone through the real path as far as it
   exists: submitted for the rehearsal event, accepted, listed for the pipeline. It is done
   when every rehearsal delivery shows in the rehearsal viewer and the event can be reset and
   run again.
