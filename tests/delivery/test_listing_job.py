"""The listing job: which HDX files of our provider organisations have no listing yet, and what
each part of the job writes. The registry is a folder, and HDX's search is a stand-in: no
storage, no network. Every organisation and file here is made up."""

import urllib.parse

import pytest

from gie.delivery import hdx, listing, listing_job
from gie.delivery.job import JobError, ReadFailed
from gie.delivery.registry import FolderRegistry

NOW, LATER = "2026-12-31T10:00:00+00:00", "2026-12-31T10:10:00+00:00"
DID = "9a8b7c6d-0000-4000-8000-00000000000a"


def rid(n: int) -> str:
    return f"{n:08x}-0000-4000-8000-000000000000"


def a_file(n, name, size=100, modified="2026-12-01T00:00:00", upload=True):
    return {
        "id": rid(n),
        "name": name,
        "format": name.rsplit(".", 1)[-1].upper(),
        "size": size,
        "last_modified": modified,
        "url_type": "upload" if upload else "api",
        "url": f"{hdx.HDX}/dataset/{DID}/resource/{rid(n)}/download/{name}",
    }


# What the job is told to look for: the countries (as HDX names them) and the day each event
# that takes deliveries began. pipelines/listing_job.py makes this from the event registry.
EVENTS = [{"id": "open-a", "countries": ["ven"], "onset": "2026-06-24"}]


def plan(registry, *, run, now, search, events=None):
    return listing_job.plan(
        registry, run=run, now=now, search=search, events=EVENTS if events is None else events
    )


def a_dataset(
    files,
    owner="sample-lab",
    period="[2026-06-24T00:00:00 TO 2026-06-27T23:59:59]",
    country=("ven", "Venezuela"),
    name="some-dataset",
):
    return {
        "id": DID,
        "name": name,
        "title": "Some title",
        "dataset_date": period,
        "groups": [{"name": country[0], "title": country[1]}],
        "organization": {"name": owner},
        "resources": files,
    }


def link(n: int) -> str:
    return f"{hdx.HDX}/dataset/some-dataset/resource/{rid(n)}"


def a_listing(n, name="buildings.gpkg", refused=None):
    layer = {
        "member": None,
        "name": "buildings",
        "driver": "GPKG",
        "crs": "EPSG:32619",
        "rows": 60,
        "extent": [-67.0, 10.0, -66.9, 10.1],
        "geometry": {"Polygon": 60},
        "kind": "building_polygons",
        "kind_rule": "building-sized polygons (median 62 m2)",
        "shapes": {"missing": 0},
        "columns": [{"name": "damaged", "dtype": "int64"}],
    }
    return {
        "version": 1,
        "file": {"hdx_dataset": DID, "hdx_resource": rid(n), "name": name, "bytes": 100},
        "refused": refused,
        "layers": [] if refused else [layer],
    }


@pytest.fixture
def registry(tmp_path):
    reg = FolderRegistry(tmp_path)
    reg.put("_hdx_organisations.json", {"organisations": ["sample_lab"]})
    reg.put(
        "_organisations/sample_lab.json",
        {"organisation": {"slug": "sample_lab"}, "hdx": {"organisation": "sample-lab"}},
    )
    return reg


def searching(*datasets):
    asked = []

    def search(name, countries):
        asked.append(name)
        search.countries = countries
        return list(datasets)

    search.asked = asked
    return search


def state(registry, n):
    return registry.get(f"_listings/{rid(n)}.json")


