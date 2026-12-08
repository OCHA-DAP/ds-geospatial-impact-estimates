"""The reading: what a provider's HDX file holds and what the reader proposes. HDX is replaced
by a stand-in that serves the small files the builders make."""

import json

import pytest

from gie.delivery import hdx, reading


def read(link, lookup, download, events):
    return reading.read(link, events=events, lookup=lookup, download=download)


def test_a_building_file_with_its_area_beside_it(make, fake_hdx, events):
    link, lookup, download = fake_hdx(
        {
            "buildings.gpkg": make.buildings(
                "buildings.gpkg", n=60, columns={"damaged": [0, 1] * 30}
            ),
            "valid_area_mask.geojson": make.area("valid_area_mask.geojson", around="buildings"),
        }
    )
    r = read(link, lookup, download, events)
    assert r["version"] == 1 and r["refused"] is None
    assert r["file"]["sha256"] == make.sha256("buildings.gpkg") and r["file"]["bytes"] > 0
    assert r["hdx"]["organisation"] == "Some Organisation"
    assert r["layers"][0]["kind"] == "building_polygons"
    assert r["proposals"]["event"]["value"] == "open-a"
    assert r["proposals"]["event"]["choices"] == [
        {"id": "open-a", "name": "Open-A"},
        {"id": "open-b", "name": "Open-B"},
    ]
    assert r["proposals"]["damage"]["column"] == "damaged"
    area = r["proposals"]["analysed"]["area_file"]
    assert area["name"] == "valid_area_mask.geojson"
    assert area["sha256"] == make.sha256("valid_area_mask.geojson")
    # it is JSON-ready: written out and read back, it is the same thing (no tuples, no numpy)
    assert json.loads(json.dumps(r)) == r


def test_every_proposal_names_its_rule(make, fake_hdx, events):
    link, lookup, download = fake_hdx({"buildings.gpkg": make.buildings("buildings.gpkg")})
    p = read(link, lookup, download, events)["proposals"]
    assert all(p[k]["rule"] for k in ("event", "damage", "ids", "analysed"))


def test_an_area_file_that_does_not_cover_the_product_is_skipped_with_the_reason(
    make, fake_hdx, events
):
    link, lookup, download = fake_hdx(
        {
            "buildings.gpkg": make.buildings("buildings.gpkg"),
            "aoi.geojson": make.area("aoi.geojson", around="elsewhere"),
        }
    )
    a = read(link, lookup, download, events)["proposals"]["analysed"]
    assert a["area_file"] is None
    assert a["skipped"] == [{"name": "aoi.geojson", "reason": "does not cover the file's extent"}]


def test_two_siblings_with_the_same_name_are_both_read(make, fake_hdx, events):
    link, lookup, download = fake_hdx(
        [
            ("buildings.gpkg", make.buildings("buildings.gpkg")),
            ("aoi.geojson", make.area("a/aoi.geojson", around="buildings")),
            ("aoi.geojson", make.area("b/aoi.geojson", around="elsewhere")),
        ]
    )
    a = read(link, lookup, download, events)["proposals"]["analysed"]
    assert len(a["candidates"]) == 1 and len(a["skipped"]) == 1
    assert a["area_file"] == a["candidates"][0]


def test_a_sibling_that_is_not_named_like_an_area_is_never_fetched(make, fake_hdx, events):
    link, lookup, download = fake_hdx(
        {
            "buildings.gpkg": make.buildings("buildings.gpkg"),
            "other_product.gpkg": make.buildings("other_product.gpkg"),
        }
    )
    fetched = []

    def counting(file, folder):
        fetched.append(file.name)
        return download(file, folder)

    a = read(link, lookup, counting, events)["proposals"]["analysed"]
    assert fetched == ["buildings.gpkg"]
    assert (a["area_file"], a["candidates"], a["skipped"]) == (None, [], [])


def test_refusals_are_results_with_a_reason_and_no_proposals(make, fake_hdx, events):
    link, lookup, download = fake_hdx({"cells.geojson": make.cells("cells.geojson")})
    r = read(link, lookup, download, events)
    assert "grid cells" in r["refused"]["reason"]
    assert r["proposals"] is None and r["layers"][0]["kind"] == "cells"

    def refuse(dataset, resource_id):
        raise hdx.HdxError("not a file stored by HDX: this one is a link to another site")

    r = read(link, refuse, download, events)
    assert (r["refused"]["rule"], r["layers"], "sha256" in r["file"]) == ("hdx", [], False)

    r = reading.read("https://example.org/not-hdx", events=events, lookup=lookup, download=download)
    assert r["refused"]["rule"] == "hdx" and "not a link to a file on HDX" in r["refused"]["reason"]


def test_a_file_that_cannot_be_read_is_a_refusal_that_keeps_its_checksum(make, fake_hdx, events):
    broken = make.path("broken.gpkg")
    broken.write_bytes(b"this is not a GeoPackage")
    link, lookup, download = fake_hdx({"broken.gpkg": broken})
    r = read(link, lookup, download, events)
    assert r["refused"]["rule"] == "file" and "could not be read" in r["refused"]["reason"]
    assert r["file"]["sha256"] == make.sha256("broken.gpkg")  # what was refused is still on record


def test_an_unexpected_error_is_not_turned_into_a_refusal(make, fake_hdx, events):
    link, lookup, _ = fake_hdx({"buildings.gpkg": make.buildings("buildings.gpkg")})

    def broken(file, folder):
        raise RuntimeError("disk full")

    with pytest.raises(RuntimeError, match="disk full"):
        read(link, lookup, broken, events)


def test_the_summary_says_what_was_found_and_what_needs_confirming(make, fake_hdx, events):
    link, lookup, download = fake_hdx(
        {"buildings.gpkg": make.buildings("buildings.gpkg", n=60, columns={"damaged": [0, 1] * 30})}
    )
    text = reading.summary(read(link, lookup, download, events))
    assert "60 building polygons" in text
    assert "Damage is in: damaged" in text
    assert "What was analysed" in text


def test_the_summary_of_a_refused_reading_leads_with_the_reason(make, fake_hdx, events):
    link, lookup, download = fake_hdx({"cells.geojson": make.cells("cells.geojson")})
    text = reading.summary(read(link, lookup, download, events))
    assert text.startswith("Could not be read: grid cells")
