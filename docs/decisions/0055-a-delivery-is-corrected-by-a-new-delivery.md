---
status: "accepted"
date: 2026-12-11
deciders: Zack Arno
---

# A mistake in a delivery is put right by a new delivery, and nothing is edited

## Context and Problem Statement

Providers and reviewers will make mistakes: a wrong column, a wrong threshold, the wrong event,
a link to the wrong file. Someone has to be able to put that right, and afterwards it has to be
clear what was said, by whom, and which version counts.

The registry never rewrites a record. A delivery, each decision about it and each thing the job
did are kept as they were made. The job also stores what it checked beside the delivery
(`_work/<delivery>/`), built from the answers the record held.

One part exists. A provider can correct a delivery that came back, and the correction is a new
delivery that names the earlier one (`form.corrects`). Three things are not settled:

1. Who may correct what, and whether a reviewer may change what a provider said.
2. Which of a delivery and its correction counts. Nothing outside the site reads
   `form.corrects` today: not the job, and not the pipeline's reader of accepted deliveries.
3. Where someone sees what happened to a delivery.

## Considered Options

1. A delivery is edited in place, by its provider or by a reviewer.
2. Edited in place, with the earlier versions kept inside the record.
3. A correction is always a new delivery. The earlier one stays as it was, and a rule says
   which counts.

## Decision Outcome

Option 3, with the rules below.

**Who corrects**

* A member of the organisation can correct any of its deliveries at any time, not only one
  that came back. The form opens with what was typed.
* A reviewer does not change what a provider said. A reviewer returns the delivery with a note
  saying what to change. (Built.)
* When the provider cannot do it in time, a reviewer may file the correction for them. It is a
  new delivery in the organisation's name. Its record holds the reviewer's address, that it was
  filed for the organisation, and a note saying why. The organisation page shows it as
  corrected by the review team, with the note.

**What a correction is**

* A whole delivery: the link and every answer. It is checked against its file and reviewed
  like any other delivery. There is no partial change.
* It names the one delivery it corrects, which belongs to the same organisation. A correction
  can itself be corrected.

**Which one counts**

* A delivery is out once a later delivery that corrects it has been accepted: out of the map,
  out of its line, and out of the job's further work. This is the same as a reviewer returning
  an accepted delivery in the [versions design](../superpowers/specs/2026-12-08-delivery-versions-design.md).
* Corrections make a family: a delivery, every correction of it, every correction of those,
  and so on. A family counts once. When it holds an accepted correction, the newest accepted
  one takes the family's place, and every member submitted before it is out. A member
  submitted after it, such as a correction waiting for its review, is not. So two corrections
  of the same delivery (two open pages, say) never both count.
* What counts follows the decisions as they stand. If an accepted correction is returned
  later, what it replaced counts again, until a correction in the family is accepted. To take
  a delivery out without a correction to replace it, a reviewer returns it.
* A correction that names no usable delivery (one missing from the registry, of another
  organisation, or not earlier) replaces nothing. The site cannot write one; a record edited
  or deleted by hand can leave one. The job states it as an error on the correction, with the
  reason, and goes on with the rest. The pipeline's listing stops on it rather than count it.
* Until the correction is accepted, the earlier delivery stays as it was. An accepted delivery
  is not taken off the map because someone has started to correct it.
* A correction takes the earlier delivery's place in the order of its line. It does not count
  as newer than the deliveries made in between. Otherwise correcting the first delivery of a
  line would override every update since.
* A correction that moves a delivery to another event takes no place in the old line: the
  earlier delivery is out, and the correction relates to the new event's deliveries as it says.

**The log**

* Nothing is rewritten, so the records are the log:
  * the delivery, `<date>/<organisation>_<event>_<time>.json`: who submitted it, when, and what
    it corrects;
  * the decisions, `_reviews/<delivery>`: who decided, when, and the note;
  * what the job did, `_states/<delivery>`: each state, when, and the reason.
* A delivery is shown with its history: what it corrects, what corrects it, each decision and
  each state.

**What this does not cover**

* New data is not a correction. A provider with a new or wider analysis submits a new delivery
  and says how it relates to the earlier ones (it starts, updates or replaces a line: the
  versions design). A correction is for when what was said about a delivery was wrong.
* The data contract is a setting of the organisation, not a record of something delivered. It
  is changed in place, and its record keeps who changed it and when.
* Taking a delivery back without replacing it is open. Today a reviewer returns it, which takes
  it out. Whether a provider can withdraw one themselves is not decided.

Why not the others:

* Option 1 loses what the provider said, and leaves what the job checked describing answers
  the record no longer holds.
* Option 2 keeps the words but not the rest. The job's states, its stored work and the review
  decisions are all filed under the delivery's path. An edit would need each of them to say
  which version of the record it was about. A new delivery gets a path of its own and goes
  through the same check and the same review with no special case.

### Consequences

* Good, because what the job checked always matches the record it was made from.
* Good, because nobody's words are changed by someone else, and every change has a name and a
  time.
* Bad, because there are more records, and the pages have to fold a chain of corrections into
  one history.
* Bad, because the review queue does not yet show which delivery of a chain counts: it lists
  each with its own decision. The pipeline counts only the newest accepted correction (step 1),
  and the organisation page says when a delivery was corrected (step 2). Step 4 shows it in one
  place.

### What is built, and the order of the rest

Built: a correction is a new delivery that names the earlier one; the organisation page offers
it on a delivery that came back; both pages say what a delivery corrects. Step 1 (2026-12-14):
`gie.submissions.superseded` holds the rule, and the job lists the deliveries it left out, with
what replaced each, in its run's record (`_runs/<run>.json`, `left_out`, and the broken
corrections under `broken`). `pipelines/submission_queue.py` counts replaced deliveries apart.
Step 2 (2026-12-14): the organisation page offers a correction on every delivery, says when a
later delivery corrects one, and, while an accepted delivery's correction waits for review,
that it still counts.

To build, in this order:

1. The pipeline's reader and the job leave out a delivery that an accepted delivery corrects.
   (Built.)
2. "Correct" on every delivery of the organisation page. It waits for step 1: without it, a
   correction of an accepted delivery would count twice. (Built.)
3. A reviewer's correction for an organisation, with its note.
4. A delivery's history shown in one place.

## More Information

`provider-site/README.md`, "Submitting", describes the correction as it is built.
`api-spike/submit/index.js` writes `form.corrects`.
