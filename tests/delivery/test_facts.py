"""What is in a file: its layers, its columns, and what kind of file it is. Every file is a
small one made by the builders in conftest.py."""

import json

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
        (pyarrow.parquet, "ParquetFile"),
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
def test_a_parquet_file_damaged_inside_is_refused_with_a_plain_reason(make, damage):
    whole = make.geoparquet("_whole.parquet", make.buildings("_b.gpkg")).read_bytes()
    path = make.path("b.parquet")
    if damage == "zeroed inside":  # pyarrow raises an OSError with no errno: undecodable footer
        path.write_bytes(whole[:4] + b"\x00" * (len(whole) - 8) + whole[-4:])
    else:  # pyarrow raises ArrowInvalid
        path.write_bytes(b"PAR1PAR1")
    with pytest.raises(facts.UnreadableFile) as refused:
        facts.read_file(path)
    assert str(refused.value) == "could not be read: the Parquet file is damaged or incomplete"


def test_shapes_stored_as_bytes_in_plain_parquet_are_refused_with_the_reason(make):
    with pytest.raises(facts.UnreadableFile, match="column geometry holds shapes.*'geo' metadata"):
        facts.read_file(make.wkb_parquet("w.parquet"))


# --- Parquet: what a provider's file must not be able to do -------------------------------------


def test_a_disk_error_while_reading_parquet_is_raised_not_blamed_on_the_provider(make, monkeypatch):
    import errno

    import pyarrow.parquet

    path = make.lonlat_parquet("pts.parquet")

    def the_disk_fails(*args, **kwargs):
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(pyarrow.parquet, "ParquetFile", the_disk_fails)
    monkeypatch.setattr(pyarrow.parquet, "read_schema", the_disk_fails)
    with pytest.raises(OSError) as raised:
        facts.read_file(path)
    assert raised.value.errno == errno.EIO


@pytest.mark.parametrize(
    "error, outcome",
    [
        ("ArrowNotImplementedError", "it uses a Parquet feature this reader does not have"),
        ("ArrowTypeError", "the Parquet file is damaged or incomplete"),
        ("ArrowMemoryError", MemoryError),
    ],
)
def test_what_pyarrow_raises_is_a_refusal_only_when_it_is_about_the_file(
    make, monkeypatch, error, outcome
):
    import pyarrow as pa
    import pyarrow.parquet

    path = make.lonlat_parquet("pts.parquet")

    def pyarrow_says(*args, **kwargs):
        raise getattr(pa, error)("what pyarrow says, with its own internals")

    monkeypatch.setattr(pyarrow.parquet, "ParquetFile", pyarrow_says)
    if isinstance(outcome, str):
        with pytest.raises(facts.UnreadableFile) as refused:
            facts.read_file(path)
        assert outcome in str(refused.value) and "internals" not in str(refused.value)
    else:  # this machine ran out of memory: not the provider's doing
        with pytest.raises(outcome):
            facts.read_file(path)


def test_two_columns_of_one_name_are_refused_with_a_plain_reason(make):
    path = make.parquet("dup.parquet", [("damaged", [0, 1] * 15), ("damaged", [1, 0] * 15)])
    with pytest.raises(facts.UnreadableFile) as refused:
        facts.read_file(path)
    assert str(refused.value) == "more than one column is named damaged"


def _pandas_metadata(case: str) -> str:
    """The "pandas" metadata pandas writes for `parquet`'s two columns, damaged as named."""
    if case == "empty":
        return "{}"
    columns = [
        {"name": n, "field_name": n, "pandas_type": "float64", "numpy_type": "float64"}
        for n in ("longitude", "latitude")
    ]
    metadata = {"index_columns": [], "column_indexes": [], "columns": columns}
    if case == "bad numpy_type":
        columns[0]["numpy_type"] = "garbage"
    else:  # a bad RangeIndex
        metadata["index_columns"] = [{"kind": "range", "name": None, "start": "a", "stop": 1}]
    return json.dumps(metadata)