def test_plan_takes_the_unread_files_and_keeps_a_copy_of_what_hdx_lists(registry):
    search = searching(a_dataset([a_file(1, "buildings.gpkg"), a_file(2, "aoi.geojson")]))
    worklist = plan(registry, run="r1", now=NOW, search=search)
    assert search.asked == ["sample-lab"]
    # the work list may be published: a number and an HDX link, and nothing about who it is for
    assert worklist == [{"n": 1, "link": link(1)}, {"n": 2, "link": link(2)}]
    assert state(registry, 1)["state"] == "reading" and state(registry, 1)["tries"] == 1
    assert state(registry, 1)["stated"] == {"bytes": 100, "modified": "2026-12-01T00:00:00"}
    copy = registry.get("_hdx_datasets/sample_lab.json")
    assert copy["organisation"] == "sample_lab" and copy["hdx_organisation"] == "sample-lab"
    assert copy["fetched_at"] == NOW
    assert copy["datasets"][0]["name"] == "some-dataset"
    assert [f["name"] for f in copy["datasets"][0]["files"]] == ["buildings.gpkg", "aoi.geojson"]
    assert copy["datasets"][0]["countries"] == ["Venezuela"]
    assert copy["datasets"][0]["events"] == ["open-a"]
    # the copy says what HDX was asked for, so an empty one can be told from a failed one
    assert copy["asked_for"] == EVENTS and search.countries == ["ven"]


def test_only_datasets_of_an_open_events_country_and_time_have_their_files_read(registry):
    """Nothing is downloaded for a dataset that no open event could use. One that HDX returns
    and that fits no event stays in the copy, with no event beside it, so a page can show it
    and say why its layers are not listed."""
    search = searching(
        a_dataset([a_file(1, "this-year.gpkg")]),
        a_dataset(
            [a_file(2, "last-year.gpkg")], period="[2025-03-28T00:00:00 TO 2025-03-28T23:59:59]"
        ),
        a_dataset([a_file(3, "elsewhere.gpkg")], country=("npl", "Nepal")),
        a_dataset([a_file(4, "ongoing.gpkg")], period="[2024-01-01T00:00:00 TO *]"),
        a_dataset([a_file(5, "undated.gpkg")], period="some day"),
    )
    assert plan(registry, run="r1", now=NOW, search=search) == [
        {"n": 1, "link": link(1)},
        {"n": 2, "link": link(4)},
    ]
    datasets = registry.get("_hdx_datasets/sample_lab.json")["datasets"]
    assert [d["events"] for d in datasets] == [["open-a"], [], [], ["open-a"], []]


def test_a_dataset_fits_an_event_from_the_day_it_began_to_a_year_after():
    """Not by the calendar year: imagery of a late-December event is dated in January."""
    event = [{"id": "e", "countries": ["ven"], "onset": "2026-12-28"}]

    def fits(period):
        dataset = {"period": period, "country_codes": ["ven"]}
        return listing_job._fits(dataset, event) == ["e"]

    assert fits("[2027-01-03T00:00:00 TO 2027-01-03T23:59:59]")  # the next calendar year
    assert fits("[2026-12-28T00:00:00 TO 2026-12-28T23:59:59]")  # the day it began
    assert fits("[2026-12-01T00:00:00 TO 2026-12-31T23:59:59]")  # a period that began earlier
    assert fits("[2020-01-01T00:00:00 TO *]")  # no end
    assert not fits("[2026-12-01T00:00:00 TO 2026-12-27T23:59:59]")  # over before it began
    assert not fits("[2028-01-15T00:00:00 TO 2028-01-15T23:59:59]")  # more than a year after
    assert not fits("some day") and not fits(None)


def test_with_no_open_event_hdx_is_not_asked_and_the_copy_says_so(registry):
    def never(name, countries):
        raise AssertionError("no event takes deliveries, so there is nothing to ask HDX for")

    assert plan(registry, run="r1", now=NOW, search=never, events=[]) == []
    copy = registry.get("_hdx_datasets/sample_lab.json")
    assert copy["asked_for"] == [] and copy["datasets"] == [] and copy["fetched_at"] == NOW


def test_a_file_somebody_asked_for_is_read_whatever_its_country_or_year(registry):
    registry.put(
        f"_listings/{rid(9)}.json",
        {"resource": rid(9), "link": link(9), "state": "wanted", "tries": 0, "stated": None},
    )
    search = searching(a_dataset([a_file(9, "elsewhere.gpkg")], country=("npl", "Nepal")))
    assert plan(registry, run="r1", now=NOW, search=search) == [{"n": 1, "link": link(9)}]


