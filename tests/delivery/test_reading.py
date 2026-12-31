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
    assert r["refused"]["rule"] == "file" and "does not start like" in r["refused"]["reason"]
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
    assert text.startswith("Could not be read: ") and "grid cells" in text.splitlines()[0]


# --- from the review of the whole branch -------------------------------------------------------


def test_the_summary_says_how_many_rows_have_no_usable_shape(make, fake_hdx, events):
    holes = make.buildings("holes.gpkg", n=60, missing=12, invalid=8)
    link, lookup, download = fake_hdx({"holes.gpkg": holes})
    text = reading.summary(read(link, lookup, download, events))
    assert "60 rows: 40 building polygons, 12 without a shape, 8 with an invalid shape" in text

    link, lookup, download = fake_hdx({"pts.csv": make.lonlat_csv("pts.csv", n=30, blank=10)})
    text = reading.summary(read(link, lookup, download, events))
    assert "30 rows: 20 points, 10 without a shape" in text


def test_an_area_file_in_a_format_that_is_not_tried_is_listed_with_the_reason(
    make, fake_hdx, events
):
    link, lookup, download = fake_hdx(
        {
            "buildings.gpkg": make.buildings("buildings.gpkg"),
            "AOI.zip": make.shapefile_zip("AOI.zip"),
        }
    )
    a = read(link, lookup, download, events)["proposals"]["analysed"]
    assert a["skipped"] == [{"name": "AOI.zip", "reason": "not tried: a .zip file"}]


def test_the_reading_lists_the_datasets_other_files(make, fake_hdx, events):
    link, lookup, download = fake_hdx(
        {
            "buildings.gpkg": make.buildings("buildings.gpkg"),
            "valid_area_mask.geojson": make.area("valid_area_mask.geojson"),
            "notes.pdf": make.path("notes.pdf"),
        }
    )
    make.path("notes.pdf").write_bytes(b"%PDF-1.7")
    others = read(link, lookup, download, events)["hdx"]["other_files"]
    assert [(f["name"], f["stored_by_hdx"]) for f in others] == [
        ("valid_area_mask.geojson", True),
        ("notes.pdf", True),
    ]
    assert all(
        set(f) == {"hdx_resource", "name", "format", "bytes", "stored_by_hdx"} for f in others
    )


def test_a_reading_of_a_file_with_an_infinite_value_is_still_strict_json(make, fake_hdx, events):
    scores = [float("inf")] + [i / 60 for i in range(59)]
    link, lookup, download = fake_hdx(
        {"b.gpkg": make.buildings("b.gpkg", n=60, columns={"damage_score": scores})}
    )
    r = read(link, lookup, download, events)
    json.dumps(r, allow_nan=False)  # raises on Infinity or NaN, which JSON does not have
    column = next(c for c in r["layers"][0]["columns"] if c["name"] == "damage_score")
    assert column["range"] == [0.0, pytest.approx(58 / 60)]


# --- Parquet -----------------------------------------------------------------------------------


def test_parquet_column_types_a_csv_never_has_give_a_strict_json_reading(make, fake_hdx, events):
    link, lookup, download = fake_hdx({"odd.parquet": make.odd_parquet("odd.parquet")})
    r = read(link, lookup, download, events)
    json.dumps(r, allow_nan=False)
    assert r["refused"] is None and r["layers"][0]["kind"] == "points"
    col = {c["name"]: c for c in r["layers"][0]["columns"]}
    assert {"blob", "tags", "where", "seen"} <= set(col)  # listed, as text
    assert col["damage_score"]["range"] == [0.0, 0.29]  # decimals are numbers: a threshold fits
    assert col["grade"]["values"] == {"destroyed": 15, "damaged": 15}  # no category without rows


def test_a_geoparquet_delivery_is_read_and_proposed_like_the_same_geopackage(
    make, fake_hdx, events
):
    gpkg = make.buildings("buildings.gpkg", n=60, columns={"damaged": [0, 1] * 30})
    readings = []
    for name, path in (
        ("buildings.gpkg", gpkg),
        ("buildings.parquet", make.geoparquet("buildings.parquet", gpkg)),
    ):
        link, lookup, download = fake_hdx({name: path})
        readings.append(read(link, lookup, download, events))
    as_gpkg, as_parquet = readings
    assert as_parquet["proposals"] == as_gpkg["proposals"]
    assert as_parquet["layers"][0].pop("driver") == "Parquet"
    as_gpkg["layers"][0].pop("driver")
    assert as_parquet["layers"] == as_gpkg["layers"]


def test_a_bad_parquet_area_file_beside_a_good_product_is_skipped_with_its_reason(
    make, fake_hdx, events
):
    link, lookup, download = fake_hdx(
        {
            "buildings.gpkg": make.buildings("buildings.gpkg"),
            "aoi.parquet": make.points_geoparquet("aoi.parquet", "[1]"),
        }
    )
    r = read(link, lookup, download, events)
    assert r["refused"] is None and r["layers"][0]["kind"] == "building_polygons"
    assert r["proposals"]["analysed"]["skipped"] == [
        {"name": "aoi.parquet", "reason": "its GeoParquet metadata is not a JSON object"}
    ]


