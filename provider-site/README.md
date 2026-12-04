# Provider site (CDA submission app)

The provider side deploys on its own Static Web App, `chd-ds-web-cda-submission-test`, at
https://cda-submission-test.unocha.org. This folder is that site: static pages under
`form-spike/` (the root serves the sign-in page, see `staticwebapp.config.json`), no build step,
no viewer. The API is the Functions in `api-spike/`. `cda-deploy.yml` deploys both.

## Entra ID sign-in (test, December 2026)

The whole site sits behind Microsoft Entra ID sign-in, and only members of the admins group get
in. `auth` in `staticwebapp.config.json` uses the team's own app registration (client ID and
secret in the app settings `ENTRA_CLIENT_ID` and `ENTRA_CLIENT_SECRET`). After each sign-in
`api-spike/GetRoles` (the `rolesSource` function, a preview feature) reads the group claim and
gives `admin` or `member` (group IDs in `ENTRA_ADMIN_GROUP_ID` and `ENTRA_MEMBER_GROUP_ID`).
Every route needs `admin`.

While this is on, the emailed-link sign-in is only reachable by admins, the built-in GitHub and
Microsoft sign-in links are off, and invitation roles (`provider`) are ignored. If `/.auth/me`
shows a `diag_*` role, the group claim did not arrive as expected (see the comments in
`api-spike/GetRoles/index.js`). To turn it off, revert the pull request that added it.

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
