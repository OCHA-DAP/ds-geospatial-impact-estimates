"""A delivery whose damage and analysed area are layers of one file: two layers of a GeoPackage,
or two members of a zip. The provider says which layer is which (they pick them from the file's
listing), and every step from the reading to the rows uses the layers that were picked."""

import pytest

from gie.delivery import job, normalise, reading, specification

RID = "00000001-0000-4000-8000-000000000000"
DAMAGE = {
    "mode": "values",
    "column": "damaged",
    "damaged": ["1"],
    "not_damaged": ["0"],
    "not_assessed": [],
}


def answers(layer, area):
    return {
        "event": "open-a",
        "layer": layer,
        "damage": DAMAGE,
        "analysed": {"mode": "area_file", "hdx_resource": RID, **area},
        "relation": {"how": "starts"},
    }


def checked(link, lookup, download, events, given):
    def reader(link_, **asked):
        return reading.read(link_, events=events, lookup=lookup, download=download, **asked)

    item = {"n": 1, "link": link, "answers": given}
    return job.check_one(item, read=reader, build=specification.build)


def zipped(make):
    """One zip, as some providers pack a delivery: a shapefile of buildings in a folder, and
    two files both named area.geojson, one over the buildings and one far away."""
    parts = make.shapefile_parts("bundle")
    members = {f"shapes/{name}": path for name, path in parts.items()}
    # a GeoJSON file's layer is named inside the file, so each is written under its own name
    members["here/area.geojson"] = make.area("_here/area.geojson", around="buildings")
    members["far/area.geojson"] = make.area("_far/area.geojson", around="elsewhere")
    return make.zip_of("delivery.zip", members)


def test_a_layer_picked_from_a_geopackage_of_two_is_read_as_the_delivery(make, fake_hdx, events):
    link, lookup, download = fake_hdx({"bundle.gpkg": make.with_area_layer("bundle.gpkg")})

    def read(**asked):
        return reading.read(link, events=events, lookup=lookup, download=download, **asked)

    # nobody said which layer: the file is still refused, with both layers named
    assert "2 layers" in read()["refused"]["reason"]

    r = read(layer="bundle", area=RID, area_layer="aoi")
    assert r["refused"] is None
    assert [layer["name"] for layer in r["layers"]] == ["bundle"]  # the reading is of that layer
    assert r["file"]["layer"] == "bundle" and r["file"]["member"] is None
    assert r["proposals"]["damage"]["column"] == "damaged"
    area = r["proposals"]["analysed"]["candidates"]
    assert [(c["hdx_resource"], c["member"], c["layer"]) for c in area] == [(RID, None, "aoi")]
    assert area[0]["sha256"] == make.sha256("bundle.gpkg")  # it is the same file

    # a layer the file does not have, and the area picked as the damage, are refused with a reason
    assert read(layer="roads")["refused"]["rule"] == "layer"
    assert read(layer="aoi")["refused"]["rule"] == "kind areas"


def test_the_whole_check_and_the_later_steps_use_the_layers_that_were_picked(
    make, fake_hdx, events
):
    bundle = make.with_area_layer("bundle.gpkg")
    link, lookup, download = fake_hdx({"bundle.gpkg": bundle})
    given = answers({"member": None, "name": "bundle"}, {"member": None, "layer": "aoi"})
    result = checked(link, lookup, download, events, given)
    assert result["outcome"] == "fits", result.get("reason")
    spec = result["spec"]
    assert spec["file"]["layer"] == "bundle" and "member" not in spec["file"]
    assert (spec["analysed"]["hdx_resource"], spec["analysed"]["layer"]) == (RID, "aoi")

    rows = normalise.normalise(spec, bundle)
    assert len(rows) == 60 and set(rows["damage"]) == {"damaged", "not_damaged"}
    area = normalise.normalise_area(spec, bundle)  # the same file, its other layer
    assert len(area) == 1 and area.geometry.iloc[0].geom_type == "Polygon"