def test_a_geoparquet_area_file_beside_the_product_is_proposed(make, fake_hdx, events):
    link, lookup, download = fake_hdx(
        {
            "buildings.gpkg": make.buildings("buildings.gpkg"),
            "aoi.parquet": make.geoparquet("aoi.parquet", make.area("_aoi.geojson")),
        }
    )
    a = read(link, lookup, download, events)["proposals"]["analysed"]
    assert a["area_file"] is not None and a["area_file"]["name"] == "aoi.parquet"


# A file kept in storage: a copy that an adapter already reads, read by the same rules.

KEPT = "bronze/event=open-a/source=some/adm0=VE/buildings.gpkg"


def test_a_stored_file_reads_like_the_same_file_from_hdx(make, fake_hdx, events):
    product = make.buildings("buildings.gpkg", n=60, columns={"damaged": [0, 1] * 30})
    link, lookup, download = fake_hdx({"buildings.gpkg": product})
    from_hdx = read(link, lookup, download, events)
    kept = reading.read_stored(product, name=KEPT, events=events)
    assert kept["file"] == {
        "source": "stored",
        "path": KEPT,
        "name": "buildings.gpkg",
        "bytes": product.stat().st_size,
        "sha256": make.sha256("buildings.gpkg"),
    }
    assert kept["hdx"] == {} and kept["refused"] is None
    assert kept["layers"] == from_hdx["layers"]
    for proposal in ("event", "damage", "ids"):
        assert kept["proposals"][proposal] == from_hdx["proposals"][proposal]


def test_a_stored_area_file_is_found_by_the_same_rules(make, events):
    product = make.buildings("buildings.gpkg", n=60, columns={"damaged": [0, 1] * 30})
    near = make.area("aoi.geojson", around="buildings")
    far = make.area("aoi_far.geojson", around="elsewhere")
    kept = reading.read_stored(
        product,
        name=KEPT,
        events=events,
        area_files=[(near, KEPT.replace("buildings.gpkg", "aoi.geojson")), (far, "far.geojson")],
    )
    a = kept["proposals"]["analysed"]
    assert a["area_file"] == {
        "source": "stored",
        "path": KEPT.replace("buildings.gpkg", "aoi.geojson"),
        "name": "aoi.geojson",
        "bytes": near.stat().st_size,
        "sha256": make.sha256("aoi.geojson"),
    }
    # a kept file is named after its path in storage, not after the local copy
    assert a["skipped"] == [{"name": "far.geojson", "reason": "does not cover the file's extent"}]


def test_the_area_file_a_provider_named_is_tried_whatever_it_is_called(make, fake_hdx, events):
    """A provider picks the analysed area from their dataset's layers. The file they picked is
    read as the area whatever its name: guessing from names is for when nobody said."""
    from gie.delivery import job, specification

    files = {
        "buildings.gpkg": make.buildings("buildings.gpkg", n=60, columns={"damaged": [0, 1] * 30}),
        "zone.geojson": make.area("zone.geojson", around="buildings"),
        "far.geojson": make.area("far.geojson", around="elsewhere"),
    }
    link, lookup, download = fake_hdx(files)
    zone, far = "00000002-0000-4000-8000-000000000000", "00000003-0000-4000-8000-000000000000"

    # nobody said: no file beside the product is named like an area, so none is found
    unnamed = read(link, lookup, download, events)
    assert unnamed["proposals"]["analysed"]["candidates"] == []

    named = reading.read(link, events=events, area=zone, lookup=lookup, download=download)
    found = named["proposals"]["analysed"]
    assert [c["name"] for c in found["candidates"]] == ["zone.geojson"]
    assert found["candidates"][0]["sha256"] == make.sha256("zone.geojson")
    assert "named" in found["rule"]

    # and the whole check of a delivery then takes the provider's pick
    answers = {
        "event": "open-a",
        "damage": {"mode": "values", "column": "damaged", "damaged": ["1"], "not_damaged": ["0"],
                   "not_assessed": []},
        "analysed": {"mode": "area_file", "hdx_resource": zone},
        "relation": {"how": "starts"},
    }  # fmt: skip
    asked = []

    def reader(link_, area=None):
        asked.append(area)
        return reading.read(link_, events=events, area=area, lookup=lookup, download=download)

    item = {"n": 1, "link": link, "answers": answers}
    result = job.check_one(item, read=reader, build=specification.build)
    assert asked == [zone] and result["outcome"] == "fits"
    assert result["spec"]["analysed"]["hdx_resource"] == zone

    # a named file is still checked: one that does not cover the product is not the area
    off = reading.read(link, events=events, area=far, lookup=lookup, download=download)
    assert off["proposals"]["analysed"]["candidates"] == []
    assert off["proposals"]["analysed"]["skipped"] == [
        {"name": "far.geojson", "reason": "does not cover the file's extent"}
    ]
    # and one that is not a file of the same dataset is said to be that
    stray = "99999999-0000-4000-8000-000000000000"
    gone = reading.read(link, events=events, area=stray, lookup=lookup, download=download)
    assert gone["proposals"]["analysed"]["skipped"] == [
        {"name": stray, "reason": "the area file that was named is not a file of this dataset"}
    ]