def test_a_file_that_is_listed_and_unchanged_is_left_alone_and_a_changed_one_is_read_again(
    registry,
):
    first = searching(a_dataset([a_file(1, "buildings.gpkg")]))
    plan(registry, run="r1", now=NOW, search=first)
    listing_job.record(
        registry, run="r1", results={1: {"outcome": "listed", "listing": a_listing(1)}}, now=NOW
    )
    assert state(registry, 1)["state"] == "done"
    assert plan(registry, run="r2", now=LATER, search=first) == []
    assert state(registry, 1)["listing"]["layers"][0]["name"] == "buildings"

    changed = searching(a_dataset([a_file(1, "buildings.gpkg", size=250, modified="2026-12-31")]))
    assert plan(registry, run="r3", now=LATER, search=changed) == [{"n": 1, "link": link(1)}]
    # the listing of the file as it was is not shown as the listing of the file as it is
    assert state(registry, 1)["state"] == "reading" and state(registry, 1)["listing"] is None


def test_files_that_cannot_be_listed_are_kept_in_the_copy_and_never_taken(registry):
    search = searching(
        a_dataset(
            [
                a_file(1, "picture.jpg"),
                a_file(2, "elsewhere.gpkg", upload=False),
                a_file(3, "huge.gpkg", size=hdx.MAX_BYTES + 1),
                a_file(4, "delivery.zip"),
            ]
        )
    )
    assert plan(registry, run="r1", now=NOW, search=search) == [{"n": 1, "link": link(4)}]
    files = registry.get("_hdx_datasets/sample_lab.json")["datasets"][0]["files"]
    names = ["picture.jpg", "elsewhere.gpkg", "huge.gpkg", "delivery.zip"]
    assert [f["name"] for f in files] == names
    assert [f["stored_by_hdx"] for f in files] == [True, False, True, True]


def test_a_file_somebody_asked_for_is_taken_first_even_when_no_organisation_lists_it(registry):
    registry.put(
        f"_listings/{rid(9)}.json",
        {
            "resource": rid(9),
            "link": link(9),
            "state": "wanted",
            "at": NOW,
            "run": None,
            "tries": 0,
            "stated": None,
            "listing": None,
            "reason": None,
        },
    )
    search = searching(a_dataset([a_file(1, "buildings.gpkg")]))
    worklist = plan(registry, run="r1", now=NOW, search=search)
    assert [item["link"] for item in worklist] == [link(9), link(1)]
    assert state(registry, 9)["state"] == "reading" and state(registry, 9)["tries"] == 1


def test_a_file_a_dead_run_left_is_taken_again_and_then_stated_as_failed(registry):
    search = searching(a_dataset([a_file(1, "buildings.gpkg")]))
    for attempt in range(1, listing_job.MAX_TRIES + 1):
        assert len(plan(registry, run=f"r{attempt}", now=NOW, search=search)) == 1
        assert state(registry, 1)["tries"] == attempt
    # the fourth run does not take it, and does not leave it saying that it is being read
    assert plan(registry, run="r9", now=LATER, search=search) == []
    assert state(registry, 1)["state"] == "failed"
    assert str(listing_job.MAX_TRIES) in state(registry, 1)["reason"]


def test_a_run_takes_a_limited_number_of_files_and_the_next_run_takes_the_rest(registry):
    many = listing_job.MAX_FILES_PER_RUN + 3
    search = searching(a_dataset([a_file(n, f"f{n}.gpkg") for n in range(1, many + 1)]))
    first = plan(registry, run="r1", now=NOW, search=search)
    assert len(first) == many - 3
    done = {
        item["n"]: {"outcome": "listed", "listing": a_listing(item["n"], f"f{item['n']}.gpkg")}
        for item in first
    }
    listing_job.record(registry, run="r1", results=done, now=NOW)
    assert len(plan(registry, run="r2", now=LATER, search=search)) == 3


def test_no_list_of_organisations_is_nothing_to_do_and_a_broken_one_is_an_error(tmp_path):
    def never(name, countries):
        raise AssertionError("no organisation is listed, so HDX is not asked")

    empty = FolderRegistry(tmp_path / "a")
    assert plan(empty, run="r1", now=NOW, search=never) == []

    for n, wrong in enumerate(("sample_lab", ["../elsewhere"], [5])):
        broken = FolderRegistry(tmp_path / f"b{n}")
        broken.put("_hdx_organisations.json", {"organisations": wrong})
        with pytest.raises(JobError, match="_hdx_organisations.json"):
            plan(broken, run="r1", now=NOW, search=never)

    unlinked = FolderRegistry(tmp_path / "c")
    unlinked.put("_hdx_organisations.json", {"organisations": ["sample_lab"]})
    unlinked.put("_organisations/sample_lab.json", {"organisation": {"slug": "sample_lab"}})
    with pytest.raises(JobError, match="not linked"):
        plan(unlinked, run="r1", now=NOW, search=never)


