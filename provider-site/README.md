# Provider site (CDA submission app)

The provider side deploys on its own Static Web App, `chd-ds-web-cda-submission-test`, at
https://cda-submission-test.unocha.org. This folder is that site: static pages under
`form-spike/` (the root serves the sign-in page, see `staticwebapp.config.json`), no build step,
no viewer. The API is the Functions in `api-spike/`. `cda-deploy.yml` deploys both.

## Review

A delivery is "awaiting review" until a reviewer accepts it, or returns it with a note saying
what to change. Reviewers work from `/form-spike/review.html`. Providers see the state, and the
note, on their organisation page.

- **Who may review** is the list in `_reviewers.json` at the top of the registry folder:
  `{ "reviewers": ["address", ...] }`. The team edits that file; no API route writes it. A
  reviewer signs in like anyone else, so the address must also belong to a registered
  organisation. No file means nobody may review. A malformed file is an error, not "nobody".
- **A decision** is appended to `_reviews/<delivery path>`, beside the delivery. The delivery
  record is never rewritten, and earlier decisions are kept.
- `scripts/reset_poc_registry.sh --delete` removes the reviewer list and the decisions along
  with everything else in the folder.

Tests: `node --test api-spike/test/*.test.js`. `cda-deploy.yml` runs them before every deploy.