@pytest.mark.parametrize("case", ["bad numpy_type", "bad RangeIndex", "empty"])
def test_pandas_metadata_in_a_parquet_file_is_never_applied(make, case):
    lay = one(make.parquet("p.parquet", metadata={"pandas": _pandas_metadata(case)}))
    assert (lay.kind, lay.geometry) == ("points", {"Point": 30})


@pytest.mark.parametrize("stored", [b'{"subtype": "int64", "closed": "bogus"}', b"{}"])
def test_a_pandas_interval_column_with_bad_metadata_reads_as_its_stored_values(make, stored):
    import contextlib

    import pyarrow as pa
    from pandas.core.arrays.arrow.extension_types import ArrowIntervalType

    # pandas registers its interval type once anything imports its Arrow support: make sure it
    # is registered here, as it would be in a process that had read Parquet with pandas before
    with contextlib.suppress(pa.ArrowKeyError):  # registered already
        pa.register_extension_type(ArrowIntervalType(pa.int64(), "left"))
    storage = pa.struct([("left", pa.int64()), ("right", pa.int64())])
    extension = {b"ARROW:extension:name": b"pandas.interval", b"ARROW:extension:metadata": stored}
    values = pa.array([{"left": i, "right": i + 1} for i in range(30)], storage)
    lay = one(make.parquet("iv.parquet", [(pa.field("span", storage, metadata=extension), values)]))
    assert lay.kind == "points" and "span" in {c.name for c in lay.columns}


def _points_geo(**changes) -> dict:
    """GeoParquet metadata for `points_geoparquet`'s column, with these keys of its entry set."""
    column = {"encoding": "WKB", "geometry_types": ["Point"], **changes}
    return {"version": "1.1.0", "primary_column": "geometry", "columns": {"geometry": column}}


DEEP = '{"a": ' * 5000 + "1" + "}" * 5000


@pytest.mark.parametrize(
    "geo, shapes, reason",
    [
        ("[1]", None, "its GeoParquet metadata is not a JSON object"),
        (
            json.dumps(_points_geo(crs={"members": [1]})),
            None,
            "the coordinate system the file states cannot be understood",
        ),
        (
            json.dumps(_points_geo(crs="DEEP")).replace('"DEEP"', DEEP),
            None,
            "its GeoParquet metadata is nested too deeply",
        ),
        (
            json.dumps(_points_geo(encoding="point")),
            None,
            "the shapes are stored in the encoding 'point', which this reader does not read yet",
        ),
        (json.dumps(_points_geo()), "integers", "said to hold shapes as WKB, but it holds int64"),
        (json.dumps(_points_geo()), "not WKB", "said to hold shapes as WKB, and some are not WKB"),
        (
            json.dumps({**_points_geo(), "primary_column": "nowhere"}),
            None,
            "does not name a column of the file",
        ),
        (
            json.dumps({**_points_geo(), "columns": {"geometry": 5}}),
            None,
            "does not describe the column geometry",
        ),
        (json.dumps(_points_geo(crs=None)), None, "the file states no coordinate system"),
        ('{"primary_column": ', None, "its GeoParquet metadata is not valid JSON"),
        (
            json.dumps(_points_geo(crs="DEEP")).replace('"DEEP"', '{"a": ' * 100 + "1" + "}" * 100),
            None,
            "its GeoParquet metadata is nested too deeply",
        ),
        (
            json.dumps({**_points_geo(), "padding": "x" * 2**20}),
            None,
            "its GeoParquet metadata is larger than 1,048,576 bytes",
        ),
        ("[" * 400_000 + "]" * 400_000, None, "its GeoParquet metadata is nested too deeply"),
    ],
    ids=[
        "not an object",
        "crs not understood",
        "crs nested deeply",
        "point encoding",
        "WKB on integers",
        "bytes that are not WKB",
        "no such column",
        "column not described",
        "crs null",
        "not JSON",
        "crs nested 100 deep",
        "metadata over 1 MiB",
        "nested past what the JSON parser takes",
    ],
)
def test_geoparquet_metadata_that_does_not_hold_together_is_refused_with_the_reason(
    make, geo, shapes, reason
):
    import pyarrow as pa

    if shapes == "integers":
        shapes = pa.array(list(range(30)), pa.int64())
    elif shapes == "not WKB":
        shapes = pa.array([b"\x01\x02"] * 30, pa.binary())
    with pytest.raises(facts.UnreadableFile, match=reason):
        facts.read_file(make.points_geoparquet("g.parquet", geo, shapes))


