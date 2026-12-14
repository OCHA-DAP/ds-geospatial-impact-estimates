# Damage Analysis Platform: from a provider's link to the viewer, with no code per provider

**Date:** 2026-12-08, changed 2026-12-10
**Status:** approved 2026-12-08, with licences treated as open. Changed on 2026-12-10 after
a try-out of the provider pages: see "Changed on 2026-12-10". The changes are proposed until
the product owner has read them here. Built so far: the reader, the generic step for
polygons, points and ids, and the provider pages (pull requests 210 to 212, 214 and 215).
**Driver:** issue #187. The provider side works up to an accepted delivery: register, sign
in, submit, review. Nothing processes a delivery. The Venezuela pipeline is hand-written
modules for nine fixed sources, and it cannot fill an event one source at a time. This
document designs what replaces it for new deliveries. A delivery is described by a short
**specification**, built from a few answers the provider gives and checked against what
code reads from the file, and one generic step turns any such delivery into what the viewer
shows.

Builds on the [provider registry design](2026-11-27-provider-registry-design.md) (approval
model, delivery states) and on ADR-0044, ADR-0047 and ADR-0048. Companion decision:
[ADR-0049](../../decisions/0049-provider-files-read-by-a-job-not-in-the-site.md).

## Intent

When a provider submits a delivery, the platform processes it with no one writing code for
that provider. The provider gives one link to a file on HDX and the few things only they
know, above all what "damaged" means in their file. A job reads the file and the HDX
record and checks those answers against it. The delivery is then placed on the
reference buildings and built into map layers that only the provider and the reviewers can
see. A reviewer's accept puts it on the development viewer. The public viewer stays behind
the existing publish step.

**Why:** hand-written adapters do not scale to the next event, and they hide the
interpretation of a provider's file in code the provider never sees. The specification
makes that interpretation short, explicit and confirmed by the people who made the file.

## Decided before this document

These are the product owner's decisions, with their dates. The design takes them as given.

| Decision | Date |
|---|---|
| The real route, built generically: no adapter per provider. The form plus what code reads from the file replace the adapters. | 2026-12-07 |
| Visibility: a delivery is processed into a preview that only its provider and the reviewers see. A reviewer's accept puts it on the development viewer. The public viewer stays behind the publish step. | 2026-12-07 |
| Forms hold the fewest fields possible. Anything code can work out from the file or the HDX record is shown, never typed. | 2026-12-07 |
| Sign-up asks for name, organisation and email. | 2026-12-07 |
| What code fills in, the provider confirms. Nothing guessed goes into a number unconfirmed. The delivery is one typed link plus at most five confirmations. **Changed 2026-12-10:** the provider types the answers and code checks them; still nothing guessed goes into a number. | 2026-12-07 |
| Files come from HDX only. Providers who are not there yet get help to publish there. | 2026-12-07 |
| No file uploads, ever: links only. | 2026-11-20 |
| No new emails. The page shows what was found and the provider confirms there. **Replaced 2026-12-10** by one email per outcome. | 2026-12-08 |
| For the proof of concept the file is read by a job, and the provider sees the result later, not while filling in the form. Reading inside the provider site is parked (ADR-0049). | 2026-12-08 |
| Providers are approved before they can submit, as the provider registry design sets out (its decision 3). Designed, not built, and not part of this document. | 2026-11-27, restated 2026-12-08 |
| Licences are not checked for now: every delivery is treated as open. A gate is built later if one is needed. | 2026-12-08 |
| The provider answers four questions with the link, in one sitting. The job checks the answers against the file, and a wrong one comes back to be corrected. The link-then-confirm route is parked, not dropped (ADR-0051). | 2026-12-10 |
| An organisation can have a data contract: three of the four answers, agreed before a crisis and recorded by staff. It fills in the form. It is optional, and an area's link is still given with each delivery (ADR-0052). | 2026-12-10 |
| The organisation's members save its data contract, on their organisation page, and a reviewer can save it for them. This replaces "recorded by staff" in the row above (ADR-0054). | 2026-12-11 |
| One email per outcome: ready to preview, or needs a correction. | 2026-12-10 |
| The provider pages go on the site before the job exists. Until the job runs, a delivery says "received" and a reviewer decides. | 2026-12-10 |

## Changed on 2026-12-10

A try-out ran both routes on the real reader and the real generic step, and the product
owner used them. Three things changed. The sections below describe the design as it now
stands, and say where they differ from what was approved on 2026-12-08.

