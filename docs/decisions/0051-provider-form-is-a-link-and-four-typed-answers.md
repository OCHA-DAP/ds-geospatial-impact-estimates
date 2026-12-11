---
status: "proposed"
date: 2026-12-10
deciders: Zack Arno
---

# The provider form is a link and four typed answers

## Context and Problem Statement

A delivery is processed with no code per provider only if the pipeline is told how to read the
file: which event it is for, where the damage is, what the values mean, and which buildings
were analysed (issue 187). The form on the provider site asked for about forty things in three
levels, most of them descriptive, and its "Read the file" step was a mock-up in the browser.

The approved design (2026-12-08, pull request 209, with ADR-0049) asks for the link alone. A
job reads the file, and the provider confirms what was read on a later visit. A try-out of that
route and of a shorter one, on the real reader and the real generic step, showed the cost of
the later visit: two sittings, and a wait in between that nothing announces.

What does the form ask, and when?

## Considered Options

1. Keep the long form.
2. The link alone, then a confirmation page filled in from a reading of the file (the route of
   the design as approved).
3. The link and four typed answers in one sitting, checked against the file afterwards.

## Decision Outcome

Option 3, for now. Option 2 is parked, not rejected.

* The form asks for the link and four answers: the event; the column that holds the damage
  (empty when every row is a damaged building); what that column's values mean (categories
  sorted into damaged, not damaged and not assessed, or a number and whether a building is
  damaged at least or at most at it); and which buildings were analysed (the rows, an area
  file in the same HDX dataset, or not known).
* The API builds the answers from what was typed, in the shape the specification is built
  from, and stores only checked fields. It opens no file and asks HDX nothing: ADR-0049's rule
  that a provider's file is read only by the job still holds.
* The answers are checked against the file by the job. A wrong one (a column the file does not
  have, a value the column does not hold) comes back as a state with the reason, and the
  provider corrects it from the same form, which opens with what they typed.
* Option 1 asks for things no count depends on, and its values for how to read the file were
  never checked against anything.
* Option 2 asks the least of the provider and cannot be answered wrongly, because every choice
  comes from the file. It needs the job to run before the provider can say anything, so the
  provider always comes back a second time. It stays the better route for a provider who does
  not know their own file well, and the reader that it needs is built.

### Consequences

* Good, because a provider who knows their file is done in one sitting.
* Good, because the form works before the job exists: a delivery is recorded with its answers
  and a reviewer decides, as before.
* Bad, because an answer can be wrong, and the provider learns it only after the file is read.
  Until the job runs, only a reviewer can tell them.
* Bad, because the descriptive fields of the long form (method, imagery dates, the provider's
  own headline numbers, preliminary or final) are no longer asked. The design shows what HDX
  states instead. Nothing reads them from HDX yet.
* The form does not ask how a delivery relates to the organisation's earlier ones for the same
  event. Every delivery is recorded as starting a line of its own until that question, from
  the versions design, is added.

## More Information

The record's shape is in `provider-site/README.md`. The check is `api-spike/shared/answers.js`.
The design document on pull request 209 still describes option 2 and is updated there.

Numbers 0049 and 0050 are taken by records on open pull requests (209 and 212), so this is 0051.