def test_geoparquet_with_no_crs_key_is_in_crs84_as_the_standard_says(make):
    lay = one(make.points_geoparquet("g.parquet", _points_geo()))
    assert (lay.kind, lay.crs) == ("points", "OGC:CRS84")


@pytest.mark.parametrize("stored", ["large_binary", "binary_view"])
def test_wkb_stored_as_any_of_arrows_binary_types_is_read(make, stored):
    import pyarrow as pa
    import shapely
    from shapely.geometry import Point

    points = [Point(-66.93 + 0.001 * i, 10.49) for i in range(30)]
    shapes = pa.array(list(shapely.to_wkb(points)), getattr(pa, stored)())
    lay = one(make.points_geoparquet("g.parquet", _points_geo(), shapes))
    assert (lay.kind, lay.geometry) == ("points", {"Point": 30})


def _bogus_time_zone(make):
    import pyarrow as pa

    seen = pa.array([1_700_000_000_000_000] * 30, pa.timestamp("us", tz="Bogus/Zone"))
    return make.parquet("tz.parquet", [("seen", seen)])


def test_an_unknown_time_zone_is_refused_when_this_machine_knows_the_time_zones(make, monkeypatch):
    import zoneinfo

    monkeypatch.setattr(zoneinfo, "available_timezones", lambda: {"UTC"})
    with pytest.raises(facts.UnreadableFile, match="states a time zone that does not exist"):
        facts.read_file(_bogus_time_zone(make))


def test_an_unknown_time_zone_is_raised_when_this_machine_has_no_time_zone_database(
    make, monkeypatch
):
    import zoneinfo

    monkeypatch.setattr(zoneinfo, "available_timezones", set)
    with pytest.raises(zoneinfo.ZoneInfoNotFoundError):
        facts.read_file(_bogus_time_zone(make))


NOT_ITS_TYPE = (
    "could not be read: a column holds values that do not fit its type, such as text that is "
    "not valid UTF-8 or a time of day past 24 hours"
)
OUT_OF_RANGE = (
    "could not be read: a column holds a value that cannot be converted, such as a date after "
    "the year 9999"
)


@pytest.mark.parametrize(
    "case, reason",
    [("text not UTF-8", NOT_ITS_TYPE), ("time past 24 h", NOT_ITS_TYPE), ("date", OUT_OF_RANGE)],
)
def test_values_that_do_not_fit_their_type_are_refused_with_a_plain_reason(make, case, reason):
    import pyarrow as pa

    if case == "text not UTF-8":
        column = pa.array([b"\xff\xfe"] * 30, pa.binary()).view(pa.string())
    elif case == "time past 24 h":
        column = pa.array([10**12] * 30, pa.int64()).cast(pa.time64("us"))
    else:  # a date some five million years ahead
        column = pa.array([2**31 - 1] * 30, pa.int32()).cast(pa.date32())
    with pytest.raises(facts.UnreadableFile) as refused:
        facts.read_file(make.parquet("v.parquet", [("value", column)]))
    assert str(refused.value) == reason


def test_parquet_that_unpacks_past_the_budget_is_refused_alone_and_in_a_zip(make):
    import pyarrow as pa

    path = make.parquet("bomb.parquet", [("note", pa.array(["a" * 100_000] * 30))])
    assert path.stat().st_size < 50_000  # small on disk, about 3 MB once decoded
    zipped = make.zip_with_member("bomb.zip", "bomb.parquet", path.read_bytes())
    for target in (path, zipped):
        with pytest.raises(facts.UnreadableFile, match="unpacks to more than 1 MB of data"):
            facts.read_file(target, max_decoded_bytes=2**20)