- **Answers in one sitting.** The form takes the link and four typed answers. The approved
  route (the link alone, then a confirmation page filled in from the reading) always takes a
  second visit after a wait. It is parked, and its sketch is kept under "What the provider
  does". What it needs, the reader, is built and is what the job uses to check the answers.
- **A data contract.** A partner met before a crisis does not retype what was agreed.
- **An email per outcome.** With one sitting, the provider is not on the page when the
  result arrives, so the site tells them.

What did not change: a provider's file is opened only by the job's key-less part (ADR-0049),
nothing about a delivery reaches a viewer before a reviewer accepts it, and no number rests
on an answer that was not checked against the file.

## Goals

1. A delivery from a provider nobody has written code for reaches the preview with no code
   change.
2. The provider types one link and four answers in one sitting. They come back to look at
   the preview, or to correct an answer the file contradicts.
3. Every number on a viewer rests on facts read from the file and answers the provider
   gave, checked against the file. Nothing rests on a guess.
4. A reviewer's accept is the only step between the preview and the development viewer.
5. An event fills one delivery at a time. No delivery needs another one to be processed.
6. Every failure has a name that the provider and the reviewer can see. Nothing is shown
   in part.

## Non-goals

- Re-running or replacing the Venezuela and Colombia results. The existing adapters and
  their common models keep serving those two events, untouched.
- Rasters, areas and grid cells, and amounts such as debris tonnes in the first slices.
  They are designed in here and built after building polygons, points and ids.
- Copernicus EMS. It arrives through its own service, not as a provider's link, and keeps
  its own chain. Bringing it into an event built this way is a later step.
- Files that are not on HDX.
- UN sign-in, the registry's move to Postgres, the approval screens, and the provider API's
  move to Python. Those belong to the provider registry design and ADR-0044.
- Changes to the public viewer or to the publish step.
- Notifications other than the one email per outcome.

## Anti-goals

The work has failed, even if it runs, when any of these is true:

- A number on a viewer rests on a guess nobody confirmed.
- An automatic job can write the published folders, so a delivery could reach the public
  without the publish step.
- Anything about a delivery shows on a viewer before a reviewer accepts it.
- A person's name or address appears in a public log, a run input or a file a job writes.
- A job that holds a storage key opens a provider's file with a geospatial library.
- A failed or unfinished step looks like "no damage found".

## What the provider does

One sitting. The numbers in this sketch are invented.

```
1. Submit a delivery
   Link to your file on HDX   [ https://data.humdata.org/dataset/…/resource/…  ]
                              building_damage.gpkg · GeoPackage · 2.6 MB · stored by HDX
   1  Which event is this for?            [ Venezuela rehearsal     v ]
   2  Which column holds the damage?      [ damage_class ]
   3  What do that column's values mean?
        (o) categories   damaged [ destroyed, major ]  not damaged [ none ]  not assessed [  ]
        ( ) numbers      damaged when the value is [ at least v ] [      ]
   4  Which buildings were analysed?
        ( ) the buildings in the file
        (o) every building inside an area  [ link to the area file on HDX ]
        ( ) neither is known
   [ Submit ]

   -> Received. You can close this page. An email tells you when it is ready to preview,
      or when an answer needs a correction.

2. Your organisation page
   Delivery                    State
   building_damage.gpkg        Processing: checking your answers
   damage_points.geojson       Processing: placing it on the building map
   footprints_v2.gpkg          Preview ready                            [ Open ]
   damage_points.csv           Could not be processed: the file has no
                               column named damage_grad                 [ Correct your answers ]

3. Preview (you and the reviewers only)
   a map of the delivery, "1,300 damaged of 10,150 analysed buildings", and what you answered
```

An answer can be wrong: a column the file does not have, a value the column does not hold.
The job finds that when it reads the file. The delivery then says why, an email says so, and
"Correct your answers" opens the same form with what was typed. The correction is a new
delivery that names the one it corrects. No record is rewritten.

**A data contract** (ADR-0052, ADR-0054) spares a partner we met before a crisis from typing
questions 2 to 4 each time. Its members save it, once per organisation, on their organisation
page, and a reviewer can save it for them. That organisation's
form then arrives with those three answers filled in and a note saying so. The partner can
change any of them for one delivery, and the answers are checked like any others. When an
area was agreed, its link is still given with each delivery, because each delivery has its
own area file. A contract is optional: a partner who arrives during a crisis answers the four
questions.

### From a link to a preview: who does what, and where it is kept

Every path below is under the registry folder on development storage,
`projects/ds-geospatial-impact-estimates/spike/submissions/` in the account `imb0chd0dev`.
`<delivery>` is a delivery's own path, `<date>/<organisation>_<event>_<time>`.

