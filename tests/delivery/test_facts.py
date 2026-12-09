"""What is in a file: its layers, its columns, and what kind of file it is. Every file is a
small one made by the builders in conftest.py."""

import pandas as pd
import pytest

from gie.delivery import facts


def one(path):
    layers = facts.read_file(path)
    assert len(layers) == 1
    return layers[0]


def test_building_footprints(make):
    lay = one(make.buildings("b.gpkg", n=60))
    assert (lay.kind, lay.rows, lay.crs, lay.driver) == (
        "building_polygons",
        60,
        "EPSG:32619",
        "GPKG",
    )
    assert "median" in lay.kind_rule
    assert -180 <= lay.extent[0] < lay.extent[2] <= 180  # the extent is in degrees, not metres


def test_grid_cells_are_recognised_even_with_a_few_larger_shapes_mixed_in(make):
    lay = one(make.cells("c.geojson", n=100, bigger=5))
    assert lay.kind == "cells"
    assert lay.shapes["same_size_share"] == pytest.approx(100 / 105, abs=0.01)


def test_a_handful_of_buildings_is_not_an_area(make):
    assert one(make.buildings("few.gpkg", n=12)).kind == "building_polygons"


def test_one_large_shape_is_an_area_and_points_are_points(make):
    assert one(make.area("aoi.geojson")).kind == "areas"
    assert one(make.points("p.geojson")).kind == "points"


def test_a_table_with_longitude_and_latitude_is_points_and_one_without_is_a_table(make):
    lay = one(make.lonlat_csv("pts.csv"))
    assert (lay.kind, lay.geometry) == ("points", {"Point": 30})
    assert lay.crs.startswith("EPSG:4326 (taken")
    assert one(make.plain_csv("totals.csv")).kind == "table"


def test_a_zip_is_read_in_place_and_a_tiff_is_only_recognised(make):
    assert one(make.shapefile_zip("s.zip")).kind == "building_polygons"
    lay = one(make.tif_zip("r.zip"))  # its note and its preview picture are ignored
    assert (lay.kind, lay.columns) == ("raster", ())
    assert "first bytes" in lay.kind_rule


def test_columns_list_few_values_and_give_a_range_for_many(make):
    lay = one(
        make.buildings(
            "b.gpkg",
            n=60,
            columns={
                "damaged": [0, 1] * 30,
                "score": [i / 60 for i in range(60)],
                "id": [f"{i:032x}" for i in range(60)],
            },
        )
    )
    col = {c.name: c for c in lay.columns}
    assert col["damaged"].values == {"0": 30, "1": 30} and col["damaged"].range is None
    assert col["score"].values is None and col["score"].range == (0.0, pytest.approx(59 / 60))
    assert col["id"].unique and col["id"].id_like_share == 1.0
    assert not col["damaged"].unique


def test_lists_mixed_types_and_all_missing_columns_are_profiled_as_text():
    table = pd.DataFrame(
        {"mixed": [1, "a", None, 2.5], "lists": [[1], [1], [2], None], "empty": [None] * 4}
    )
    col = {c.name: c for c in facts.profile(table)}
    assert col["mixed"].missing == 1
    assert col["lists"].values == {"[1]": 2, "[2]": 1}
    assert (col["empty"].missing, col["empty"].distinct, col["empty"].values) == (4, 0, {})


def test_no_coordinate_system_is_refused(make):
    with pytest.raises(facts.UnreadableFile, match="states no coordinate system"):
        facts.read_file(make.buildings("nocrs.gpkg", crs=None))


def test_no_rows_is_refused(make):
    with pytest.raises(facts.UnreadableFile, match="holds no rows"):
        facts.read_file(make.buildings("empty.gpkg", n=0))


def test_missing_and_invalid_shapes_are_counted_and_the_kind_comes_from_the_good_ones(make):
    lay = one(make.buildings("holes.gpkg", n=60, missing=5, invalid=3))
    assert (lay.kind, lay.rows) == ("building_polygons", 60)
    assert (lay.shapes["missing"], lay.shapes["invalid"]) == (5, 3)


def test_a_zip_with_an_unsafe_or_oversized_member_is_refused(make):
    with pytest.raises(facts.UnreadableFile, match="unsafe name"):
        facts.read_file(make.zip_with_member("bad.zip", "../evil.geojson", b"{}"))
    with pytest.raises(facts.UnreadableFile, match="larger than"):
        facts.read_file(make.shapefile_zip("big.zip"), max_member_bytes=10)


