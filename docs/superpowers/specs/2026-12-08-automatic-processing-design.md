# Damage Analysis Platform: from a provider's link to the viewer, with no code per provider

**Date:** 2026-12-08
**Status:** draft for approval. Nothing is built from it yet.
**Driver:** issue #187. The provider side works up to an accepted delivery: register, sign
in, submit, review. Nothing processes a delivery. The Venezuela pipeline is hand-written
modules for nine fixed sources, and it cannot fill an event one source at a time. This
document designs what replaces it for new deliveries. A delivery is described by a short
**specification** that code proposes and the provider confirms, and one generic step turns
any such delivery into what the viewer shows.

Builds on the [provider registry design](2026-11-27-provider-registry-design.md) (approval
model, delivery states) and on ADR-0044, ADR-0047 and ADR-0048. Companion decision:
[ADR-0049](../../decisions/0049-provider-files-read-by-a-job-not-in-the-site.md).

## One decision needed

**May an accepted delivery whose licence is not open be shown on the development viewer?**

The development viewer's address is not advertised, but anyone who has it can open it, and
its data can be downloaded without signing in. So "on the development viewer" is short of
published and is still reachable by anyone. For an open licence that is no issue. For a
licence that restricts display, it could breach the provider's terms, and it cannot be
undone.

- **A. As agreed on 2026-12-07:** accept shows every delivery on the development viewer, and
  the licence is checked at the publish step only.
- **B. A hold at accept (written in below as the default):** when HDX states an open
  licence, accept works as in A. For any other licence, the review page shows the licence
  text and the reviewer has to confirm that it allows the development viewer. Without that,
  the delivery is accepted and stays at the preview.

B costs one tick on the review page.

## Intent

When a provider submits a delivery, the platform processes it with no one writing code for
that provider. The provider gives one link to a file on HDX. A job reads the file and the
HDX record, fills in everything it can, and the provider confirms the few things only they
know, above all what "damaged" means in their file. The delivery is then placed on the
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
| What code fills in, the provider confirms. Nothing guessed goes into a number unconfirmed. The delivery is one typed link plus at most five confirmations. | 2026-12-07 |
| Files come from HDX only. Providers who are not there yet get help to publish there. | 2026-12-07 |
| No file uploads, ever: links only. | 2026-11-20 |
| No new emails. The page shows what was found and the provider confirms there. | 2026-12-08 |
| For the proof of concept the file is read by a job, and the provider sees the result later, not while filling in the form. Reading inside the provider site is parked (ADR-0049). | 2026-12-08 |
| Providers are approved before they can submit, as the provider registry design sets out (its decision 3). Designed, not built, and not part of this document. | 2026-11-27, restated 2026-12-08 |

## Goals

1. A delivery from a provider nobody has written code for reaches the preview with no code
   change.
2. The provider types one link, comes back once, and confirms at most five things.
3. Every number on a viewer rests on facts read from the file and answers the provider
   confirmed. Nothing rests on a guess.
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
- Notifications.

## Anti-goals

The work has failed, even if it runs, when any of these is true:

- A number on a viewer rests on a guess nobody confirmed.
- An automatic job can write the published folders, so a delivery could reach the public
  without the publish step.
- Before a reviewer accepts a delivery, anything from it (its rows, its reading, its
  preview) can be fetched by anyone other than its provider and the reviewers.
- A delivery whose licence restricts display reaches the development viewer without a
  reviewer having confirmed that the licence allows it.
- A person's name or address appears in a public log, a run input or a file a job writes.
- A job that holds a storage key opens a provider's file with a geospatial library.
- A failed or unfinished step looks like "no damage found".

## What the provider does

Two short visits. The numbers in this sketch are invented.