def test_members_of_a_zip_are_picked_by_their_path_and_two_of_one_name_stay_apart(
    make, fake_hdx, events
):
    packed = zipped(make)
    link, lookup, download = fake_hdx({"delivery.zip": packed})
    layer = {"member": "shapes/buildings.shp", "name": "buildings"}

    # no "damaged" column in this shapefile: every row is a damaged building
    def given(area_member):
        out = answers(layer, {"member": area_member, "layer": "area"})
        return {**out, "damage": {"mode": "every_row"}}

    result = checked(link, lookup, download, events, given("here/area.geojson"))
    assert result["outcome"] == "fits", result.get("reason")
    spec = result["spec"]
    assert spec["file"]["member"] == "shapes/buildings.shp"
    assert spec["analysed"]["member"] == "here/area.geojson"
    assert len(normalise.normalise(spec, packed)) == 60
    assert len(normalise.normalise_area(spec, packed)) == 1

    # the other member of the same name is another layer: it does not cover the buildings
    far = checked(link, lookup, download, events, given("far/area.geojson"))
    assert far["outcome"] == "could_not_be_processed"
    skipped = far["reading"]["proposals"]["analysed"]["skipped"]
    assert skipped == [{"name": "delivery.zip", "reason": "does not cover the file's extent"}]


def test_an_area_inside_the_delivery_file_has_to_be_a_layer_of_its_own(make, fake_hdx, events):
    link, lookup, download = fake_hdx({"bundle.gpkg": make.with_area_layer("bundle.gpkg")})

    def area_of(**asked):
        r = reading.read(
            link, events=events, lookup=lookup, download=download, layer="bundle", **asked
        )
        return r["proposals"]["analysed"]

    unnamed = area_of(area=RID)
    assert unnamed["candidates"] == []
    assert "which of its layers" in unnamed["skipped"][0]["reason"]
    assert "no layer named" in area_of(area=RID, area_layer="extent")["skipped"][0]["reason"]
    itself = area_of(area=RID, area_layer="bundle")
    assert itself["candidates"] == [] and "the damage layer" in itself["skipped"][0]["reason"]


def test_a_specification_is_never_built_from_a_reading_of_another_layer(make, fake_hdx, events):
    link, lookup, download = fake_hdx({"bundle.gpkg": make.with_area_layer("bundle.gpkg")})
    r = reading.read(
        link, events=events, lookup=lookup, download=download, layer="bundle", area=RID,
        area_layer="aoi",
    )  # fmt: skip
    wrong = answers({"member": None, "name": "another"}, {"member": None, "layer": "aoi"})
    with pytest.raises(specification.SpecificationError, match="another layer"):
        specification.build(r, wrong)


def test_the_later_steps_say_so_when_the_picked_layer_is_gone(make, fake_hdx, events):
    bundle = make.with_area_layer("bundle.gpkg")
    link, lookup, download = fake_hdx({"bundle.gpkg": bundle})
    given = answers({"member": None, "name": "bundle"}, {"member": None, "layer": "aoi"})
    spec = checked(link, lookup, download, events, given)["spec"]
    gone = {**spec, "analysed": {**spec["analysed"], "layer": "extent"}}
    with pytest.raises(normalise.NormaliseError, match="no layer named extent"):
        normalise.normalise_area(gone, bundle)


def test_only_what_the_answers_name_is_passed_to_the_reader_and_only_as_text():
    assert job.picked_in(None) == {} and job.picked_in({"analysed": {"mode": "rows"}}) == {}
    both = answers({"member": "a/b.shp", "name": "b"}, {"member": None, "layer": "aoi"})
    assert job.picked_in(both) == {
        "layer": "b",
        "member": "a/b.shp",
        "area": RID,
        "area_layer": "aoi",
    }
    odd = {"layer": {"name": 5, "member": ["x"]}, "analysed": {"mode": "rows", "layer": "aoi"}}
    assert job.picked_in(odd) == {}