def test_the_size_guard_covers_only_what_is_parsed_so_a_large_image_is_still_recognised(make):
    # every member of this zip is larger than 10 bytes, and none of them is parsed
    assert facts.read_file(make.tif_zip("r.zip"), max_member_bytes=10)[0].kind == "raster"


def test_a_zip_with_nothing_readable_is_refused_and_names_what_it_holds(make):
    with pytest.raises(facts.UnreadableFile, match=r"nothing this reader can read \(\.txt\)"):
        facts.read_file(make.zip_with_member("notes.zip", "readme.txt", b"hello"))


def test_a_format_nobody_reads_is_refused_by_name(tmp_path):
    p = tmp_path / "notes.pdf"
    p.write_bytes(b"%PDF-1.7")
    with pytest.raises(facts.UnreadableFile, match="no reader for .pdf"):
        facts.read_file(p)


def test_rows_without_a_single_shape_read_as_a_table(make):
    lay = one(make.buildings("ghosts.gpkg", n=10, missing=10))
    assert (lay.kind, lay.rows, lay.geometry) == ("table", 10, {})


def test_a_file_whose_shapes_are_all_invalid_is_refused(make):
    with pytest.raises(facts.UnreadableFile, match="none of the file's shapes is valid"):
        facts.read_file(make.buildings("bows.gpkg", n=10, invalid=10))


@pytest.mark.parametrize(
    "name, content, reason",
    [
        ("misnamed.gpkg", b"this is not what its name says", "does not start like"),
        ("broken.gpkg", b"SQLite format 3\x00" + b"damaged" * 40, "could not be read: "),
        ("broken.zip", b"this is not what its name says", "could not be read as a zip: "),
        ("scene.tif", b"this is not what its name says", "does not start like one"),
        ("empty.csv", b"", "could not be read as a table: "),
    ],
)
@pytest.mark.filterwarnings("ignore:GPKG. bad application_id")
def test_a_damaged_file_is_refused_with_the_reason(tmp_path, name, content, reason):
    p = tmp_path / name
    p.write_bytes(content)
    with pytest.raises(facts.UnreadableFile, match=reason):
        facts.read_file(p)


def test_whole_numbers_stored_as_decimals_are_listed_without_the_decimal_point():
    col = facts.profile(pd.DataFrame({"damaged": [0.0, 1.0, None, 1.0]}))[0]
    assert (col.values, col.missing) == ({"1": 2, "0": 1}, 1)


# --- from the review of the whole branch -------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["product.geojson", "product.json", "product.gpkg", "product.shp", "product.fgb"]
)
def test_a_file_that_points_at_other_data_is_refused_before_gdal_sees_it(make, monkeypatch, name):
    def gdal_was_asked(*args, **kwargs):
        raise AssertionError("GDAL was given a file whose first bytes do not fit its name")

    monkeypatch.setattr(facts.pyogrio, "list_layers", gdal_was_asked)
    with pytest.raises(facts.UnreadableFile, match="does not start like"):
        facts.read_file(make.pointer(name, make.decoy_csv()))


def test_a_pointer_inside_a_zip_is_refused_before_gdal_sees_it(make, monkeypatch):
    pointer = make.pointer("product.geojson", make.decoy_csv())
    monkeypatch.setattr(facts.pyogrio, "list_layers", lambda *a, **k: 1 / 0)
    with pytest.raises(facts.UnreadableFile, match="does not start like"):
        facts.read_file(make.zip_with_member("p.zip", "product.geojson", pointer.read_bytes()))


def test_json_that_is_not_geojson_is_refused_before_gdal_sees_it(make, monkeypatch):
    monkeypatch.setattr(facts.pyogrio, "list_layers", lambda *a, **k: 1 / 0)
    recipe = make.path("recipe.geojson")
    recipe.write_text('{"type": "gdal_streamed_alg", "command_line": "gdal vector pipeline"}')
    with pytest.raises(facts.UnreadableFile, match="does not start like"):
        facts.read_file(recipe)


@pytest.mark.filterwarnings("ignore:GPKG. bad application_id")
def test_a_database_that_is_not_a_geopackage_is_refused(make):
    import sqlite3

    path = make.path("plain.gpkg")
    with sqlite3.connect(path) as db:
        db.execute("create table damage (id integer primary key, damaged integer)")
        db.execute("insert into damage (damaged) values (1)")
    with pytest.raises(facts.UnreadableFile, match="could not be read: .*GeoPackage"):
        facts.read_file(path)