```
1. Submit a delivery
   Link to your file on HDX  [ https://data.humdata.org/dataset/…/resource/…  ]  [ Submit ]

   -> Received. We are reading your file, which takes a few minutes.
      This page updates by itself. Your organisation page shows it too.

2. Your organisation page
   Delivery                        State
   building_predictions.gpkg       Needs your confirmation     [ Open ]
   damage_points.geojson           Reading (submitted 14:02)
   footprints_v2.gpkg              Preview ready               [ Open ]
   summary_by_district.csv         Could not be read: totals per district, no shapes

3. Confirm (one page)
   What we found   GeoPackage, 10,400 building polygons, published on HDX by <organisation>, CC BY
   Event           [ Venezuela earthquake      v ]   the file lies inside it
   Damage is in    [ damaged                   v ]   the only column that fits
   Counts as damaged
                   value   rows
                   1       1,300    (o) damaged  ( ) not damaged  ( ) not assessed
                   0       9,100    ( ) damaged  (o) not damaged  ( ) not assessed
   What was analysed
                   (o) the area in valid_area_mask.geojson, found beside your file
                   ( ) every row is a building that was assessed
                   ( ) not stated
   [ Confirm ]

   -> Confirmed. We are placing your delivery on the map. The preview will appear here.

4. Preview (you and the reviewers only)
   a map of the delivery, "1,300 damaged of 10,150 analysed buildings", and what you confirmed
```

Between the visits nothing reminds the provider: there is no email. The organisation page
is where they see that a delivery needs them.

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
  carries the list of events that take deliveries, read from the event registry, so the
  confirmation page keeps no copy of that list.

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
why the provider confirms.

The record of that inspection is kept out of this public repository on purpose. It is in
the maintainer's clone, in the main checkout and not in worktrees, at
`docs/provider-sign-in/file-inspection-2026-12-07/` (excluded from git): `downloads.tsv`
lists the 28 files with their HDX ids, `report.json` holds what was found for each, and
`interrogate.py` is the throwaway code. The two files it got wrong hold hexagonal grid
cells, which a size rule took for building footprints.

## What the provider confirms

At most five things. Which ones appear depends on the kind of file.

| # | Confirmation | When it appears | What the page proposes |
|---|---|---|---|
| 1 | The event | Always | The event whose box the file overlaps, when there is exactly one |
| 2 | Where damage is | Files with columns | The one column that fits, or a choice; or "every row is a damaged building" when none fits |
| 3 | What counts as damaged | Always | Flag or classes: the values with their counts, each marked damaged, not damaged or not assessed. Score: a threshold and its direction |
| 4 | What was analysed | Always | The area file found beside the product; or "every row is a building that was assessed"; or "not stated" |
| 5 | Does this replace an earlier delivery | Only when the organisation already has one for the event | The most recent one |

For a raster, confirmations 2 and 3 become: which band, which pixel values or threshold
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
  replaces     an earlier delivery's id, or nothing
