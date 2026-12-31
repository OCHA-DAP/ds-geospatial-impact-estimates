---
status: "proposed"
date: 2026-12-31
deciders: Zack Arno
---

# A file's layers are listed ahead of time, into one record that any reader can write

## Context and Problem Statement

Providers package the same two things differently: the damage and the area that was analysed
come as two files, as two layers of one GeoPackage, or as members of one zip. Guessing which is
which from names or shapes is not reliable. The provider should see every layer of their files
and pick (decider, 2026-12-30).

That needs the layers listed before the provider submits. ADR-0051 parked exactly this, "choices
from the file", and ADR-0049 put the reading in a scheduled job on the grounds that a wait of a
few minutes was acceptable for a check that runs after submission. For a step where a person
sits waiting to pick a layer, a wait of minutes is not acceptable (decider, 2026-12-31).

Where is a file's list of layers made, and how does the site get it without waiting?

## Decision Drivers

* No wait at the layer choice for a file that has been on HDX for a while, and a short one for
  a file published minutes ago.
* A file from outside is opened only where no key sits beside it (ADR-0049).
* No new key in the provider site unless it buys something needed.
* How a listing is produced must be replaceable without changing the site or its pages.

## Considered Options

1. A scheduled job lists the files of our provider organisations ahead of time.
2. The site starts a GitHub job when a provider asks.
3. A reader app of its own, called by the site when a provider asks: an App Service web app
   with no settings, no identity and no route into the private network.
4. The provider's browser lists the layers.
5. The site's own API reads the file (ADR-0049's option 3).

## Decision Outcome

Proposed: one record per HDX file, `_listings/<HDX file id>.json` in the registry folder, is the
only thing the site reads about a file's layers. Whatever produces a listing writes that record.

Option 1 is the first producer and is built with this record: `gie.delivery.listing` makes a
listing, and `gie.delivery.listing_job` asks HDX's public search which datasets each listed
organisation holds in the countries of the events that take deliveries, keeps a copy of the
answer in `_hdx_datasets/<organisation>.json`, and lists the files that have no listing or that
changed on HDX. Only a dataset in an open event's country, dated from the day the event began
to a year after, has its files read (decider, 2026-12-31: filter by country and year before
downloading anything). A file somebody asks for by its link is read whatever its dataset.

A file published minutes ago needs a second producer that works on request. That is option 3,
the reader app, tried and measured below. Option 2 is the fallback and is not built. Options 4
and 5 are not built. The site names its on-request producer in one setting, `LAYER_READER`
(`app` or `job`), and a missing or unknown value is an error, never a silent "none". With `job`
the site leaves a note in the file's record and the scheduled job reads the file on its next
run.

The reader app holds no key to the registry folder, so the site's API stores what it returns.
It checks the listing first, in its own language, by the same rules as the job's check; both
checks run one shared list of cases (`tests/fixtures/listing_cases.json`), so a rule changed on
one side fails a test on the other. It also checks that the listing is of the file it asked
for, and it only ever asks for a file that is in our copy of the signed-in organisation's own
datasets.

The provider meets this on one page, "Add data from HDX": their organisation's datasets for the
open events, then every layer of the chosen dataset with a choice of damage and analysed area.
The page asks for the listings as soon as the datasets are shown, so most are read before one
is needed. The choices go into the existing form (ADR-0051) as the two links it already takes,
and the form offers the chosen file's own columns and values.

A file that holds several layers can be a delivery (decider, 2026-12-31: providers do bundle the
analysis and the area in one GeoPackage). The page tells the form which layer was picked, by
its name and, in a zip, by the member it is in; the answers carry it; the job tells the reader;
and the reading, the specification and the rows are of that layer. The area can be another
layer of the delivery's own file, and never the damage layer itself. With no pick, a file of
several layers is refused as before: nothing is guessed from which layer comes first.

The check of a delivery changes in one way. It used to consider as the analysed area only the
files beside the product whose names look like an area ("mask", "aoi", "extent"), so a provider
who named any other file was refused after submitting. It now reads the file the provider named
first, whatever it is called, and checks it as before: a file of the same dataset that holds a
few large areas and covers the product. Going by names stays for when nobody said.

### Consequences

* Good, because for a file HDX already lists the layers are there when the provider arrives.
* Good, because the scheduled job adds no key anywhere: it uses the registry folder's key in
  the two parts that open no file, as the delivery job does.
* Good, because the copy of what HDX lists is also what a page needs to show an organisation
  its datasets for the open events, and the site still asks HDX nothing.
* Bad, because the copy holds nothing outside the countries of open events: with no open event
  it is empty, and it says what it was asked for so that empty is not mistaken for failed.
* Bad, because a file published minutes ago waits for the next scheduled run until an
  on-request producer exists. GitHub's shortest schedule is 5 minutes and can start late.
* Bad, because a listing reads every row of every layer, as the check of a delivery does. That
  is right for a job and heavy for a small shared app (see the sizes below).