@pytest.mark.parametrize("suffix", [".csv", ".parquet"])
def test_values_longer_than_200_characters_are_not_listed(make, suffix):
    frame = pd.DataFrame({"note": ["n" * 201] * 30, "short": ["s" * 200] * 30})
    path = make.path(f"t{suffix}")
    if suffix == ".csv":
        frame.to_csv(path, index=False)
    else:
        frame.to_parquet(path, index=False)
    col = {c.name: c for c in one(path).columns}
    assert (col["note"].values, col["note"].distinct) == (None, 1)
    assert col["short"].values == {"s" * 200: 30}


# Frames: the rows of a file, opened by the same code that gives its facts, for the generic step.


@pytest.mark.parametrize("fmt", ["gpkg", "geoparquet"])
def test_frames_returns_a_file_in_metres_in_degrees(make, fmt):
    path = make.buildings("b.gpkg", n=60)  # stored in UTM metres
    if fmt == "geoparquet":
        path = make.geoparquet("b.parquet", path)
    (frame,) = facts.frames(path)
    assert frame.name == one(path).name
    assert frame.frame.crs.to_epsg() == 4326
    assert len(frame.frame) == 60
    west, south, east, north = frame.frame.total_bounds
    assert -67.0 < west < east < -66.8 and 10.4 < south < north < 10.6


def test_frames_returns_csv_points_from_the_same_columns_the_facts_use(make):
    (frame,) = facts.frames(make.lonlat_csv("p.csv", n=30, blank=2))
    rows = frame.frame
    assert rows.crs.to_epsg() == 4326 and len(rows) == 30
    assert rows.geometry.isna().sum() == 2  # a row with no coordinates keeps its row, not a shape
    shaped = rows[rows.geometry.notna()]
    assert (shaped.geometry.x == shaped["longitude"]).all()
    assert (shaped.geometry.y == shaped["latitude"]).all()


def test_frames_of_a_table_without_coordinates_is_a_plain_table(make):
    (frame,) = facts.frames(make.plain_csv("t.csv"))
    assert not hasattr(frame.frame, "geometry")
    assert list(frame.frame["district"]) == ["north", "south", "east"]


def test_frames_of_a_zip_member_equal_the_member_on_its_own(make):
    alone = make.buildings("b.gpkg", n=20)
    zipped = make.zip_with_member("z.zip", "inner/b.gpkg", alone.read_bytes())
    (a,), (z,) = facts.frames(alone), facts.frames(zipped)
    assert (z.name, z.driver) == (a.name, a.driver)
    assert list(z.frame.geometry.to_wkb()) == list(a.frame.geometry.to_wkb())
    assert list(z.frame["row"]) == list(a.frame["row"])


@pytest.mark.parametrize("case", ["pointer", "geojson_named_parquet", "cut_parquet", "no_rows"])
def test_frames_refuses_what_read_file_refuses(make, case):
    if case == "pointer":
        path = make.pointer("p.geojson", make.decoy_csv())
    elif case == "geojson_named_parquet":
        path = make.path("p.parquet")
        path.write_bytes(make.points("_p.geojson").read_bytes())
    elif case == "cut_parquet":
        whole = make.geoparquet("_w.parquet", make.buildings("_b.gpkg")).read_bytes()
        path = make.path("c.parquet")
        path.write_bytes(whole[:-100])
    else:  # a refusal made after the file is open, when its facts are taken
        path = make.path("empty.csv")
        path.write_text("district,total\n")
    with pytest.raises(facts.UnreadableFile) as by_facts:
        facts.read_file(path)
    with pytest.raises(facts.UnreadableFile) as by_frames:
        facts.frames(path)
    assert str(by_frames.value) == str(by_facts.value)