```

Rules:

- The site builds it from the provider's answers and checks every answer against the stored
  reading: the column exists, the values are among the column's values, the event takes
  deliveries. A specification that does not fit its reading is refused when submitted.
- It holds no person's name or address. Who submitted it stays in the registry record.
- It is never edited. A correction is a new delivery that replaces the earlier one.
- The generic step trusts nothing in it without checking it against the file again.

## The generic step

A delivery with a specification is processed alone, in three parts.

**1. Normalise.** The file is fetched again and its size and checksum are compared with the
specification. A different file stops here: the delivery returns to "needs your
confirmation" with a new reading, and says the file on HDX changed. Each answer is checked
against the file. The output is one table in a fixed shape: one row per delivered feature
with its shape, its class (damaged, not damaged, not assessed) and its reference-building
id when the file carries one. The area file, when there is one, becomes one table of shapes.
This part opens the provider's file, so it runs in a job that holds no key.

The file itself is kept, as the provider registry design already says ("fetched into
bronze"). HDX lets a file be replaced in place, so without our own copy an accepted
delivery could not be processed again after a rule is fixed or a grade is added. The read
job hands the file on locked, and the write job stores it without opening it: beside the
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

The analysed set follows confirmation 4. An area file: the reference buildings whose centre
lies in the area. The rows themselves: the reference buildings matched by a row marked
damaged or not damaged. Not stated: none. A building matched by a row marked not assessed is
never in the analysed set, whichever of the three was confirmed.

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
  confirmed. The reviewer's queue links to it.
- **Accept** uses the existing review gate. At the job's next run the event is rebuilt from
  every accepted delivery: the per-delivery facts are joined into the event's gold, and
  platinum is built from that. The development viewer reads platinum (ADR-0047).
- **Licence hold at accept** (the decision at the top; B is written in). The development
  viewer's data can be fetched by anyone who has its address. A delivery whose HDX licence
  is not on a short list of open licences joins the rebuild only when the reviewer has
  confirmed, on the review page, that the licence allows the development viewer. Otherwise
  it is accepted and stays at the preview, and its state says so.
- **Return** changes nothing on any viewer.
- **Replace.** When an accepted delivery replaces an earlier one, the rebuild leaves the
  earlier one out.
- **Public.** The publish step is unchanged, and a rehearsal event is never published
  (ADR-0048). One thing has to exist before a real event built this way is published: a
  hold for deliveries whose licence is not open. The publish step has no filter per source
  today. That is recorded here as a dependency and is not designed here.

## The viewer: names and colours from data

Today the viewer learns which sources an event has from a file (`meta/sources.json`), and
takes each source's name, colour and order from tables in its code. A source it does not
know shows under its raw key, in grey. The building points, the extent outlines and the
agreement legend are tied to source names in code, and on the pipeline side the method
cards and the extents raise for a source they do not know.

For an event built by the generic step:

- **A source is one organisation's line of deliveries for an event:** a delivery and the
  ones it replaced. Its name is the organisation's name from the registry. If an
  organisation has two lines in one event, the HDX dataset title is added.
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
| Plan | A key that reads the registry folder | Lists deliveries that need a reading, a processing or an event rebuild. Passes on a work list: a number per delivery that says nothing about it, with HDX ids, checksums and confirmed answers. No name, no address, no organisation |
| Read | No key | Runs the reader for new deliveries, and normalises confirmed ones. Hands its results on as files, locked with a public key |
| Write | The registry folder's key and a working key | Stores readings and results beside the deliveries. Places, builds previews, rebuilds events with newly accepted deliveries |

- **The wait.** The provider's wait for a reading is the time to the next scheduled run,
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
- **Keys.** The registry folder's key exists and is limited to that folder. The working key
  is new: one key, or a few, that together can write `bronze`, `silver`, `gold` and
  `platinum` and cannot write `gold-prod` or `platinum-prod`. The maintainer mints it. Until
  it exists, the write part is run by hand from a laptop, as every pipeline is today, and
  nothing runs unattended. The account-wide write key is never given to this workflow.
- **Logs and the files passed between jobs are public,** because the repository is. Logs
  and the work list hold delivery numbers, HDX ids, confirmed answers and states: never a
  name, an address, an organisation, a reading or a file's rows. So anyone can see that
  some delivery of a given HDX file is being processed and what was confirmed about it, and
  nobody can see who submitted it. What the read job hands to the write job (readings and
  normalised tables) is locked with a public key kept in the repository, and only the write
  job holds the private key. The read job still holds no secret. A provider's licence may
  not allow copies, so no readable copy of the rows is left where the public can fetch it.
- **Tools.** Building tiles needs `tippecanoe` and `portolan`, which today are installed by
  hand on a laptop and declared nowhere. The workflow pins both.

No workflow runs pipeline code in this repository today. This is the first.

## States and failures

What the provider sees on the organisation page, and the reviewer in the queue:

| State | Meaning |
|---|---|
| Reading (submitted at …) | The link is saved and the job has not read it yet |
| Needs your confirmation | The reading is there |
| Could not be read: … | The reader refused, with the reason |
| Processing (confirmed at …) | The specification is saved and the job has not processed it yet |
| Preview ready | Processed. Waiting for review |
| Could not be processed: … | The generic step stopped, with the reason |
| The file on HDX changed | The checksum no longer matches. A new reading is waiting for confirmation |
| Accepted, on the development viewer | The event was rebuilt with it |
| Accepted, waiting for the next rebuild | Accepted, and the rebuild has not run yet |
| Accepted, held at the preview: licence | Accepted. The licence is not open and no reviewer has confirmed it allows the development viewer |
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
- **End to end on the rehearsal event.** A test organisation submits a link; the reading
  appears; it confirms; the preview appears; a reviewer accepts; the development viewer
  shows it. A second delivery adds to the event. A replacing delivery swaps the first. A
  reset empties the event.

## Build order

Each slice ends with something to look at.

1. **The reader and the specification,** as a library with a command line. Run by hand on
   HDX links. Done when its facts for the 28 inspected files match `report.json`, and the
   two files of grid cells are recognised as cells.
2. **The generic step** for building polygons, points and ids, run by hand, with the
   comparison against the adapters.
3. **The event build and the viewer's names from data.** The rehearsal event shows accepted
   deliveries on the development viewer.
4. **The job on a schedule, and the provider pages:** the one-link submission in place of
   today's long form, the states on the organisation page, the confirmation page, the
   preview page, and the sign-up page cut to name, organisation and email. The schedule's
   real delay is measured here.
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
- **A source is an organisation's line of deliveries,** named after the organisation.
- **The preview lives beside the delivery records and is served through the provider
  site.** That needs no new key in the site, and nothing public can read it.
- **The provider registry's approval model is not a precondition for slices 1 to 3.** A job
  with no key reads public files from HDX, so an unapproved provider's link can waste a few
  job minutes and nothing else. It is a precondition for real providers.
- **The reader is not required to run on Python 3.11.** That was needed only for reading
  inside the site, which is parked.
- **The submission page checks the link against HDX's public record at once.** It is the one
  instant answer that involves no server of ours and opens no file.
- **What one job hands to the next is locked with a public key.** The repository is public,
  and some providers' licences do not allow copies.
- **The work list is public.** It shows HDX ids and confirmed answers under numbers that
  name nobody. Hiding it too would put a secret in the job that opens provider files.
- **When rows disagree about one building, damaged wins.**

A reviewer then read the draft as the person who would build it. These answers are mine
too:

- **The provider's file is kept,** stored unopened: beside the delivery until accept, in
  `bronze` after. The submission page says so.
- **A row marked not assessed takes its building out of the analysed set,** also when an
  area file was confirmed.
- **Ids that do not match fall back to shapes when there are shapes,** and the preview says
  so. It is a different valid method, stated where the provider and the reviewer see it.
- **One Overture release per event.** The rehearsal event uses a copy of Venezuela's set.
- **No "native data" view for these events in the first version.**
- **Which licences count as open** is a short list the maintainer keeps beside the event
  registry.

## Out of scope

Everything under Non-goals. Also: the licence hold in the publish step (a dependency, named
above), and telling the provider by email.

## Left to the builder

The exact shape of the reading and of the stored records; the layout of the preview area;
the rule thresholds beyond the ones named here (20 m, 95%, 25%); the size cap; the palette;
how the preview page draws its map; how long a wait is before the page calls it long; how
many deliveries one organisation may have waiting to be read; the test files; the names of
modules and commands.

## Decision records

- [ADR-0049](../../decisions/0049-provider-files-read-by-a-job-not-in-the-site.md),
  accepted: a job reads provider files and the provider confirms on a later visit; reading
  inside the provider site is parked, with what was measured.
- To write when this design is approved: the specification and the generic step replace
  one adapter per source for new events (supersedes that part of ADR-0001), and gold is
  kept per delivery and joined per event (the split ADR-0014 proposed).
