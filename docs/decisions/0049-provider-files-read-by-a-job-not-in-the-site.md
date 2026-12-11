---
status: "accepted"
date: 2026-12-08
deciders: Zack Arno
---

# Provider files are read by a job and confirmed on a later visit; reading inside the provider site is parked

## Context and Problem Statement

The automatic route from a provider's link to the viewer
([design](../superpowers/specs/2026-12-08-automatic-processing-design.md)) has code read the
provider's file, so that the provider confirms a few facts and types none of them. Two
things had to be settled: where that reading runs, and whether the provider sees it while
filling in the form or on a later visit.

Reading inside the provider site would feel instant. It also means the site's API opens a
file that somebody else made, on the machine that holds the site's settings. A throwaway
test on 2026-12-08 (draft pull request #208, never merged) measured both routes with the
same reading code so the choice would rest on numbers.

## Decision Drivers

* The provider's experience comes first, and "a few minutes later" is acceptable for a
  proof of concept.
* Security practice: a file from outside is opened where no key sits beside it.
* No new key and no new kind of entry point in the provider site unless it buys something
  needed.
* A site has one API runtime (Microsoft's documentation). The provider API is Node today,
  so reading inside the site needs the API's move to Python first (ADR-0044).
* Progress: the generic processing step is the larger piece of work, and it needs a job
  whichever way the reading goes.

## Considered Options

1. A job reads the file on a schedule. The provider sees the reading on a later visit.
2. A job reads the file, started by the site. The page waits for it.
3. The provider site's own API reads the file while the provider fills in the form.
4. The provider's browser reads the file.

## Decision Outcome

Chosen option: 1, for the proof of concept. The provider submits a link, a scheduled job
reads the file, and the organisation page shows "needs your confirmation" when the reading
is there. Options 2 and 3 stay open and are not built. This record keeps what was measured,
so that coming back to them does not start from nothing.

What was decided is that jobs do the reading and the provider sees the result later.
Starting the job on a schedule is the design's proposal for how, and it can change to
option 2 without reopening this record.

### Consequences

* Good, because the file is opened in a job that holds no key.
* Good, because the provider site gains no key and no code that parses outside files.
* Good, because one route serves every kind of file, rasters included.
* Good, because nothing waits on the provider API's move to Python.
* Bad, because the provider waits minutes and has to come back. With no email, nothing
  reminds them.
* Bad, because the wait depends on the schedule (GitHub's shortest is every 5 minutes) and
  on how late GitHub starts scheduled runs. This repository's one daily schedule started
  within about a minute and a half of its time on 36 of the last 40 days and 6 to 8 minutes
  late on the other 4, at a quiet hour. The figure for a 5-minute schedule in working hours
  is measured when the job is built.

## Pros and Cons of the Options

### 2. A job started by the site

* Good, because the reading arrives while the provider is still on the page. Measured: the
  typical file's reading was printed 12 to 19 seconds after the run started (timed on 4 of
  the 5 runs).
* Good, because the file is still opened where no key is.
* Bad, because the site needs a GitHub token that can start workflows: a new key to hold
  and to renew.
* Bad, because the hop from the site to GitHub and the page's polling are unmeasured, and
  the site needs a way to fetch the job's result.

### 3. Reading inside the provider site

* Good, because it is the fastest. Measured: 3 to 4 seconds for the typical file once the
  API is running.
* Bad, because the site's API package is limited to 100 MB zipped. The vector and raster
  libraries together are over it, so rasters cannot be read there.
* Bad, because it needs the provider API on Python first, and the reader has to run on
  Python 3.11, the newest the site's built-in API offers, while the pipeline requires 3.13.
* Bad, because a file from outside is opened on the machine that holds the site's settings.
  The test tried one way of walling the reader off, starting it as a different user, and
  that way is not available: the built-in API runs as an ordinary user, not as root. The
  reading process therefore ran as the API's own user, and by the system's permissions it
  could read the API process's environment, which is where the settings are. That was a
  permission check only; no read was attempted. So an empty environment for the reading
  process is not, by itself, a barrier against a crafted file that takes the reader over.
  Other ways of containing it were not tried.
* Bad, because it is a second place for the same reading: vectors in the site, everything
  else in a job.

### 4. Reading in the provider's browser

* Good, because no server of ours opens the file during the form.
* Bad, because a page on our site cannot fetch an HDX file today: HDX's download address
  answers cross-origin requests only for HDX's own pages (header read 2026-12-08). HDX's
  file store itself answers any origin, so this needs either a change on HDX's side or our
  API handing the browser a temporary address.
* Bad, because every format needs a JavaScript reader, and the rules would exist twice:
  JavaScript for the page and Python for the pipeline, free to disagree.

## More Information

### What was measured on 2026-12-08

The same reading code ran inside the provider site's built-in API on a pull request preview
and in a GitHub Actions job. It read three fixed public HDX files, each verified against a
checksum before a library opened it: a 2.4 MB GeoPackage of building polygons (the typical
delivery), a 50.5 MB GeoJSON of 81,437 polygons (the largest file seen so far) and an
18.9 MB zip holding a GeoTIFF. In the site, each reading ran in a separate process with an
empty environment.

The site's built-in API:

| Question | Answer |
|---|---|
| Python | 3.11.18 on Linux, 4 processors, memory limit 2,320 MB |
| May a function start a separate process with an empty environment? | Yes |
| May it start that process as a different user? | No. The API runs as user 1000, not as root |
| Package limit | 100 MB, counted on the zipped package. The deploy log: "The size of the function content was too large. The limit for this Static Web App is 104857600 bytes." |
| geopandas, pyogrio and rasterio together | Refused: 107 MB zipped |
| geopandas and pyogrio | Deployed: 72 MB zipped, 253 MB unpacked |

The waits:

| | Inside the site | In a job |
|---|---|---|
| Typical file, 2.4 MB | 2.9 to 3.7 s per call once the API was running (7 calls) | The reading itself 2.3 to 3.6 s (5 runs) |
| Largest file, 50.5 MB | 5.8 to 6.4 s on four calls and 13.2 s on one, where the download alone took 8.3 s. Peak memory 292 MB | The reading itself 4.4 to 6.2 s (5 runs). Peak memory about 310 MB |
| Raster, 18.9 MB | Not possible | The reading itself 3.0 to 6.5 s (5 runs) |
| Whole run, all three files | | Started 2 to 5 s after the run began, ran 20 to 27 s, 22 to 32 s in all (5 runs) |

The times inside the site are what the caller saw, from a laptop. All calls returned
normally.

A first call after the preview had been idle for 26 minutes, on the typical file, took
7.6 s as the caller saw it. The reading itself took 3.3 s, so about 4 s was the API
starting. That is one sample. A first call straight after a deploy, to a function that
reads nothing, took 4.4 s.

Inside the site about 1.1 s of every call is the libraries loading, because each reading
runs in a new process. In the job, installing Python and the libraries took 1 to 2 s with
or without a cache.

Not measured: the hop from the site to GitHub when the site starts a job (a workflow has to
be on `main` to be started that way), a page polling for the result, and how late a
5-minute schedule starts in working hours. The job runs above were started by a pull request
event and by re-runs.

### A correction to ADR-0044

ADR-0044 and the provider registry design quote 250 MB and 500 MB as the cap that keeps
ocha-stratus out of the site's built-in API. Those figures are the site's storage quotas.
The limit that applies to the API package is the 100 MB above. Their conclusion stands.

### When to come back

* If providers find the wait a problem, take option 2 first: it changes how the job is
  started and nothing else.
* Option 3 needs three things first: the provider API on Python (ADR-0044), a reader that
  runs on Python 3.11, and a way to contain a crafted file. The one way tried, a different
  user, is not available on the built-in API. It would cover vector files only.
* The test code is in pull request #208 (`spike-read/`), closed and never merged.

### Changed on 2026-12-10

The provider no longer confirms on a later visit. They give four answers with the link, in one
sitting, and the job checks those answers against its reading of the file (ADR-0051, on pull
request 214). What this record decides is unchanged: a provider's file is read only by the job,
by a part of it that holds no key, and reading inside the provider site stays parked. The wait
this record accepted is now the wait for the result, not for a page to confirm on.
