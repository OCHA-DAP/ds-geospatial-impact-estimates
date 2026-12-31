"""The listing: every layer of a provider's HDX file, and where in the file it sits. It is what
the provider picks the damage layer and the analysed area from. HDX is replaced by a stand-in
that serves the small files the builders make."""

import json
from pathlib import Path

import pytest

from gie.delivery import facts, listing, reading


def listed(link, lookup, download):
    return listing.read(link, lookup=lookup, download=download)


def where(result):
    return [(layer["member"], layer["name"]) for layer in result["layers"]]


def test_a_geopackage_with_two_layers_lists_both(make, fake_hdx, events):
    link, lookup, download = fake_hdx({"bundle.gpkg": make.with_area_layer("bundle.gpkg")})
    r = listed(link, lookup, download)
    assert r["version"] == 1 and r["refused"] is None
    assert where(r) == [(None, "bundle"), (None, "aoi")]
    buildings, area = r["layers"]
    assert buildings["rows"] == 60 and buildings["geometry"] == {"Polygon": 60}
    assert [c["name"] for c in buildings["columns"]] == ["row", "damaged"]
    assert area["rows"] == 1 and area["kind"] == "areas"
    assert r["file"]["sha256"] == make.sha256("bundle.gpkg") and r["file"]["bytes"] > 0
    # it is JSON-ready: written out and read back, it is the same thing (no tuples, no numpy)
    assert json.loads(json.dumps(r)) == r
    # the check of a delivery is a different rule and is not loosened by this: it still takes
    # one layer per file
    checked = reading.read(link, events=events, lookup=lookup, download=download)
    assert "2 layers" in checked["refused"]["reason"]


def test_a_zip_lists_each_layer_with_the_member_it_is_in(make, fake_hdx):
    parts = make.shapefile_parts("zipped")
    members = {f"shapes/{name}": path for name, path in parts.items()}
    members["aoi.geojson"] = make.area("aoi.geojson")
    link, lookup, download = fake_hdx({"delivery.zip": make.zip_of("delivery.zip", members)})
    r = listed(link, lookup, download)
    assert r["refused"] is None
    assert sorted(where(r)) == [("aoi.geojson", "aoi"), ("shapes/buildings.shp", "buildings")]


def test_two_zip_members_whose_layers_share_a_name_stay_apart(make, fake_hdx):
    """A pick is a file, a place in it and a layer name. The layer name alone would not do."""
    a, b = make.area("north/area.geojson"), make.area("south/area.geojson")
    packed = make.zip_of("areas.zip", {"north/area.geojson": a, "south/area.geojson": b})
    link, lookup, download = fake_hdx({"areas.zip": packed})
    assert where(listed(link, lookup, download)) == [
        ("north/area.geojson", "area"),
        ("south/area.geojson", "area"),
    ]


def test_a_file_that_cannot_be_read_is_a_refusal_that_keeps_its_checksum(make, fake_hdx):
    target = make.decoy_csv()
    link, lookup, download = fake_hdx({"pointer.geojson": make.pointer("pointer.geojson", target)})
    r = listed(link, lookup, download)
    assert r["refused"]["rule"] == "file" and r["layers"] == []
    assert r["file"]["sha256"] == make.sha256("pointer.geojson")


def test_a_link_that_is_not_to_a_file_on_hdx_is_a_refusal_before_anything_is_fetched():
    def never(*a, **k):
        raise AssertionError("nothing may be fetched for a link that is not HDX's")

    r = listing.read("https://example.org/somewhere", lookup=never, download=never)
    assert r["refused"]["rule"] == "hdx" and r["layers"] == [] and r["file"] == {}


def test_a_name_too_long_to_show_is_a_refusal_and_is_not_cut_short(make, fake_hdx):
    """Names come from somebody else's file and go onto a page. A cut name would no longer be
    the layer's or the column's, so the file is refused and the provider is told why."""
    long = "c" * (listing.MAX_NAME_CHARS + 1)
    odd = make.buildings("odd.gpkg", columns={long: list(range(60))})
    link, lookup, download = fake_hdx({"odd.gpkg": odd})
    r = listed(link, lookup, download)
    assert r["refused"]["rule"] == "file" and r["layers"] == []
    assert str(listing.MAX_NAME_CHARS) in r["refused"]["reason"]
    assert long not in json.dumps(r)


def test_whatever_read_makes_passes_the_check_the_storing_step_runs(make, fake_hdx, monkeypatch):
    """The storing step checks a listing before it keeps it. If `read` could make one that the
    check throws out, one odd file would stop a whole run from being stored. So a file whose
    listing would not pass is refused by `read`, with the reason, and that refusal passes."""
    unnamed = make.parquet("unnamed.parquet", columns=[("", list(range(30)))])
    link, lookup, download = fake_hdx({"unnamed.parquet": unnamed})
    r = listed(link, lookup, download)
    assert r["refused"]["rule"] == "file" and r["layers"] == []
    assert "name" in r["refused"]["reason"]
    listing.check(r)

    wide = make.buildings("wide.gpkg", columns={f"c{i}": list(range(60)) for i in range(10)})
    link, lookup, download = fake_hdx({"wide.gpkg": wide})
    fits = listed(link, lookup, download)
    listing.check(fits)
    # one byte less than this file's listing needs, as a much wider table would exceed the real cap
    cap = len(json.dumps(fits)) - 1
    monkeypatch.setattr(listing, "MAX_LISTING_BYTES", cap)
    r = listed(link, lookup, download)
    assert r["refused"]["rule"] == "file" and r["layers"] == []
    assert str(cap) in r["refused"]["reason"]
    listing.check(r)