def test_a_file_that_gdal_reads_with_another_driver_than_its_name_promises_is_refused(make):
    # TopoJSON is JSON and names shape types, so its first bytes pass; GDAL reads it as TopoJSON
    topo = make.path("districts.json")
    topo.write_text(
        '{"type": "Topology", "arcs": [[[0, 0], [1, 1]]], "objects": {"a": '
        '{"type": "GeometryCollection", "geometries": [{"type": "LineString", "arcs": [0]}]}}}'
    )
    with pytest.raises(facts.UnreadableFile, match="reads as TopoJSON, not as GeoJSON"):
        facts.read_file(topo)


def test_every_listed_format_is_read_and_kml_is_named_as_not_read(make):
    assert one(make.buildings("b.fgb", n=60)).driver == "FlatGeobuf"
    as_json = make.path("b.json")
    as_json.write_bytes(make.buildings("b.geojson", n=60).read_bytes())
    assert one(as_json).driver == "GeoJSON"
    p = make.path("b.kml")
    p.write_bytes(b"whatever")
    with pytest.raises(facts.UnreadableFile, match="no reader for .kml"):
        facts.read_file(p)


@pytest.mark.parametrize("damage", ["encrypted", "deflate64", "crc"])
def test_a_zip_member_that_cannot_be_unpacked_is_a_refusal_not_a_crash(make, damage):
    with pytest.raises(facts.UnreadableFile, match="could not be read from the zip"):
        facts.read_file(make.csv_zip(f"{damage}.zip", damage=damage))


def test_an_undamaged_csv_in_a_zip_is_read(make):
    assert one(make.csv_zip("fine.zip")).kind == "points"


def test_coordinates_that_do_not_fit_the_stated_coordinate_system_are_refused(make):
    reason = "do not fit the coordinate system"
    with pytest.raises(facts.UnreadableFile, match=reason):
        facts.read_file(make.buildings("metres.gpkg", crs="EPSG:4326"))
    with pytest.raises(facts.UnreadableFile, match=reason):
        facts.read_file(make.points_in_metres_labelled_degrees("metres.geojson"))


@pytest.mark.parametrize(
    "member", ["/tmp/evil.geojson", "folder\\evil.geojson", "a/../../evil.geojson"]
)
def test_every_kind_of_unsafe_member_name_refuses_the_zip(make, member):
    with pytest.raises(facts.UnreadableFile, match="unsafe name"):
        facts.read_file(make.zip_with_member("bad.zip", member, b"{}"))


def test_a_zip_made_by_finder_is_read_without_its_mac_extras(make):
    lay = one(make.mac_zip("finder.zip"))
    assert (lay.kind, lay.rows) == ("building_polygons", 60)


def test_a_table_with_semicolons_between_columns_is_read(make):
    lay = one(make.semicolon_csv("euro.csv"))
    assert (lay.kind, lay.geometry) == ("points", {"Point": 30})
    assert [c.name for c in lay.columns] == ["longitude", "latitude", "damaged"]


def test_a_large_format_tiff_is_recognised_as_a_raster(tmp_path):
    for first in (b"II+\x00", b"MM\x00+"):
        p = tmp_path / "big.tif"
        p.write_bytes(first + b"\x00" * 64)
        assert one(p).kind == "raster"


def test_an_empty_layer_beside_a_full_one_is_not_reported_as_a_file_with_no_rows(make):
    layers = facts.read_file(make.two_layers_one_empty("two.gpkg"))
    assert sorted((lay.rows, lay.kind) for lay in layers) == [
        (0, "table"),
        (40, "building_polygons"),
    ]


def test_lines_are_named_as_lines_not_as_a_mix(make):
    lay = one(make.lines("roads.gpkg"))
    assert lay.kind == "other"
    assert "LineString" in lay.kind_rule and "mix" not in lay.kind_rule


def test_a_range_ignores_values_that_are_not_finite():
    scores = [0.0, float("inf"), float("-inf")] + [float(i) for i in range(1, 20)]
    col = facts.profile(pd.DataFrame({"score": scores}))[0]
    assert col.range == (0.0, 19.0)


# --- Parquet: read with pyarrow, never by GDAL -------------------------------------------------


def _gdal_was_asked(*args, **kwargs):
    raise AssertionError("GDAL was given a Parquet file")


def test_geoparquet_in_metres_is_read_as_buildings_with_its_extent_in_degrees(make, monkeypatch):
    path = make.geoparquet("b.parquet", make.buildings("_b.gpkg", n=60))
    monkeypatch.setattr(facts.pyogrio, "list_layers", _gdal_was_asked)
    monkeypatch.setattr(facts.pyogrio, "read_dataframe", _gdal_was_asked)
    lay = one(path)
    assert (lay.kind, lay.rows, lay.crs, lay.driver) == (
        "building_polygons",
        60,
        "EPSG:32619",
        "Parquet",
    )
    west, south, east, north = lay.extent
    assert -180 <= west < east <= 180 and -90 <= south < north <= 90


