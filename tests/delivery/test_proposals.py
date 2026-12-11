"""What the reader proposes and what it refuses, from facts alone. Layers are built by hand:
no file is read here."""

from gie.delivery import facts, proposals


def col(name, values=None, range=None, unique=False, id_like_share=0.0):
    return facts.Column(
        name=name,
        dtype="object",
        missing=0,
        distinct=len(values) if values is not None else 99,
        values=values,
        range=range,
        unique=unique,
        id_like_share=id_like_share,
    )


def layer(kind="building_polygons", columns=()):
    return facts.Layer(
        name="layer",
        driver="GPKG",
        crs="EPSG:4326",
        rows=12,
        extent=(-67.0, 10.0, -66.9, 10.1),
        geometry={"Polygon": 12},
        columns=tuple(columns),
        kind=kind,
        kind_rule="a mix of shapes: LineString, Polygon" if kind == "other" else "by hand",
        shapes={},
    )


def test_one_column_that_fits_is_proposed_with_a_mark_for_every_value():
    d = proposals.damage(
        layer(columns=[col("damaged", values={"0": 9, "1": 3}), col("height", range=(2, 40))])
    )
    assert (d.mode, d.column, d.marks) == (
        "values",
        "damaged",
        {"0": "not_damaged", "1": "damaged"},
    )
    assert "only column" in d.rule


def test_words_for_no_damage_and_for_not_assessed_are_marked_and_the_rest_is_damaged():
    values = {"No visible damage": 5, "Destroyed": 2, "Possible": 1, "cloud cover": 4, "unknown": 1}
    d = proposals.damage(layer(columns=[col("damage_class", values=values)]))
    assert d.marks == {
        "No visible damage": "not_damaged",
        "Destroyed": "damaged",
        "Possible": "damaged",
        "cloud cover": "not_assessed",
        "unknown": "not_assessed",
    }


def test_a_count_of_votes_named_damaged_is_a_score_that_needs_a_threshold():
    d = proposals.damage(layer(columns=[col("damaged", range=(0, 18))]))
    assert (d.mode, d.column, d.marks) == ("threshold", "damaged", None)


def test_three_alternative_flags_leave_the_choice_open():
    names = ("damaged_default", "damaged_high_precision", "damaged_high_recall")
    d = proposals.damage(layer(columns=[col(n, values={"0": 5, "1": 5}) for n in names]))
    assert (d.mode, d.column) == ("open", None)
    assert d.candidates == names


def test_no_column_that_fits_proposes_that_every_row_is_damaged():
    d = proposals.damage(layer(columns=[col("height", range=(2, 40)), col("name", values=None)]))
    assert (d.mode, d.column, d.candidates) == ("every_row", None, ())


def test_a_weak_name_is_used_only_when_no_strong_one_exists():
    cols = [col("label", values={"a": 1, "b": 2}), col("dmg", values={"0": 1, "1": 2})]
    assert proposals.damage(layer(columns=cols)).column == "dmg"
    assert proposals.damage(layer(columns=cols[:1])).column == "label"


def test_a_column_with_nothing_in_it_or_with_free_text_is_never_the_damage_column():
    empty = col("damage", values={})  # every value missing
    free_text = col("damage_notes", values=None)  # many distinct texts: no list, no range
    assert proposals.damage(layer(columns=[empty, free_text])).mode == "every_row"


def test_reference_ids_need_the_name_the_shape_and_no_repeats():
    good = col("id", unique=True, id_like_share=1.0)
    assert proposals.reference_ids(layer(columns=[good]))[0] == "id"
    for bad in (
        col("id", unique=False, id_like_share=1.0),
        col("id", unique=True, id_like_share=0.5),
        col("note", unique=True, id_like_share=1.0),
    ):
        assert proposals.reference_ids(layer(columns=[bad]))[0] is None


def test_the_event_is_proposed_only_when_exactly_one_that_takes_deliveries_overlaps(events):
    proposed, choices, _ = proposals.event_for((-67.0, 10.0, -66.9, 10.1), events)
    assert (proposed, choices) == ("open-a", ("open-a", "open-b"))  # the closed one is no choice
    assert proposals.event_for((50.0, 50.0, 51.0, 51.0), events)[0] is None  # overlaps none
    assert proposals.event_for((-180.0, -90.0, 180.0, 90.0), events)[0] is None  # overlaps two
    assert proposals.event_for(None, events)[:2] == (None, ("open-a", "open-b"))  # no extent


def test_refusals_come_with_a_reason_for_the_provider():
    assert proposals.refusal((layer(),)) is None
    assert "not built yet" in proposals.refusal((layer(kind="raster"),))[0]
    cells = proposals.refusal((layer(kind="cells"),))[0]
    assert "grid cells" in cells and "markers of one size" in cells
    lines = facts.Layer("l", "GPKG", "EPSG:4326", 3, None, {"LineString": 3}, (), "other", "x", {})
    assert proposals.refusal((lines,))[0].endswith(
        "A delivery has to be points or outlines of buildings"
    )
    assert "a few large areas" in proposals.refusal((layer(kind="areas"),))[0]
    assert "a mix of shapes: LineString, Polygon" in proposals.refusal((layer(kind="other"),))[0]
    assert "2 layers" in proposals.refusal((layer(), layer()))[0]
    totals = layer(kind="table", columns=[col("total", range=(0, 9))])
    assert "neither coordinates nor ids" in proposals.refusal((totals,))[0]
    with_ids = layer(kind="table", columns=[col("id", unique=True, id_like_share=1.0)])
    assert proposals.refusal((with_ids,)) is None


def test_an_area_file_is_known_by_its_name_and_must_cover_the_product():
    assert proposals.is_area_name("valid_area_mask.geojson")
    assert not proposals.is_area_name("buildings.gpkg")
    assert proposals.covers((-67.1, 9.9, -66.8, 10.2), (-67.0, 10.0, -66.9, 10.1))
    assert not proposals.covers((-67.0, 10.0, -66.95, 10.1), (-67.0, 10.0, -66.9, 10.1))