def test_what_hdx_returns_is_checked_and_nothing_is_written_when_it_is_wrong(registry):
    for wrong in (
        a_dataset([a_file(1, "buildings.gpkg")], owner="another-organisation"),
        {**a_dataset([a_file(1, "buildings.gpkg")]), "id": "../../elsewhere"},
        a_dataset([{**a_file(1, "buildings.gpkg"), "id": "not-an-id"}]),
    ):
        with pytest.raises((JobError, hdx.HdxError)):
            plan(registry, run="r1", now=NOW, search=searching(wrong))
    assert registry.get("_hdx_datasets/sample_lab.json") is None
    assert [n for n in registry.names() if n.startswith("_listing")] == []


def test_record_stores_each_listing_and_a_refused_file_is_done_with_its_reason(registry):
    search = searching(a_dataset([a_file(1, "buildings.gpkg"), a_file(2, "odd.gpkg")]))
    plan(registry, run="r1", now=NOW, search=search)
    no = {"reason": "the file holds no rows", "rule": "file"}
    counts = listing_job.record(
        registry,
        run="r1",
        results={
            1: {"outcome": "listed", "listing": a_listing(1)},
            2: {"outcome": "listed", "listing": a_listing(2, "odd.gpkg", refused=no)},
        },
        now=LATER,
    )
    assert counts == {"done": 2}
    assert state(registry, 1)["at"] == LATER and state(registry, 1)["reason"] is None
    # a file that cannot be read has its answer too: the listing says why
    assert state(registry, 2)["state"] == "done"
    assert state(registry, 2)["listing"]["refused"] == no


def test_a_file_with_no_result_or_an_error_is_failed_and_is_taken_again_next_time(registry):
    search = searching(a_dataset([a_file(1, "buildings.gpkg"), a_file(2, "aoi.geojson")]))
    plan(registry, run="r1", now=NOW, search=search)
    counts = listing_job.record(
        registry, run="r1", results={1: {"outcome": "error", "reason": "timed out"}}, now=NOW
    )
    assert counts == {"failed": 2}
    assert state(registry, 1)["reason"] == "timed out"
    assert "did not finish" in state(registry, 2)["reason"]
    assert len(plan(registry, run="r2", now=LATER, search=search)) == 2
    assert state(registry, 1)["tries"] == 2


def test_record_refuses_what_does_not_fit_the_plan_and_writes_nothing(registry):
    search = searching(a_dataset([a_file(1, "buildings.gpkg")]))
    plan(registry, run="r1", now=NOW, search=search)
    before = state(registry, 1)
    for results, said in (
        ({2: {"outcome": "listed", "listing": a_listing(2)}}, "did not hand out"),
        ({1: {"outcome": "fits"}}, "does not know"),
    ):
        with pytest.raises(JobError, match=said):
            listing_job.record(registry, run="r1", results=results, now=LATER)
        assert state(registry, 1) == before
    with pytest.raises(JobError, match="no plan"):
        listing_job.record(registry, run="never-planned", results={}, now=LATER)


def test_a_listing_that_cannot_be_kept_fails_that_file_and_the_others_are_stored(registry):
    """One file's result cannot stop the run: the other files would stay "being read", be taken
    again with it, and all end as failed."""
    search = searching(
        a_dataset([a_file(1, "buildings.gpkg"), a_file(2, "b.gpkg"), a_file(3, "c.gpkg")])
    )
    plan(registry, run="r1", now=NOW, search=search)
    counts = listing_job.record(
        registry,
        run="r1",
        results={
            1: {"outcome": "listed", "listing": a_listing(1)},
            # a reader taken over by a crafted file could write a listing for some other file
            2: {"outcome": "listed", "listing": a_listing(7)},
            3: {"outcome": "listed", "listing": {"version": 1}},
        },
        now=LATER,
    )
    assert counts == {"done": 1, "failed": 2}
    assert state(registry, 1)["listing"]["layers"][0]["name"] == "buildings"
    assert "another file" in state(registry, 2)["reason"] and state(registry, 2)["listing"] is None
    assert "not shaped like" in state(registry, 3)["reason"]