def test_one_limit_bounds_the_download_and_what_a_zip_unpacks_to(make, fake_hdx):
    """A small machine gives the reader a limit. It has to hold for what is opened, not only
    for what is downloaded: a zip of a few bytes can unpack to a file of any size."""
    import zipfile

    buildings = make.buildings("buildings.gpkg")
    link, lookup, download = fake_hdx({"buildings.gpkg": buildings})
    under = buildings.stat().st_size - 1
    r = listing.read(link, max_bytes=under, lookup=lookup, download=download)
    assert r["refused"]["rule"] == "hdx" and str(under) in r["refused"]["reason"]
    assert listing.read(link, max_bytes=under + 1, lookup=lookup, download=download)["layers"]

    packed = make.path("small.zip")
    padding = b" " * 200_000  # spaces after the shapes: it packs to almost nothing
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("big.geojson", make.area("_inside.geojson").read_bytes() + padding)
    assert packed.stat().st_size < 50_000
    link, lookup, download = fake_hdx({"small.zip": packed})
    r = listing.read(link, max_bytes=50_000, lookup=lookup, download=download)
    assert r["refused"]["rule"] == "file" and "50000" in r["refused"]["reason"]
    assert listing.read(link, max_bytes=500_000, lookup=lookup, download=download)["layers"]


def test_what_hdx_states_about_the_file_is_kept_so_a_change_on_hdx_can_be_seen(make, fake_hdx):
    link, lookup, download = fake_hdx({"buildings.gpkg": make.buildings("buildings.gpkg")})

    def stated(dataset, resource_id):
        from dataclasses import replace

        return replace(lookup(dataset, resource_id), modified="2026-12-30T10:00:00.000000")

    r = listing.read(link, lookup=stated, download=download)
    assert r["file"]["modified"] == "2026-12-30T10:00:00.000000"
    assert r["file"]["hdx_resource"] in link and r["file"]["name"] == "buildings.gpkg"


def test_an_unexpected_error_is_not_turned_into_a_refusal(make, fake_hdx):
    link, lookup, _ = fake_hdx({"buildings.gpkg": make.buildings("buildings.gpkg")})

    def broken(file, folder, max_bytes):
        raise OSError("disk full")

    with pytest.raises(OSError, match="disk full"):
        listing.read(link, lookup=lookup, download=broken)


def test_the_summary_names_each_layer_and_where_it_is(make, fake_hdx):
    parts = make.shapefile_parts("summed")
    packed = make.zip_of("d.zip", {f"shapes/{n}": p for n, p in parts.items()})
    link, lookup, download = fake_hdx({"d.zip": packed})
    text = listing.summary(listed(link, lookup, download))
    assert "d.zip" in text and "shapes/buildings.shp" in text and "60 rows" in text
    assert listing.summary(listing.read("https://example.org/x")).startswith("Could not be read")


def test_members_says_which_zip_member_a_layer_came_from_and_none_for_a_plain_file(make):
    plain = facts.members(make.buildings("plain.gpkg"))
    assert [(m.member, m.layer.name) for m in plain] == [(None, "plain")]
    packed = make.zip_of("p.zip", {"deep/er/aoi.geojson": make.area("aoi.geojson")})
    assert [(m.member, m.layer.name) for m in facts.members(packed)] == [
        ("deep/er/aoi.geojson", "aoi")
    ]
    # the same layers, in the same order, as the function the delivery check uses
    assert tuple(m.layer for m in facts.members(packed)) == facts.read_file(packed)


CASES = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "listing_cases.json").read_text()
)


def test_the_shared_cases_pass_and_fail_as_the_provider_sites_check_must_too():
    """The provider site checks a listing in its own language before it keeps one. Both checks
    run this one list of cases (api-spike/test/listings.test.js), so they cannot drift apart
    without a test failing."""
    for case in CASES["valid"]:
        listing.check(case["listing"])
    for case in CASES["invalid"]:
        with pytest.raises(listing.Malformed):
            listing.check(case["listing"])
            pytest.fail(f"the check let through: {case['why']}")
    from gie.delivery import hdx, listing_job

    assert CASES["kinds"] == list(facts.KINDS)
    assert CASES["readable_suffixes"] == sorted(listing_job.READ)
    assert CASES["max_name_chars"] == listing.MAX_NAME_CHARS
    assert CASES["max_listing_bytes"] == listing.MAX_LISTING_BYTES
    assert CASES["max_file_bytes"] == hdx.MAX_BYTES