| # | Who | Does what | How long | What is written |
|---|---|---|---|---|
| 0 | A member of the organisation, or a reviewer for them. Optional, before a crisis | Saves the data contract | Minutes | `_contracts/<organisation>.json` |
| 1 | The provider, on the site | Pastes the link, answers the four questions, submits | A minute or two | `<delivery>.json`: the link, the answers, what was typed. Never rewritten |
| 2 | The job's Plan part, holding the folder's key | Finds the deliveries nothing has taken yet and marks each as taken | Seconds, once the next run starts | `_states/<delivery>.json`: "checking your answers" |
| 3 | The job's Read part, holding no key | Downloads the file from HDX, reads it, checks the answers against the reading, builds the specification, marks each row damaged, not damaged or not assessed | Seconds to a few minutes | Nothing in storage. It hands the reading, the specification and the marked rows to the next part as files |
| 4 | The job's Write part, holding the folder's key | Stores what the Read part made. If an answer does not fit the file, the delivery stops here with the reason | Seconds | `_work/<delivery>/reading.json`, `spec.json`; `_states/<delivery>.json`: "placing it on the building map", or "could not be processed" with the reason |
| 5 | The job's Write part, also holding a key that reads the event's buildings | Places the marked rows on the reference buildings, counts per admin unit, builds the preview map | A minute or two | `_work/<delivery>/buildings.parquet`, `facts.parquet`, `preview.pmtiles`, `summary.json`; `_states/<delivery>.json`: "preview ready" |
| 6 | The site | Emails the provider: ready to preview, or needs a correction | At once | The state records that the mail was sent |
| 7 | The provider | Opens the preview, or corrects the answers | | A correction is a new `<delivery>.json` naming the one it corrects |
| 8 | A reviewer | Accepts, or returns with a note | | `_reviews/<delivery>.json` |
| 9 | The job, at its next run | Rebuilds the event from every accepted delivery | Minutes | `gold/` and `platinum/`, with the working key |

Measured in the try-out on 2026-12-10, on a laptop, with the job started at once: a misspelt
column came back in 8 seconds, and a delivery reached "preview ready" in 79 to 103 seconds. On
the site the wait for the next scheduled run comes on top (see "The job").

