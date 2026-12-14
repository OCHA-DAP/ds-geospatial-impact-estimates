# Provider site (CDA submission app)

The provider side deploys on its own Static Web App, `chd-ds-web-cda-submission-test`, at
https://cda-submission-test.unocha.org. This folder is that site: static pages under
`form-spike/` (the root serves the sign-in page, see `staticwebapp.config.json`), no build step,
no viewer. The API is the Functions in `api-spike/`. `cda-deploy.yml` deploys both.

## Joining an organisation

A colleague picks their organisation on `/form-spike/signup.html` and asks to join it. One of
its members lets them in, or declines, on the organisation page (ADR-0053).

- **Asking grants nothing.** `api-spike/join` is open to anyone. It writes the request to
  `_joins/<organisation>.json`: `{ organisation, waiting: [{ email, name, asked_at }] }`, at most
  20 per organisation. It never writes the organisation's record or the per-address index,
  which decide who signs in, and it sends no mail.
- **An address is plain ASCII here,** with at most 64 characters before the @, and a name has
  no control characters or marks that reorder text. A member decides on what the page shows
  them, so it must not be able to look like something else.
- **Letting in** is `POST /api/members`, by a signed-in member and for their own organisation
  only. It adds the address to `_organisations/<organisation>.json` with who let them in and
  when, writes the index entry, and emails the sign-in link to that one address.
- **Removing a member** (ADR-0056) is `POST /api/members` with `decision: "remove"`. Any member
  removes any member of their own organisation, themselves included (that is how someone
  leaves), but not the last one; a reviewer removes anyone, the last member too, by naming the
  organisation, from the review page's Members table (`GET /api/members?all=1`). The entry
  moves from `members` to `removed` with who removed them and when; editing the organisation
  keeps that list. Access ends at once and nobody is emailed. The per-address index entry is
  left as it is: it grants nothing once the address is off the member list, so the address can
  join or register elsewhere. A removed person can ask to join again; a request they made
  before the removal no longer counts.
- **Nothing tells the members that someone asked.** They see the request when they open their
  organisation page, which says at its top how many are waiting.
- A list of requests that is not shaped like one is an error on the page, never "nobody is
  waiting".
- **Previews share the registry.** A preview of a pull request runs that pull request's code
  against the same folder. One built before this change still offers the open join: delete a
  preview when its pull request is merged or closed
  (`az staticwebapp environment delete -n chd-ds-web-cda-submission-test --environment-name <number>`).
- **Editing an organisation** (`api-spike/signup`, which also registers a new one) needs a
  signed-in member, under the address they signed in with. A typed address proves nothing:
  it cannot edit an organisation, add a member, or move a member of one organisation into
  another.

## Submitting

A delivery is a link to one file on HDX and four answers: the event, the column that holds the
damage, what that column's values mean, and which buildings were analysed (ADR-0051).
`/form-spike/submit.html` sends what was typed. `api-spike/shared/answers.js` builds the answers
from it, and refuses anything missing or impossible with a sentence that names the question. The
record holds only checked fields: `form.version` (2), `form.event`, `form.url`,
`form.extent_url` (the area file, or empty), `form.answers` and `form.typed`.

- **This API does not check the answers against the file.** The delivery job does (below).
  Until it has run, the organisation page says a delivery is "received".
- **Keeping the answers.** A box at the end of the form, unticked, sends
  `keep_as_contract: true`: the same answers are then also saved as the organisation's data
  contract. The form shows the box when the organisation has no contract, or when the answers
  differ from it. The delivery is written first and is never undone. The reply's `contract` is
  `{ saved: true }`, or `{ saved: false, message }` when the contract could not be saved, and
  the page says which of the two was saved. `message` is a sentence written for the provider;
  what was raised goes to the log. The form also sends `contract_seen`, the version of the
  contract it was showing, so the answers are not saved over a change made while it was open.
- **The events offered** are those whose status in `events.yaml` is `active` or `rehearsal`.
  The API cannot read that file once deployed, so it carries a copy,
  `api-spike/shared/events.json`. A test fails the deploy when the two differ.
- **A correction** is a new delivery that names the one it corrects (`form.corrects`). The
  earlier record is never rewritten. The organisation page links every delivery to the form,
  which opens with its answers; once a later delivery corrects one, the page says so instead,
  and while an accepted delivery's correction waits for review, that it still counts. The
  pipeline counts a correction once it is accepted (ADR-0055, `gie.submissions.superseded`).
- **Earlier records**, made with the long form this one replaced, have no `form.version`. The
  organisation page and the review queue still list them.

## Data contract

Optional. A data contract is an organisation's answers to questions 2 to 4 of the form, kept
so that its deliveries start from them (ADR-0052, ADR-0054). An organisation that has one finds
its form filled in from it, with a note saying so, and can still change any answer for one
delivery. An area's link is never part of a contract: each delivery gives its own.

- **Who saves it:** any member of the organisation, from the "Data contract" section of the
  organisation page, which opens `/form-spike/submit.html?contract`. A reviewer saves any
  organisation's, from the list at the bottom of the review queue
  (`/form-spike/submit.html?contract=<organisation>`). A member is shown who saved it when
  that was a colleague, and "the review team" otherwise. A member can also keep a delivery's
  answers as the contract, with the box at the end of the delivery form (see Submitting).
- **Where it is:** `_contracts/<organisation>.json` in the registry folder:
  `{ organisation, contract, version, recorded_at, recorded_by, recorded_as, earlier }`.
  `contract` is null when it was removed. `version` counts the saves. `recorded_as` is
  "member" or "review team", as the saver was at the time. `earlier` is what each save
  replaced, the last twenty, oldest first; no page shows it. A record that is not shaped like
  this is an error on every page, never "no contract", and is never saved over. It is read and
  saved in `api-spike/shared/contracts.js`.
- **Nobody saves over a change they have not seen.** A page sends `seen`, the version it is
  showing (0 for none). If the contract has changed since, the save is refused with 409 and
  says so. A write also replaces only the stored version it read, so two saves in the same
  instant cannot both go through.
- **Saving what is already there,** or removing where there is none, writes nothing.
- `scripts/reset_poc_registry.sh --delete` removes the contracts with everything else.

## The delivery job's states

The delivery job (`pipelines/delivery_job.py`, workflow `delivery-job.yml`) checks a short-form
delivery's answers against its file. It writes beside the deliveries; this API only reads.

- `_states/<delivery path>`: `{ delivery, states: [{ state, at, run, reason? }] }`, appended to.
  The last entry is the delivery's state: `checking`, `checked`, `could_not_be_read`,
  `could_not_be_processed` or `error`. No record means the job has not taken the delivery.
- `_work/<delivery path without .json>/`: the reading, and the specification when the answers fit.
- `_runs/<run>.json`: which number in a run's public work list is which delivery.

The organisation page and the review queue show the state. A reason written for the provider
(the file could not be read, an answer does not fit) goes to both. The reason of an error of ours
goes to reviewers only. A state the pages do not know, or a record that is not shaped like one,
makes the row "unreadable": it never reads as "received".

The job is started by hand for now, and it stops once the answers are checked. Placing a
delivery on the building map and its preview are its next part.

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