@pytest.mark.parametrize("content", ["geojson", "pointer"])
def test_a_file_named_parquet_that_is_not_parquet_is_refused_before_anything_parses_it(
    make, monkeypatch, content
):
    import geopandas
    import pyarrow.parquet

    def parser_was_asked(*args, **kwargs):
        raise AssertionError("a parser was given a file whose first bytes do not fit its name")

    for module, name in (
        (facts.pyogrio, "list_layers"),
        (pyarrow.parquet, "read_schema"),
        (pyarrow.parquet, "read_table"),
        (geopandas, "read_parquet"),
        (pd, "read_parquet"),
    ):
        monkeypatch.setattr(module, name, parser_was_asked)
    if content == "geojson":
        path = make.path("p.parquet")
        path.write_bytes(make.points("_p.geojson").read_bytes())
    else:
        path = make.pointer("p.parquet", make.decoy_csv())
    with pytest.raises(facts.UnreadableFile, match="named .parquet and does not start like"):
        facts.read_file(path)


@pytest.mark.parametrize(
    "cut, reason", [(100, "does not end like such a file"), (4, "encrypted Parquet file")]
)
def test_a_parquet_file_cut_short_or_encrypted_is_refused(make, cut, reason):
    whole = make.geoparquet("_whole.parquet", make.buildings("_b.gpkg")).read_bytes()
    path = make.path("b.parquet")
    path.write_bytes(whole[:-cut] + (b"PARE" if cut == 4 else b""))  # PARE: an encrypted footer
    with pytest.raises(facts.UnreadableFile, match=reason):
        facts.read_file(path)


def test_a_parquet_table_with_longitude_and_latitude_is_points_like_the_csv(make):
    lay = one(make.lonlat_parquet("pts.parquet", blank=5))
    csv = one(make.lonlat_csv("pts.csv", blank=5))
    assert (lay.kind, lay.geometry, lay.driver) == ("points", {"Point": 25}, "Parquet")
    assert (lay.crs, lay.shapes) == (csv.crs, csv.shapes)
    # a CSV keeps fewer digits than the binary value, so its extent differs in the last place
    assert lay.extent == pytest.approx(csv.extent, abs=1e-9)
    same = [(c.name, c.dtype, c.missing, c.distinct, c.values) for c in lay.columns]
    assert same == [(c.name, c.dtype, c.missing, c.distinct, c.values) for c in csv.columns]


def test_geoparquet_in_a_zip_reads_like_the_same_file_on_its_own(make):
    plain = make.geoparquet("buildings.parquet", make.buildings("_b.gpkg"))
    zipped = make.zip_with_member("g.zip", "buildings.parquet", plain.read_bytes())
    assert facts.read_file(zipped) == facts.read_file(plain)


def test_a_parquet_member_of_a_zip_is_under_the_size_guard(make):
    plain = make.geoparquet("buildings.parquet", make.buildings("_b.gpkg"))
    zipped = make.zip_with_member("g.zip", "buildings.parquet", plain.read_bytes())
    with pytest.raises(facts.UnreadableFile, match="larger than"):
        facts.read_file(zipped, max_member_bytes=10)


def test_a_geoparquet_with_no_rows_is_refused_like_any_empty_file(make):
    with pytest.raises(facts.UnreadableFile, match="holds no rows"):
        facts.read_file(make.geoparquet("e.parquet", make.buildings("_e.gpkg", n=0)))


@pytest.mark.parametrize("damage", ["zeroed inside", "nothing but its markers"])
def test_a_parquet_file_damaged_inside_is_a_refusal_not_a_crash(make, damage):
    whole = make.geoparquet("_whole.parquet", make.buildings("_b.gpkg")).read_bytes()
    path = make.path("b.parquet")
    if damage == "zeroed inside":  # pyarrow raises OSError: the footer cannot be decoded
        path.write_bytes(whole[:4] + b"\x00" * (len(whole) - 8) + whole[-4:])
    else:  # pyarrow raises ArrowInvalid, a ValueError
        path.write_bytes(b"PAR1PAR1")
    with pytest.raises(facts.UnreadableFile, match="could not be read: "):
        facts.read_file(path)


def test_shapes_stored_as_bytes_in_plain_parquet_are_refused_with_the_reason(make):
    with pytest.raises(facts.UnreadableFile, match="column geometry holds shapes.*'geo' metadata"):
        facts.read_file(make.wkb_parquet("w.parquet"))