def test_a_run_that_takes_nothing_leaves_no_record_of_itself(registry):
    """The job runs on a schedule and the folder's key cannot delete: a record per idle run
    would grow the folder for ever."""
    search = searching(a_dataset([a_file(1, "buildings.gpkg")]))
    plan(registry, run="r1", now=NOW, search=search)
    listing_job.record(
        registry, run="r1", results={1: {"outcome": "listed", "listing": a_listing(1)}}, now=NOW
    )
    assert plan(registry, run="r2", now=LATER, search=search) == []
    assert [n for n in registry.names() if n.startswith("_listing_runs/")] == [
        "_listing_runs/r1.json"
    ]
    # the copy of what HDX lists is still refreshed, so a page can say how fresh it is
    assert registry.get("_hdx_datasets/sample_lab.json")["fetched_at"] == LATER


def test_list_one_turns_a_reader_that_failed_into_an_error_of_ours():
    def fails(link):
        raise ReadFailed("the reader did not finish in 900 seconds")

    assert listing_job.list_one({"n": 1, "link": link(1)}, read=fails) == {
        "outcome": "error",
        "reason": "the reader did not finish in 900 seconds",
    }
    listed = listing_job.list_one({"n": 1, "link": link(1)}, read=lambda _: a_listing(1))
    assert listed == {"outcome": "listed", "listing": a_listing(1)}


def test_a_listing_is_checked_for_its_shape_before_it_is_kept():
    listing.check(a_listing(1))
    listing.check(a_listing(1, refused={"reason": "no rows", "rule": "file"}))
    long = "n" * (listing.MAX_NAME_CHARS + 1)
    two = a_listing(1)
    two["layers"] = (
        two["layers"] * 2
    )  # the same member and name twice: no pick could tell them apart
    for wrong in (
        None,
        [],
        {**a_listing(1), "version": 2},
        {**a_listing(1), "extra": 1},
        {**a_listing(1), "refused": {"reason": 5, "rule": "file"}},
        {**a_listing(1), "refused": {"reason": "x", "rule": "whim"}},
        {**a_listing(1), "layers": [{**a_listing(1)["layers"][0], "name": long}]},
        {**a_listing(1), "layers": [{**a_listing(1)["layers"][0], "member": 5}]},
        {**a_listing(1), "layers": [{**a_listing(1)["layers"][0], "rows": "many"}]},
        {**a_listing(1), "layers": [{**a_listing(1)["layers"][0], "columns": [{"name": long}]}]},
        {**a_listing(1), "file": {"hdx_resource": "not-an-id"}},
        two,
    ):
        with pytest.raises(listing.Malformed):
            listing.check(wrong)


def test_the_search_asks_hdx_for_every_page_of_one_organisation_in_the_countries_named():
    asked = []

    def fetch(url):
        asked.append(urllib.parse.unquote(url))
        start = int(url.split("start=")[1])
        page = [{"id": f"d{i}"} for i in range(start, min(start + 100, 230))]
        return {"result": {"count": 230, "results": page}}

    found = hdx.organisation_datasets("sample-lab", ["ven", "col"], fetch_json=fetch)
    assert len(found) == 230 and len(asked) == 3
    assert all("fq=organization:sample-lab AND groups:(ven OR col)&" in url for url in asked)
    with pytest.raises(hdx.HdxError, match="not an organisation's name"):
        hdx.organisation_datasets('x" OR organization:*', ["ven"], fetch_json=fetch)
    # a country is three letters, as HDX names it: nothing else is put into the request
    for wrong in (["ven) OR (x"], ["VE"], []):
        with pytest.raises(hdx.HdxError, match="countr"):
            hdx.organisation_datasets("sample-lab", wrong, fetch_json=fetch)
