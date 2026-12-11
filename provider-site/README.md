# Provider site (CDA submission app)

The provider side deploys on its own Static Web App, `chd-ds-web-cda-submission-test`, at
https://cda-submission-test.unocha.org. This folder is that site: static pages under
`form-spike/` (the root serves the sign-in page, see `staticwebapp.config.json`), no build step,
no viewer. The API is the Functions in `api-spike/`. `cda-deploy.yml` deploys both.

## Submitting

A delivery is a link to one file on HDX and four answers: the event, the column that holds the
damage, what that column's values mean, and which buildings were analysed (ADR-0051).
`/form-spike/submit.html` sends what was typed. `api-spike/shared/answers.js` builds the answers
from it, and refuses anything missing or impossible with a sentence that names the question. The
record holds only checked fields: `form.version` (2), `form.event`, `form.url`,
`form.extent_url` (the area file, or empty), `form.answers` and `form.typed`.

- **Nothing checks the answers against the file yet.** That is the job in the automatic
  processing design. Until it runs, the organisation page says a delivery is "received" and a
  reviewer decides.
- **The events offered** are those whose status in `events.yaml` is `active` or `rehearsal`.
  The API cannot read that file once deployed, so it carries a copy,
  `api-spike/shared/events.json`. A test fails the deploy when the two differ.
- **A correction** is a new delivery that names the one it corrects (`form.corrects`). The
  earlier record is never rewritten. The organisation page links a returned delivery to the
  form, which opens with its answers.
- **Earlier records**, made with the long form this one replaced, have no `form.version`. The
  organisation page and the review queue still list them.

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
