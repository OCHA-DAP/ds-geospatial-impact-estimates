# Versions of a product: how deliveries relate, and how the rehearsal tests it

**Date:** 2026-12-08
**Status:** draft for approval. An addition to the
[automatic-processing design](2026-12-08-automatic-processing-design.md). Nothing is built
from it yet.

## Intent

A provider's product changes while an event is live. A release comes out for a new area. A
later release supersedes an earlier one, because of new imagery or a better method. A release
overlaps an earlier one and nobody knows yet whether it is better. The platform has to handle
all three without anyone writing code, and the rehearsal has to prove that it does.

**Why now:** all three happened in the two real events, and each was handled by hand: per-area
loaders, a decision record and a code change for each superseding version, a hand-written rule
for one release that superseded another only where it looked. The approved design asks one
yes-or-no question, "does this replace an earlier delivery", which covers one case of the three.

## Decided

| Decision | Date |
|---|---|
| A release that overlaps an earlier one, and that nobody knows to be better, is shown **side by side** with it, each with its own numbers, until a reviewer decides how the two relate. | 2026-12-08 |
| The rehearsal is driven by a **dated graph of releases**: every release with its date and how it relates to earlier ones. The rehearsal replays the graph in order and checks the viewer after each step. | 2026-12-08 |
| Joint analysis of sources (which release is better, how sources agree, combined estimates) is a separate output of the platform. It is out of scope here and is not opened by this work. | 2026-12-08 |

## The model

**A line** is one provider's product for one event: a first delivery and everything that later
updated or replaced it. The viewer shows one entry per line.

A delivery relates to the provider's earlier deliveries for the event in one of three ways:

| Relation | What it means | Real examples |
|---|---|---|
| **Starts a line** | A new entry in the viewer. Nothing earlier is touched. This is also how an overlapping release that is not known to be better is shown: side by side | A provider's field survey beside its remote assessment; alternative versions of one analysis |
| **Updates a line** | Where the new delivery looked, its result is used. Everywhere else the line's earlier deliveries stay | A release for a new area; a re-run that covers more ground but not all of the original |
| **Replaces a line** | The line's earlier deliveries are withdrawn everywhere. The new delivery is the line | A merged dataset that takes the place of per-area files; a new method |

The rules:

- **One rule resolves a line.** For each reference building, the result comes from the most
  recent delivery in the line that assessed it, counting only deliveries since the last
  replacement. "Assessed" is the delivery's analysed set, as its specification defines it.
- **"Most recent" is the order of submission.** Nothing is inferred from dates inside a file
  or on HDX. Dates are shown; they decide nothing.
- **A delivery with no analysed set can only add.** If what was analysed is "not stated", an
  update adds its damaged buildings and clears no earlier result, because nobody knows where
  it looked.
- **The provider says, the reviewer decides.** When confirming, the provider says how the
  delivery relates to their earlier ones. The review page shows that and lets the reviewer
  change it. The relation the reviewer accepted is the one in force.
- **A reviewer can change a relation later.** Two lines standing side by side become one when
  a reviewer decides that the later one updates or replaces the earlier. The next rebuild of
  the event follows. The decision is recorded beside the delivery like any other, and earlier
  decisions are kept.
- **A delivery relates only to deliveries of the same organisation for the same event.**
- **Returning an accepted delivery takes it out of its line.** The line is then resolved
  without it, so the earlier results show again where it had been used.
- **A file that changes on HDX after acceptance changes nothing.** The accepted delivery is
  the copy that was kept. The provider submits the new file as a new delivery.

## What this changes in the approved design

- **Confirmation 5** becomes "How does this relate to what you delivered before for this
  event?", shown only when the organisation has an earlier delivery for the event. The
  choices: a separate product (starts a line), adds to or updates one of the lines, replaces
  one of the lines. Still one question, so still at most five.
- **The specification** carries `relation` in place of `replaces`: it starts a line, or it
  updates or replaces the line named. This is the provider's statement and is never edited.
- **The review decision** carries the relation the reviewer accepted, and a later decision can
  change it.
- **The event build** resolves each line by the rule above before it joins the lines into the
  event's facts.
- **The viewer** shows one entry per line. When an organisation has more than one line in an
  event, each entry carries the release date of its first delivery, as HDX states it.
- **The event build writes the event's release graph** beside its other metadata: every
  accepted delivery with its date, its line and its relation. The rehearsal checks it, and a
  product-history view can read it later.

The reader's code that exists (the first build step) writes `replaces`. It changes to
`relation` before that step is merged, so nothing has to migrate.

## The release graph

One file describes a rehearsal. It is the script and the expected result in one place:

```
event: 20260624-ve-earthquake-rehearsal
releases:
  - id: provider-a-area-1
    date: 2026-06-26                 # as HDX states it; shown, never used to order
    organisation: provider-a
    file: https://data.humdata.org/dataset/…/resource/…
    answers: {damage: …, analysed: …}
    relation: starts
    expect:                          # after this release is accepted and the event is rebuilt
      entries: [Provider A]
      Provider A: {damaged: 120, analysed: 2400}

  - id: provider-a-area-2
    date: 2026-06-27
    relation: {updates: provider-a-area-1}
    expect:
      entries: [Provider A]          # still one entry: the line grew
      Provider A: {damaged: 310, analysed: 5100}

  - id: provider-a-rerun
    date: 2026-06-29
    relation: starts                 # overlaps, not known to be better: side by side
    expect:
      entries: [Provider A (26 Jun), Provider A (29 Jun)]

decisions:                           # what a reviewer does later, replayed in order too
  - after: provider-a-rerun
    decide: {provider-a-rerun: {updates: provider-a-area-1}}
    expect:
      entries: [Provider A]
```

The releases are the nodes, the relations and the reviewer's decisions are the edges, and the
order of the file is the order of submission. It is a directed graph without cycles: a
delivery can only relate to something submitted before it, and the replay refuses a graph
that says otherwise.

## The scenarios

Each is a small release graph with numbers worked out by hand.

| # | Scenario | What it proves |
|---|---|---|
| 1 | A second area: two releases that do not overlap, the second updates | One entry; the totals are the sum |
| 2 | An extended area: the second covers part of the first and more, and updates | Inside the second's analysed area its results are used; outside, the first's stay |
| 3 | A new method: the second replaces | Nothing of the first remains, also where the second did not look |
| 4 | Not known to be better: the second overlaps and starts its own line | Two entries, each with its own numbers; neither changes the other |
| 5 | A reviewer decides later: scenario 4, then "the second updates the first" | Two entries become one; the result equals scenario 2 |
| 6 | Three in a row: update, then replace, then update | Only deliveries since the replacement count |
| 7 | An accepted delivery is returned | The line falls back to what it showed before |
| 8 | An update with no analysed set | It adds damaged buildings and clears none |
| 9 | The same file delivered twice with different damage columns | Two lines side by side from one file |
| 10 | Graphs that must be refused: a relation to another organisation's delivery, to another event's, to a later delivery, to itself | Each is refused with the reason, and nothing is built |
| 11 | The file changes on HDX after acceptance | The viewer does not change |

## Three levels of testing, and where each is built

1. **The rule alone.** Resolving a line is a function of the deliveries' results and their
   relations. It is tested on hand-made tables of a dozen buildings, one test per scenario,
   with no files. Built with the event build (step 3 of the build order).
2. **Replay on made-up files.** The release graphs above, with small files the tests make,
   run through the reader, the specification, the generic step and the event build, with the
   expected numbers checked after every release. No network. Built with steps 2 and 3.
3. **The Venezuela rehearsal.** A release graph of what providers really published, in the
   order and on the dates HDX records, replayed through the real route. The real history
   gives scenario 1 (two per-area releases a day apart), scenario 3 (a version 3 beside a
   version 2 in one dataset), scenario 4 (a field survey beside a remote assessment) and
   scenario 9 (one file with three alternative flags). Scenario 2 exists in the Colombia
   files. The numbers of the first replay are checked by a person and then kept, so that a
   later replay shows any change. Run by hand once step 3 exists, and through the scheduled
   job once step 4 does.

## Out of scope

- Joint analysis: saying which release is better, showing where two releases disagree,
  combining them.
- A version that changes kind, such as areas first and buildings later. Areas are not built
  yet.
- Relations between different organisations' deliveries.
- A product-history view in the viewer. The event build writes the data for it; nothing
  reads it yet.

## Calls I made

Each is a default that can be overturned.

- **The reviewer has the final say on a relation.** The provider's statement is the default
  the reviewer sees.
- **A relation points at a line, not at one delivery.** "Replaces" withdraws the whole line
  so far, which is what a merged dataset or a new method needs. Taking out one bad delivery
  is done by returning it.
- **Order is the order of submission,** not any date.
- **An update with no analysed set only adds.**
- **The real Venezuela release graph is kept outside the repository,** beside the rehearsal
  sheet, because it holds our reading of each provider's file. The scenarios on made-up files
  are in the repository with the tests.
- **An entry's label is the organisation's name,** plus the first release's date when the
  organisation has more than one line.

## Left to the builder

The file format of the release graph beyond the sketch above; where a line's id comes from;
how the review page lets a reviewer change a relation; how the replay drives the review step
before the scheduled job exists; the wording of the fifth confirmation.
