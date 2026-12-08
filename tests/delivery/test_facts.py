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
        ("broken.gpkg", b"this is not what its name says", "could not be read: "),
        ("broken.zip", b"this is not what its name says", "could not be read as a zip: "),
        ("scene.tif", b"this is not what its name says", "does not start like one"),
        ("empty.csv", b"", "could not be read as a table: "),
    ],
)
def test_a_damaged_file_is_refused_with_the_reason(tmp_path, name, content, reason):
    p = tmp_path / name
    p.write_bytes(content)
    with pytest.raises(facts.UnreadableFile, match=reason):
        facts.read_file(p)


def test_whole_numbers_stored_as_decimals_are_listed_without_the_decimal_point():
    col = facts.profile(pd.DataFrame({"damaged": [0.0, 1.0, None, 1.0]}))[0]
    assert (col.values, col.missing) == ({"1": 2, "0": 1}, 1)
