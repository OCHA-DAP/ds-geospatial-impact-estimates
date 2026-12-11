---
status: "accepted"
date: 2026-12-09
deciders: Zack Arno
---

# A specification and one generic step replace per-provider adapters for new events

## Context and Problem Statement

The two events processed so far, Venezuela and Colombia, each have a hand-built pipeline: an
adapter per source turns that provider's file into building flags, and a common model joins them
into gold. A new event needs new code for every provider, written while the event is live, and
the common model stops unless every expected source is present (docs/platform-status.md). The
provider site already collects deliveries as links to files on HDX (ADR-0043 to ADR-0048).

How does a delivery reach gold for a new event without code written for its provider?

## Considered Options

1. An adapter per provider, as today, written when a provider first delivers.
2. Ask providers to convert their files to one fixed schema before they deliver.
3. A **specification** per delivery, built from what code reads in the file and what the
   provider confirms, processed by one **generic step** for every provider.

## Decision Outcome

Option 3, as designed in docs/superpowers/specs/2026-12-08-automatic-processing-design.md
(approved 2026-12-08) and built in build steps 1 and 2.

* The reader (`gie.delivery.reading`) states what a file holds and proposes the answers; the
  provider confirms or changes them; `gie.delivery.specification` turns them into the
  specification and refuses any answer that does not fit the file.
* The generic step normalises the file by its specification in a process that holds no key,
  places the rows on the event's Overture reference buildings by three fixed rules (ids at 95%,
  the building holding a polygon's inside point, the nearest building within 20 m of a point),
  and computes the facts per H3 cell and admin unit in gold's shape (`gie.delivery.normalise`,
  `place`, `units`).
* When several rows land on one building, damaged wins over not damaged, and either wins over
  not assessed. The design says a building matched by a not-assessed row is never in the
  analysed set; where the rows on a building disagree, the winning row decides, so only a
  building whose rows are all not assessed is left out of the analysed set, even inside the
  area file.
* Option 1 is what made every new event slow, and it puts new code for an untrusted file in the
  pipeline during a response.
* Option 2 moves the same work to the providers, at the worst moment, and loses what they cannot
  express in our schema. The 28 files from 7 providers inspected on 2026-12-07 come in their own
  formats, and several needed the provider to say what a value means.

### Consequences

* Good: a new event needs no code per provider; the rules are written once, in tested
  functions, where today they are SQL inside two pipelines with no tests.
* Good: what a provider's file means is stated by the provider and recorded beside the
  delivery, not inferred in code.
* Bad: polygons are placed by the building that holds their inside point, where Venezuela's
  Microsoft adapter counts every building a polygon touches (ADR-0030 measured that overlap
  flags about 16% more buildings). Numbers for a source processed both ways differ by that rule.
* Neutral: the two existing events keep their adapters and their gold; the generic step is for
  new events and the rehearsal.

### Confirmation

Build step 2 compared the generic step with today's adapters on the stored Venezuela files, unit
by unit (`pipelines/compare_generic_with_adapters.py`), on 2026-12-09. The differences expected
were written down before the run. The result, by rule:

* **Units.** The number of buildings equals gold in every H3 cell and every admin unit: the
  generic step puts each reference building in the units gold does.
* **Polygons by their inside point, the area by centroid, every row damaged:** IMPACT equals
  gold in every unit and every metric.
* **Points snapped within 20 m:** HOT (no analysed set) and DISHA (points from a table) equal gold
  everywhere. Today's snap measures 20 m in degrees and the generic step in metres; on these files
  that changed nothing.
* **Ids joined when at least 95% match:** OSU equals gold everywhere.
* **The rows as the analysed set:** UH equals gold wherever UH classified a building. Elsewhere
  today's gold has no value for UH's damaged buildings where the generic step has 0, because
  today's common model takes UH's flag from a join that is empty for buildings UH never
  classified. That is a quirk of today's gold, left as it is.
* **Polygons by overlap:** Microsoft's analysed buildings equal gold, and its damaged buildings
  are 8,287 against gold's 9,636 (16% more by overlap, as ADR-0030 found). Switching Microsoft
  back to today's overlap rule, in the comparison alone, reproduces gold in every unit.
* **Not compared:** Copernicus EMS (several files, blocks, and an analysed area built from three
  layers), LIST (a raster made of two files) and the debris estimate (amounts), which come with
  later build steps.

The comparison was run again after the fixes from the review of the whole branch, on the same
day, with the same result for every source. `delivery.py process`, run by hand on OSU's stored
delivery, wrote the same buildings and summary as the comparison, and facts equal to gold in all
115,953 units.

The specifications of the comparison are kept outside the repository, beside the inspection of
2026-12-07, because they hold our reading of each provider's file.
