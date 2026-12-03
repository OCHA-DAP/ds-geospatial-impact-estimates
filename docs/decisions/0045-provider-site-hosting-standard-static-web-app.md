---
status: "accepted"
date: 2026-12-02
deciders: Zack Arno
consulted: Tristan Downing (review on issue #183)
---

# Where the provider site is hosted: a Standard Static Web App

If the viewer's own app is upgraded (option 1 below), this supersedes the hosting-plan part
of ADR-0023, which chose Free. If the provider side gets its own app (option 2), ADR-0023
stands and the viewer stays on Free.

## Context and Problem Statement

ADR-0023 put the viewer on a Free Static Web App beside the App Service. The provider side
needs two things Free does not offer: a custom sign-in provider (the UN tenant or the UN B2C
tenant; Free allows only Microsoft's preconfigured providers, which the UN tenant refuses
consent to) and a linked backend so the API on the App Service is served same-origin under
`/api`. Standard also raises custom domains from two to six. The first draft of this record
assumed the viewer's app would be upgraded. The review on issue #183 pointed out that a
Standard Static Web App for the submission side already exists: created by OCHA's technical
support on 26 November as part of the team's site consolidation, with a hostname under
unocha.org attached, a placeholder deployed from another repository's `main`, and a test app
registration (with guests in the audience) requested on 25 November.

## Decision Drivers

* Both UN sign-in options require Standard (Microsoft: custom authentication is Standard only).
* The target API runs on the App Service and must be same-origin.
* The public viewer has no need of Standard; the provider side does.
* An existing hostname and registration avoid two requests.
* Cost: about USD 9 per month per Standard app.

## Considered Options

1. Upgrade the viewer's app to Standard and host the provider side on it, under one hostname.
2. Host the provider side on the existing Standard submission app, leaving the viewer on Free.
3. Stay on Free; serve the API cross-origin from the App Service with CORS and cross-site cookies.

## Decision Outcome

Option 2. The plan and the registration already exist for it, and the viewer keeps its Free
plan and its own deploy.

How it was taken. On 1 December, with the hostname still wrong (under unocha.org, not
datascience.unocha.org) and the policy on using the new site unclear, the decision was to stay
on the viewer's app and bundle secrets into the package for a while longer. On 2 December the
app's owner cleared deploying to it and said the subdomain change is trivial, so the proof of
concept moved the same day: deployment key reset into this repository, secrets as application
settings, `cda-deploy.yml` deploying `provider-site/` (the provider pages alone, the root is
the sign-in page; the viewer is not part of this app) plus the API. The app's deployment
authorization was changed from GitHub identity to deployment token so the workflow deploys
with the key alone, and the hostname cda-submission-test.unocha.org was attached. (The policy
switch was first refused for missing build properties; that was misread as needing a different
repository, and an empty throwaway repository `zackarno/swa-policy-scratch` was created and
passed as the app's repository for one call. The build properties were what the call needed;
the app was pointed back at this repository minutes later; the throwaway stayed empty and is
being deleted. The
team's recipe in the internal knowledge base uses the real repository.) The public
viewer pointer on the Pages hub went back to the App Service at the same time, so the viewer's
Static Web App is now the development copy only.

### Consequences

* Good, because UN sign-in and the linked backend become configuration, not architecture.
* Good, because the viewer and the provider site deploy and scale separately.
* Bad, because two apps mean two deploy workflows and two sets of settings to keep aligned.
* Bad, because links between the viewer and the provider site cross hostnames (no shared
  cookie, which the design does not need).

## Pros and Cons of the Options

### Upgrade the viewer's app
* Good, because one app, one hostname, one workflow.
* Bad, because it needs a second hostname request and a second registration for the same
  purpose as the ones that exist, and puts the public viewer on a paid plan for nothing it uses.

### Stay on Free with a cross-origin API
* Good, because no cost.
* Bad, because cross-site cookies (`SameSite=None`) weaken the session model, every
  endpoint needs CORS, and UN sign-in is still impossible.

## Moving the hostnames later

The provider site is at cda-submission-test.unocha.org for now and the public viewer has no
hostname yet (the plan is datascience.unocha.org, DNS to be delegated). Everything bound to a
hostname, so a move is a checklist and not a hunt:

* Provider site: `az staticwebapp hostname set -n chd-ds-web-cda-submission-test -g IMB-CHD-DataScience-EastUS2 --hostname <new>`
  after the DNS record exists; then `SITE_HOST` in `api-spike/shared/lib.js` (the allow-list
  of hosts an emailed link may point at; it already admits `cda-submission-test.datascience.unocha.org`);
  the card in `pages/damage-analysis-platform/index.html` (href and the footer text); the
  `VITE_PROVIDERS_URL` build variable of whichever viewer build shows the provider link.
* Public viewer: attach the hostname to the viewer's Static Web App (Free allows two custom
  domains); the viewer cards in `pages/venezuela-earthquake-2026/index.html` and
  `pages-src/venezuela-earthquake-2026/archive.html` and the link in
  `pages/venezuela-earthquake-2026/story/index.html` (today they point at the App Service);
  the storage account CORS rule and the token issuer allow-list if the origin is checked there
  (`token-issuer/README.md`).
* Back link from the provider site to the viewer: the "← Damage Exposure Viewer" link at the top
  of `provider-site/form-spike/providers.html` and `dashboard.html`. It is a literal address
  because the provider site has no build step. Today it points at the development viewer, the
  one that shows the "For data providers" link.
* Emailed sign-in links need nothing: they are built from the request's own host.

## More Information

sign-in research 2026-11-25; design `docs/superpowers/specs/2026-11-27-provider-registry-design.md`
(decision 4 and the IT dependencies table); review on issue #183.