Steps 2 to 4 need only the folder's key, which exists. Step 5 needs read access to the event's
buildings and admin boundaries. Step 9 needs the working key. How step 6 is triggered (the job
asks the site, which holds the mail relay's key) is not designed yet.

### Parked: the link alone, then a confirmation

The route approved on 2026-12-08 asks for the link alone. The job reads the file, and the
provider comes back to a page filled in from the reading: the event the file lies inside, the
one column that fits, each value with its row count to mark as damaged, not damaged or not
assessed, and the area file found beside the product. They confirm, and the job places the
delivery.

It asks the least of the provider and cannot be answered wrongly, because every choice comes
from the file. It was parked on 2026-12-10 because it always takes two visits, with a wait in
between (ADR-0051). Its reader is built and is the same one the job uses. It remains the
better route for a provider who does not know their own file well.

### The link is checked at once

One thing does happen at once. When the link is typed, the page itself asks HDX's public
record for that file and shows its name, format and size, or says what is wrong with the
link: not a file, not stored by HDX, a whole dataset instead of one file (it then lists the
dataset's files to pick from). HDX's record answers a page on any site, so nothing of ours
is involved and no file is opened. If HDX does not answer, the page says so and the link
can still be submitted; the job checks it in any case.

## The reader

One Python module with no dependency on the site. It is given an HDX file and returns a
**reading**: facts, proposals and refusals, each naming the rule that produced it.

How it gets the file, in this order:

1. It asks HDX for the dataset record (`package_show`, public) and finds the file in it. It
   accepts a file only when HDX says it is an upload stored by HDX (`url_type: upload`).
2. It downloads through HDX's own download address and follows a redirect only into HDX's
   file store, under that file's own folder. It stops at a size cap.
3. It computes the checksum (SHA-256) and the size. Only then does a geospatial library
   open the file.

What it reads:

- **From the HDX record:** the publishing organisation, the title, the licence, the method
  text and caveats, the period, the country, and the dataset's other files.
- **From the file:** the format, the layers, the coordinate system, the number of rows, the
  extent, and every column with its type, its missing count and its values (the distinct
  values when there are few, the range when it is a number).
- **The kind of file**, by fixed rules: building-sized polygons, points, equal-sized cells,
  a few large areas, a table with coordinates or ids only, a raster of values, a picture.

What it proposes, never decides:

- The damage column, when exactly one column fits by name. When several fit, it lists them
  and says the choice is open.
- How damage is written in that column: a flag, a few classes, or a score.
- The analysed-area file, when a file beside the product has a matching name, holds a few
  large shapes, and covers the product's extent.
- That the rows carry reference-building ids, when a column holds them.
- The event, when the file's extent overlaps the box of exactly one event that takes
  deliveries. The box in the event registry is a rough hint, so a file outside every box is
  not refused: the provider picks the event and the reviewer sees the mismatch. The reading
  carries the list of events that take deliveries, read from the event registry. The form
  needs that list before any reading exists, so the site's API carries a copy of it, which a
  test keeps equal to the registry.

What it refuses, with the reason: a picture (colour bands, not values), totals per district
with no shapes, a table with neither coordinates nor ids, a kind of file not built yet.

The reading is tied to the file's checksum. A reading is never used for a file with a
different checksum.

**Evidence for this split.** On 2026-12-07 a throwaway version of these rules ran on 28
files from 8 HDX datasets of 7 providers. Format, coordinate system, row count and location
were right on all 28, and the kind of shape on 26. The analysed-area file was found beside
the product in all 6 datasets that have one. What "damaged" means could not be settled by
code in several, and no further rule fixes that: in one product a 0/1 column's zeros mean
"possible damage"; one has no damage column because every row is a damaged building; in one
a column named `damaged` counts volunteer votes; one ships three alternative flags. That is
why the provider is asked.

The record of that inspection is kept out of this public repository on purpose. It is in
the maintainer's clone, in the main checkout and not in worktrees, at
`docs/provider-sign-in/file-inspection-2026-12-07/` (excluded from git): `downloads.tsv`
lists the 28 files with their HDX ids, `report.json` holds what was found for each, and
`interrogate.py` is the throwaway code. The two files it got wrong hold hexagonal grid
cells, which a size rule took for building footprints.

## What the provider answers

Four things, typed with the link. A fifth is designed and not asked yet. (This section was
"What the provider confirms" until 2026-12-10. On the parked route the same items are
confirmations, each proposed from the reading: the last column says what the page proposed.)

| # | Answer | How it is given | On the parked route, what the page proposes |
|---|---|---|---|
| 1 | The event | Chosen from the events that take deliveries | The event whose box the file overlaps, when there is exactly one |
| 2 | Where damage is | The column's name, typed. Empty when every row is a damaged building | The one column that fits, or a choice; or "every row is a damaged building" when none fits |
| 3 | What counts as damaged | Categories: each value typed as damaged, not damaged or not assessed. Numbers: a threshold, and whether a building is damaged at least or at most at it | The values with their counts, each to mark. Score: a threshold and its direction |
| 4 | What was analysed | The rows of the file; or an area file in the same HDX dataset, by its link; or not known | The area file found beside the product; or "every row is a building that was assessed"; or "not stated" |
| 5 | How this relates to what the organisation delivered before for the event | Not asked yet. Every delivery is recorded as starting a line of its own | A separate product, an update of an earlier one, or a replacement for it: see the [versions design](2026-12-08-delivery-versions-design.md) |

The site refuses, at once, what cannot be right whatever the file holds: no link, a link that
is not one file on HDX, an event that takes no deliveries, a question left open, a value typed
twice. The job checks the rest against its reading of the file: the column exists, every
value the column holds is marked and no value is typed that it does not hold, a threshold lies
inside the column's range, the area file is one found beside the file. The first answer that
does not fit stops the delivery, with the reason.

For a raster, answers 2 and 3 become: which band, which pixel values or threshold
count as damaged, and whether empty pixels mean "not analysed" or "nothing found". The
raster's filled area is not assumed to be the analysed area.

Shown as HDX states them, never typed: organisation, title, licence, method text, caveats,
period. No count depends on them.

"Not stated" for what was analysed is allowed and has a visible consequence: the delivery
shows counts of damaged buildings and no rates, and it is left out of every denominator.
That is how the viewer already treats a source with no analysed set.

Damage is recorded as damaged, not damaged or not assessed. Grades (possibly damaged,
destroyed) are not asked. The numbers every source shares are counts of damaged and analysed
buildings; a later version can add an optional grade per value.

## The specification

The specification is the whole of what the pipeline needs to know about a delivery. It is
the contract between the provider site and the generic step, and it replaces the adapter.

```
specification
  version      a number, so the shape can change later
  event        the event's id in the registry
  file         HDX dataset id, HDX file id, layer, bytes, sha256
  kind         as the reader found it
  damage       one of:
                 a column + the values that mean damaged / not damaged / not assessed
                 a column + a threshold + its direction
                 every row is damaged
                 (raster) a band + pixel values or a threshold + what empty pixels mean
  analysed     one of:
                 an area file: HDX dataset id, HDX file id, bytes, sha256
                 the rows themselves
                 not stated
  relation     starts a line, or updates or replaces a line of the same organisation
               (see the versions design)
```

Rules:

- The job builds it from the provider's answers and its reading of the file, and checks
  every answer against the reading: the column exists, the values are among the column's
  values, the event takes deliveries. Answers that do not fit the reading stop the delivery
  with the reason, and no specification is stored. (As approved on 2026-12-08, the site built
  it when the provider confirmed. The site never has the reading now.)
- It holds no person's name or address. Who submitted it stays in the registry record.
- It is never edited. A correction is a new delivery that replaces the earlier one.
- The generic step trusts nothing in it without checking it against the file again.

## The generic step

A delivery with a specification is processed alone, in three parts.

**1. Normalise.** The file's size and checksum are compared with the specification. In one
run of the job the same download is read and normalised, so they match. When a file is
fetched a second time (a later re-run, or the parked route), a different file stops here:
the delivery is read again from the start, and says the file on HDX changed. Each answer is checked
against the file. The output is one table in a fixed shape: one row per delivered feature
with its shape, its class (damaged, not damaged, not assessed) and its reference-building
id when the file carries one. The area file, when there is one, becomes one table of shapes.
This part opens the provider's file, so it runs in a job that holds no key.

The file itself is kept, as the provider registry design already says ("fetched into
bronze"). HDX lets a file be replaced in place, so without our own copy an accepted
delivery could not be processed again after a rule is fixed or a grade is added. The read
job hands the file on, and the write job stores it without opening it: beside the
delivery records until a reviewer accepts, and in `bronze` from then on. The submission page
says that a copy is kept for processing.

**2. Place.** The damage is put on the event's reference buildings, the Overture set the
pipeline already keeps per event. The rules are the ones the adapters use today:

| Kind | Placement | In use today for |
|---|---|---|
| Rows with reference-building ids | Join by id. Stop when fewer than 95% of the ids exist in the event's building set, because the two are then different releases and a join would undercount | Microsoft in Colombia |
| Building polygons without ids | The reference building that contains a point inside the delivered polygon | Microsoft's id-less rows in Colombia, IMPACT, UH |
| Points | The nearest reference building within 20 m | Copernicus points, HOT, DISHA |
| Raster of values | The value under each reference building's centre | LIST. Later slice |
| Areas and grid cells | Later slice | |

The analysed set follows answer 4. An area file: the reference buildings whose centre
lies in the area. The rows themselves: the reference buildings matched by a row marked
damaged or not damaged. Not stated: none. A building matched by a row marked not assessed is
never in the analysed set, whichever of the three was given.

When rows carry ids and fewer than 95% match: rows that also have shapes are placed by
their shapes, and the result and the preview say that the ids were not used and what share
matched. Rows with ids and no shapes stop with that reason.

When several rows land on one reference building, damaged wins over not damaged, and either
wins over not assessed. The result records how many rows found a reference building and how
many did not, and the preview shows both, so a poor match is visible to the provider and to
the reviewer before anyone accepts it.

The output for one delivery is a table per building (reference id, damaged, analysed) and
the facts per unit in the shape gold already uses (`facts.parquet`: H3 cells and admin
units; `exposed_buildings`, `analysed_buildings`, `coverage_fraction`, `damaged_detected`,
and `damaged_extrapolated` under the existing 25% coverage rule).

The event's reference buildings have to cover the delivery. Today the regions to fetch are
chosen from four named sources' extents (`ingest_overture.py`). The generic step fetches
any first-level admin region the delivery touches that the event's set lacks.

An event's set comes from one Overture release, recorded with the event. A region added
later comes from that same release, so ids agree across the event. If the release can no
longer be fetched, the step stops and says so, and the maintainer decides whether to rebuild
the event's set on a newer one. The rehearsal event starts from a copy of Venezuela's set
(same place, release 2026-06-17.0), so the comparison with the adapters is like for like.
Whether that release can still be fetched is not checked yet; slice 2 checks it first.

**3. Build the preview.** Tiles and values for this one delivery, in the form the viewer
reads.

## Preview, accept and the viewers

- **Before accept, nothing about a delivery is in `gold/` or `platinum/`.** Its reading, its
  normalised table, its placement and its preview live in a preview area beside the delivery
  records. The viewers read `platinum` only, and the publish step copies `gold` and
  `platinum` only, so an unaccepted delivery can reach neither viewer nor the published
  folders. (The viewers' token reads `platinum` or `platinum-prod` and nothing else.)
- **The provider site serves the preview** through its API, after checking the session: the
  provider's own organisation, or a reviewer. The preview page is small: a map of the
  delivery on the reference buildings, the analysed area's outline, the counts, and what was
  answered. The reviewer's queue links to it.
- **Accept** uses the existing review gate. At the job's next run the event is rebuilt from
  every accepted delivery: the per-delivery facts are joined into the event's gold, and
  platinum is built from that. The development viewer reads platinum (ADR-0047).
- **Return** changes nothing on any viewer.
- **Versions.** A delivery starts a line, updates one or replaces one, and the rebuild
  resolves each line before it joins them. The rules are in the [versions design](2026-12-08-delivery-versions-design.md).
- **Public.** The publish step is unchanged, and a rehearsal event is never published
  (ADR-0048).
- **Licences** are shown as HDX states them and checked nowhere, at accept or at publish
  (decided 2026-12-08). Two facts for whoever builds a gate later: the development viewer's
  data can be fetched by anyone who has its address, and the publish step has no filter per
  source.

## The viewer: names and colours from data

Today the viewer learns which sources an event has from a file (`meta/sources.json`), and
takes each source's name, colour and order from tables in its code. A source it does not
know shows under its raw key, in grey. The building points, the extent outlines and the
agreement legend are tied to source names in code, and on the pipeline side the method
cards and the extents raise for a source they do not know.

For an event built by the generic step:

- **A source is one organisation's line of deliveries for an event:** a first delivery and
  everything that later updated or replaced it. Its name is the organisation's name from
  the registry. If an organisation has two lines in one event, each carries the release date
  of its first delivery (see the [versions design](2026-12-08-delivery-versions-design.md)).
- The event build writes each source's name, colour, order, the names of its fields in the
  building tiles, whether it has an analysed set, and its extent into `meta/sources.json`.
  The viewer uses them when they are there and keeps its tables for the two existing events.
- Colours come from a fixed palette in order of first acceptance, and are stored, so a
  source keeps its colour.
- The method card is written from the HDX record: method text, caveats, licence, and a link
  to the dataset.
- The agreement view, which compares two named sources, is off for these events.
- What these events put in `platinum`, and so on the development viewer: the reference
  buildings each source marks, as points with a flag; the facts per H3 cell and admin unit;
  and each source's analysed-area outline. The "native data" view, which shows a source's
  own shapes, is not built for these events in the first version, so a provider's own
  shapes never leave the preview.

The event build is new code beside `harmonize_common.py`, `harmonize_common_co.py`,
`stage_serving.py` and the per-source parts of `build_platinum.py`. Those stay as they are
for the two existing events. Several of them stop when Copernicus or Microsoft is absent,
which is why the new events do not go through them.

## The job

A GitHub Actions workflow in this repository, on `main`, started by a schedule and by hand.
Each run does whatever is waiting:

| Job | Holds | Does |
|---|---|---|
| Plan | The registry folder's key | Lists deliveries that nothing has taken yet, and events to rebuild. Marks each delivery as taken. Passes on a work list: a number per delivery that says nothing about it, with its HDX link and its answers. No name, no address, no organisation |
| Read | No key | For each delivery on the list: downloads the file from HDX, reads it, checks the answers against the reading and builds the specification, and marks each row. Hands its results on as files |
| Write | The registry folder's key, a key that reads the event's buildings and, for rebuilds, a working key | Stores readings, specifications and states beside the deliveries. Places, builds previews, rebuilds events with newly accepted deliveries |

The numbered steps, with what each writes and where, are under "From a link to a preview".
A delivery's path holds its organisation's key, so the work list never carries the path: the
number stands for it, and only the parts that hold the folder's key can turn one into the
other.

- **The wait.** The provider's wait for a result is the time to the next scheduled run,
  plus how late that run starts, plus the run. GitHub's shortest schedule is every 5
  minutes. Measured on 2026-12-08: a run that read three files took 22 to 32 seconds from
  its start to its end (5 runs). How late scheduled runs start, from this repository's
  own history: its one daily schedule, set for 04:43 UTC, started within about a minute
  and a half of its time on 36 of the last 40 days, and 6 to 8 minutes late on the other
  4. That is one quiet hour. GitHub's documentation says scheduled runs start late when it
  is busy, above all at the start of each hour, and that a run can then be dropped. A
  dropped run only delays things, because every run does whatever is waiting. So "a few
  minutes" is the expectation, and slice 4 measures the real figure in working hours. If
  minutes prove too slow, the site can start the run itself, which needs one new key in the
  site (ADR-0049).
- **Keys.** The registry folder's key exists and is limited to that folder. Checking a
  delivery's answers needs nothing else, because everything it stores is beside the
  delivery. Placing a delivery and building its preview also read the event's reference
  buildings and admin boundaries, so they need a key that reads those and writes nothing.
  The working key is new, and is needed from the event rebuild on: one key, or a few, that
  together can write `bronze`, `silver`, `gold` and `platinum` and cannot write `gold-prod`
  or `platinum-prod`. The maintainer mints both. Until a key exists, the part that needs it
  is run by hand from a laptop, as every pipeline is today. The account-wide write key is
  never given to this workflow.
- **Logs and the files passed between jobs are public,** because the repository is. Logs
  and the work list hold delivery numbers, HDX ids, the provider's answers and states: never a
  name, an address, an organisation, a reading or a file's rows. So anyone can see that
  some delivery of a given HDX file is being processed and what was answered about it, and
  nobody can see who submitted it. What the read job hands to the write job (the file, its
  reading and its normalised table) can be fetched by any signed-in GitHub user while
  GitHub keeps it, so it is kept for the shortest time GitHub allows. That is accepted while
  every delivery is treated as open: the files are public on HDX already. Locking these
  files is the first thing to add if a licence gate is built.
- **Tools.** Building tiles needs `tippecanoe` and `portolan`, which today are installed by
  hand on a laptop and declared nowhere. The workflow pins both.

No workflow runs pipeline code in this repository today. This is the first.

## States and failures

What the provider sees on the organisation page, and the reviewer in the queue:

| State | Meaning |
|---|---|
| Received (submitted at …) | The delivery is saved and the job has not taken it yet |
| Processing: checking your answers | The job has taken it and is reading the file |
| Could not be read: … | The reader refused the file, with the reason |
| Processing: placing it on the building map | The answers fit the file and the specification is saved |
| Preview ready | Processed. Waiting for review. An email says so |
| Could not be processed: … | An answer does not fit the file, or the generic step stopped, with the reason. The row links to the form with the answers filled in, and an email says so |
| Something failed on our side | An error of ours. It is never worded as a fault in the file |
| The file on HDX changed | Only when a file is fetched a second time: the checksum no longer matches the one that was read. The delivery is read again from the start |
| Accepted, on the development viewer | The event was rebuilt with it |
| Accepted, waiting for the next rebuild | Accepted, and the rebuild has not run yet |
| Returned: … | The reviewer's note |

Rules:

- A failure is a state with a reason, written by the job beside the delivery. A delivery in
  a failed state shows no numbers anywhere.
- "Not finished" and "failed" never look the same. A waiting state shows since when. When a
  wait passes a set length the page says it is taking longer than usual, and the workflow's
  failed run is what the maintainer sees.
- Reasons are specific: not an upload stored by HDX; larger than the size cap; a picture; no
  shapes; the damage column is no longer in the file; fewer than 95% of the ids match the
  event's buildings; no reference building within 20 m of any point.

## How it is tested

- **The reader**, on small files that the tests make themselves, one per kind and one per
  ambiguity listed under "Evidence for this split". No provider's file goes into the
  repository. A separate, optional test reads pinned public HDX files over the network.
- **The generic step against the adapters.** It runs on the stored copies of the Venezuela
  files that the adapters read, with specifications that state what each adapter assumes.
  Damaged and analysed buildings per admin unit are compared with today's gold. Every
  difference is traced to a named cause, or it is a bug. One difference is expected:
  Microsoft in Venezuela was placed by overlap, and the generic rule places by containment.
- **End to end on the rehearsal event.** A test organisation submits a link and its
  answers; the preview appears; a reviewer accepts; the development viewer shows it. One
  delivery with a wrong answer comes back with the reason and is corrected. An organisation
  with a data contract submits with its form filled in. A second delivery adds to the event. The version scenarios of the
  [versions design](2026-12-08-delivery-versions-design.md) are replayed. A reset empties the event.

## Build order

Each slice ends with something to look at.

1. **The reader and the specification,** as a library with a command line. Run by hand on
   HDX links. Done when its facts for the 28 inspected files match `report.json`, and the
   two files of grid cells are recognised as cells.
2. **The generic step** for building polygons, points and ids, run by hand, with the
   comparison against the adapters.
3. **The event build and the viewer's names from data.** The rehearsal event shows accepted
   deliveries on the development viewer.
4. **The provider pages, then the job.** The pages came first (pull requests 214 and 215):
   the short form in place of the long one, the organisation page, the data contract. The
   job follows in parts, each of which ends with something a provider sees:
   a. checking a delivery's answers against its file, which needs only the folder's key;
   b. placing a delivery and the preview page;
   c. the email per outcome;
   d. the schedule, whose real delay is measured here.
   The sign-up page cut to name, organisation and email is still to do.
5. **Rasters, then areas and grid cells, then amounts.**

Slices 1 to 3 are run by hand, as every pipeline is today, on a machine that holds storage
keys. That is short of the split the job enforces, so hand runs open only files that were
opened before: the 28 inspected ones and the stored copies the adapters read. The command
line starts the reading in a separate process with an empty environment all the same. The
first file from a new provider is opened by the job's key-less part, never by hand.

## Calls I made

Each is a default that can be overturned in review.

- **The job starts on a schedule,** not from the site. It follows from "later, not
  instantly" and it adds no key to the site.
- **Slice 4 adds to the provider API as it is, in Node.** ADR-0044 says to move the API to
  Python before adding features, because every addition makes the port larger. This adds
  about four routes. For the proof of concept I would accept that, and the port stays
  issue #188.
- **Polygons without ids are placed by containment,** the Colombia rule, not by overlap, the
  Venezuela rule. Overlap can count a neighbour that shares a wall. The comparison in slice
  2 shows what the choice does to the numbers.
- **Damage is damaged, not damaged or not assessed.** No grades in the first version.
- **A source is an organisation's line of deliveries,** named after the organisation. How
  deliveries of one line relate is in the [versions design](2026-12-08-delivery-versions-design.md), added the same day.
- **The preview lives beside the delivery records and is served through the provider
  site.** That needs no new key in the site, and nothing public can read it.
- **The provider registry's approval model is not a precondition for slices 1 to 3.** A job
  with no key reads public files from HDX, so an unapproved provider's link can waste a few
  job minutes and nothing else. It is a precondition for real providers.
- **The reader is not required to run on Python 3.11.** That was needed only for reading
  inside the site, which is parked.
- **The submission page checks the link against HDX's public record at once.** It is the one
  instant answer that involves no server of ours and opens no file.
- **What one job hands to the next is not locked.** With every delivery treated as open
  there is nothing to protect, and a lock would mean one more key to keep.
- **The work list is public.** It shows HDX ids and the provider's answers under numbers that
  name nobody. Hiding it too would put a secret in the job that opens provider files.
- **When rows disagree about one building, damaged wins.**

A reviewer then read the draft as the person who would build it. These answers are mine
too:

- **The provider's file is kept,** stored unopened: beside the delivery until accept, in
  `bronze` after. The submission page says so.
- **A row marked not assessed takes its building out of the analysed set,** also when an
  area file was given.
- **Ids that do not match fall back to shapes when there are shapes,** and the preview says
  so. It is a different valid method, stated where the provider and the reviewer see it.
- **One Overture release per event.** The rehearsal event uses a copy of Venezuela's set.
- **No "native data" view for these events in the first version.**

## Out of scope

Everything under Non-goals. Also: any licence gate (decided 2026-12-08: not now).

## Left to the builder

The exact shape of the reading and of the stored records; the layout of the preview area;
the rule thresholds beyond the ones named here (20 m, 95%, 25%); the size cap; the palette;
how the preview page draws its map; how long a wait is before the page calls it long; how
many deliveries one organisation may have waiting to be read; the test files; the names of
modules and commands.

## Decision records

- [ADR-0049](../../decisions/0049-provider-files-read-by-a-job-not-in-the-site.md),
  accepted: a job reads provider files and the provider confirms on a later visit; reading
  inside the provider site is parked, with what was measured. Its note of 2026-12-10 says
  what ADR-0051 changes.
- ADR-0051, proposed, on pull request 214: the provider form is a link and four typed
  answers; the link-then-confirm route is parked.
- ADR-0052, proposed, on pull request 215: a data contract is optional, one per
  organisation, and recorded by staff.
- ADR-0054, proposed: the organisation's members save its data contract. It supersedes
  "recorded by staff" in ADR-0052.
- To write when this design is approved: the specification and the generic step replace
  one adapter per source for new events (supersedes that part of ADR-0001), and gold is
  kept per delivery and joined per event (the split ADR-0014 proposed).