* Bad, because the job's work list is public (this repository is) and holds links to the
  datasets it reads. HDX shows who published each, so which organisations we read files for can
  be worked out from it.
* Bad, because every listing is one more record in the registry folder, and the site's own
  listing of that folder reads one page and stops with an error beyond it (5,000 records).

The check of a delivery reads the layers the provider picked (below). A file of several layers
that comes with no pick is still refused.

## Pros and Cons of the Options

### 2. The site starts a GitHub job

* Good, because the file is opened where no key is, with nothing new to host.
* Bad, because a GitHub token is scoped to a repository and a permission, never to one
  workflow. Every workflow of this repository can be started by hand, deploys included, so the
  job would have to live in a repository of its own for the token to start nothing else.
* Bad, because the wait is three jobs on three machines: an estimate of half a minute to a
  minute, not measured.

### 3. A reader app of its own

* Good, because it answers in seconds: 4 to 9 measured (below), about 3 of them spent loading
  the libraries in a new process for each file.
* Good, because it holds no key of ours but the one its callers send. The host puts two keys of
  its own, for the app's sign-in feature, in every app's environment.
* Bad, because that one key is a new key in the site's settings, which are copied to every
  preview. Whoever has it can keep the reader busy and press on the memory of a shared plan.
* Bad, because the reader runs as the same user as the app that starts it, so a crafted file
  that took the reader over could read the app's environment: its call key and the host's two
  (ADR-0049 found the same inside the site's API). Nothing else is there to take.
* Bad, because the app returns a listing and stores nothing: it has no key to the registry
  folder. What stores it, and where the listing's shape is checked on that route, is not
  decided. The site's API is Node and the check is Python.
* Bad, because it is one more thing to deploy, and on a shared plan a large file competes with
  the plan's other apps for memory. It needs a size limit, and files over it wait for the job.

### 4. The provider's browser

* Good, because no server of ours opens the file at this step.
* Bad, because HDX's file store refuses a request without the temporary address HDX's download
  page hands out, and that page answers only HDX's own pages (checked 2026-12-30). So it needs
  a change at HDX, or our API asking HDX for the address.
* Bad, because it is a second reader in a second language, free to disagree with the job.

### 5. The site's own API

Unchanged from ADR-0049: the API is Node, the libraries exceed the package limit, and the file
would be opened beside the site's settings.

## More Information

Amends ADR-0051: its parked option, choices from the file, is taken up. Its rule that the
site's API opens no file and asks HDX nothing still holds: the job asks HDX and opens the
files, and the API reads the records the job leaves. Adds to ADR-0049: option 3 here is a place
to read that record did not weigh.

A layer is told apart by three things together: the HDX file, the member of a zip it sits in
(none for a file that is not a zip), and its name. Two members of one zip can hold layers of
the same name.

Measured on 2026-12-31, on a laptop: listing a typical delivery (a 2.6 MB GeoPackage, one layer
of 10,392 buildings) took 3.9 seconds, and the listing is under 2,000 bytes as JSON. HDX's
search answered in 0.6 seconds for an organisation with 22 datasets and 54 files. 50 of those
files can be listed; together they are 1.3 GB and the largest is 325 MB. With the filter by
country and time and the one event open that day, 10 files are read: 25 MB together, the
largest 7.6 MB.

Option 3 was tried the same day (`reader-app/`), on an empty web app of the team's Basic plan,
which it shares with five other apps (2 cores, 3.5 GB, about 1 GB free). It reads one file at a
time, refuses a file over 50 MB and stops a reader after 60 seconds. The ten files above each
came back in 4 to 7 seconds, a file of 381 bytes included. The typical file asked for four times
in a row took 6 to 9 seconds, and the first request after a start 16. The most memory any reader
held over the whole test was 214 MB. Loading the libraries alone took 3.2 seconds. A first
version that started Python twice per file took 10 to 18 seconds. A GeoPackage near the limit
was not tried there: about 450 MB is a guess from the files read, not a measurement. The plan's
memory in use rose from 73% to about 79% over the deploys and the test, and the app was stopped
afterwards. On the first deploy the isolated reader could not find its libraries; on the next
it could, and why is not known. The app refuses to read when it cannot start the reader
isolated, and has a second way to start it that has only been run in a test.

Not decided here: whether an organisation's last pick is kept
with its data contract (ADR-0054); where the reader app runs for good (the try-out is on an
empty app of a shared plan).

How often the job runs follows the event registry (decider, 2026-12-31). While no event is
`active` it runs once a day: there is little to find, and a file a provider needs sooner is read
on request. When an event is made `active` it runs every 10 minutes, and goes back to once a day
when the last active event closes. The schedule is one line in the workflow, changed by hand in
the change that opens or closes the event. A test of the site (`listing-schedule.test.js`), which
runs whenever `events.yaml` changes, fails until the two agree.
