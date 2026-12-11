"""Place: a delivery's marked rows put on the event's reference buildings. Every building and row
is made here, in metres in the UTM zone of Caracas, then given to `place` in degrees, as the
generic step gives them."""

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point, Polygon, box

from gie.delivery import place

UTM = "EPSG:32619"
X0, Y0 = 730_000.0, 1_160_000.0


def street(n=10, gap=20.0, size=10.0):
    """n square buildings of `size` metres in a row, `gap` metres apart, named b00, b01, ..."""
    shapes = [
        box(X0 + (size + gap) * i, Y0, X0 + (size + gap) * i + size, Y0 + size) for i in range(n)
    ]
    ids = [f"b{i:02}" for i in range(n)]
    return gpd.GeoDataFrame({"id": ids}, geometry=shapes, crs=UTM).to_crs(4326)


def at(i, gap=20.0, size=10.0):
    """The square of building i of `street`, in metres."""
    x = X0 + (size + gap) * i
    return box(x, Y0, x + size, Y0 + size)


def rows(*items):
    """Delivered rows: each (mark, ref_id, shape in metres or None)."""
    return gpd.GeoDataFrame(
        {
            "row": list(range(len(items))),
            "damage": [m for m, _, _ in items],
            "ref_id": pd.Series([r for _, r, _ in items], dtype="object"),
        },
        geometry=gpd.GeoSeries([s for _, _, s in items], crs=UTM).to_crs(4326),
    )


def area(*polygons):
    return gpd.GeoDataFrame(geometry=gpd.GeoSeries(list(polygons), crs=UTM).to_crs(4326))


def flags(placed, column):
    b = placed.buildings
    return set(b.loc[b[column], "id"])


# Ids


def test_ids_join_when_enough_of_them_match():
    delivered = rows(
        *[("damaged" if i < 3 else "not_damaged", f"b{i:02}", None) for i in range(10)]
    )
    placed = place.place(delivered, None, street(), analysed="rows")
    assert placed.method == "ids"
    assert flags(placed, "damaged") == {"b00", "b01", "b02"}
    assert flags(placed, "analysed") == {f"b{i:02}" for i in range(10)}


def test_too_few_ids_fall_back_to_shapes_and_say_so():
    # 9 of 10 distinct ids are in the event's buildings: 90%, under 95%
    items = [("damaged", f"b{i:02}", at(i)) for i in range(9)] + [("damaged", "x99", at(9))]
    placed = place.place(rows(*items), None, street(), analysed="not_stated")
    assert placed.method == "shapes"
    assert any("90%" in note for note in placed.notes)
    assert flags(placed, "damaged") == {f"b{i:02}" for i in range(10)}


def test_too_few_ids_without_shapes_stop_with_the_share():
    items = [("damaged", f"b{i:02}", None) for i in range(9)] + [("damaged", "x99", None)]
    with pytest.raises(place.PlacementError, match="90%"):
        place.place(rows(*items), None, street(), analysed="not_stated")


def test_ids_join_against_the_event_set_not_the_buildings_near_the_shapes():
    # 18 rows with shapes and ids; 2 rows with ids only, whose buildings lie away from the shapes,
    # so the buildings near the delivery hold 18 of the 20: the event's set holds all 20
    whole = street(n=20)
    near = whole.iloc[:18]
    items = [("damaged", f"b{i:02}", at(i)) for i in range(18)]
    items += [("damaged", "b18", None), ("damaged", "b19", None)]
    placed = place.place(
        rows(*items), None, near, analysed="not_stated", known_ids=set(whole["id"])
    )
    assert placed.method == "ids" and placed.notes == ()
    assert flags(placed, "damaged") == set(whole["id"])
    assert placed.rows_unmatched == {}


def test_exactly_95_percent_of_ids_is_enough():
    items = [("damaged", f"b{i:02}", None) for i in range(19)] + [("damaged", "x99", None)]
    placed = place.place(rows(*items), None, street(n=19), analysed="not_stated")
    assert placed.method == "ids"  # 19 of 20 distinct ids: 95%, not fewer
    assert placed.rows_unmatched == {"damaged": 1}


# Polygons


def test_a_polygon_lands_on_the_building_holding_its_inside_point():
    placed = place.place(rows(("damaged", None, at(3))), None, street(), analysed="not_stated")
    assert placed.method == "shapes"
    assert flags(placed, "damaged") == {"b03"}


def test_a_polygon_counts_no_neighbour_it_only_touches():
    joined = street(n=2, gap=0.0)  # two buildings sharing a wall
    placed = place.place(
        rows(("damaged", None, at(0, gap=0.0))), None, joined, analysed="not_stated"
    )
    assert flags(placed, "damaged") == {"b00"}


def test_a_polygon_whose_inside_point_falls_between_buildings_is_unmatched():
    across = box(X0 + 35, Y0 + 2, X0 + 65, Y0 + 8)  # from inside b01, over the gap, into b02
    gap_rows = rows(("damaged", None, across), ("damaged", None, at(5)))
    placed = place.place(gap_rows, None, street(), analysed="not_stated")
    assert flags(placed, "damaged") == {"b05"}
    assert placed.rows_unmatched == {"damaged": 1}


# Points


@pytest.mark.parametrize("metres, snaps", [(19.99, True), (20.0, True), (20.01, False)])
def test_a_point_within_20_m_snaps_and_beyond_does_not(metres, snaps):
    lone = street(n=1)
    point = Point(X0 + 10 + metres, Y0 + 5)  # east of the building's east wall
    delivered = rows(("damaged", None, point), ("damaged", None, Point(X0 + 5, Y0 + 5)))
    placed = place.place(delivered, None, lone, analysed="not_stated")
    assert placed.method == "points"
    assert placed.rows_matched == {"damaged": 2 if snaps else 1}


def test_a_point_goes_to_the_nearest_of_two_buildings():
    two = street(n=2, gap=30.0)  # b00 from x 0 to 10, b01 from 40 to 50
    placed = place.place(
        rows(("damaged", None, Point(X0 + 28, Y0 + 5))), None, two, analysed="not_stated"
    )
    assert flags(placed, "damaged") == {"b01"}  # 12 m from b01, 18 m from b00


# Several rows on one building


def test_damaged_wins_on_one_building():
    delivered = rows(
        ("not_damaged", None, at(1)),
        ("damaged", None, at(1)),
        ("not_assessed", None, at(2)),
        ("not_damaged", None, at(2)),
    )
    placed = place.place(delivered, None, street(), analysed="rows")
    assert flags(placed, "damaged") == {"b01"}
    assert flags(placed, "analysed") == {"b01", "b02"}


def test_each_matched_building_carries_its_winning_mark():
    delivered = rows(
        ("not_damaged", None, at(1)),
        ("damaged", None, at(1)),
        ("not_assessed", None, at(2)),
        ("not_damaged", None, at(2)),
        ("not_assessed", None, at(3)),
    )
    whole = box(X0 - 5, Y0 - 5, X0 + 300, Y0 + 15)  # an area over every building
    placed = place.place(delivered, area(whole), street(), analysed="area_file")
    marks = placed.buildings.set_index("id")["mark"]
    assert (marks["b01"], marks["b02"], marks["b03"]) == ("damaged", "not_damaged", "not_assessed")
    assert marks.drop(["b01", "b02", "b03"]).isna().all()  # analysed by the area only


# What was analysed


def test_the_area_file_gives_the_analysed_buildings_by_centroid():
    around = Polygon(
        [(X0 - 5, Y0 - 5), (X0 + 75, Y0 - 5), (X0 + 75, Y0 + 15), (X0 - 5, Y0 + 15)],
        holes=[[(X0 + 28, Y0 - 2), (X0 + 42, Y0 - 2), (X0 + 42, Y0 + 12), (X0 + 28, Y0 + 12)]],
    )  # b00 to b02, with a hole over b01
    apart = at(5).buffer(3)
    placed = place.place(
        rows(("damaged", None, at(0))), area(around, apart), street(), analysed="area_file"
    )
    assert flags(placed, "analysed") == {"b00", "b02", "b05"}
    assert flags(placed, "damaged") == {"b00"}
    # only b00 had a row on it: the others are analysed by the area, not by the delivery's rows
    assert flags(placed, "matched") == {"b00"}


def test_the_rows_give_the_analysed_buildings():
    delivered = rows(("damaged", None, at(0)), ("not_damaged", None, at(4)))
    placed = place.place(delivered, None, street(), analysed="rows")
    assert flags(placed, "analysed") == {"b00", "b04"}


def test_not_stated_gives_no_analysed_buildings():
    delivered = rows(("damaged", None, at(0)), ("not_damaged", None, at(4)))
    placed = place.place(delivered, None, street(), analysed="not_stated")
    assert flags(placed, "analysed") == set()
    assert flags(placed, "damaged") == {"b00"}


def test_a_building_with_only_not_assessed_rows_is_not_analysed():
    whole = box(X0 - 5, Y0 - 5, X0 + 300, Y0 + 15)  # an area over every building
    delivered = rows(("not_assessed", None, at(2)), ("damaged", None, at(3)))
    placed = place.place(delivered, area(whole), street(), analysed="area_file")
    assert "b02" not in flags(placed, "analysed")
    assert flags(placed, "analysed") == {f"b{i:02}" for i in range(10)} - {"b02"}


# Nothing found, and the counts


def test_nothing_matched_stops_with_a_reason():
    delivered = rows(*[("damaged", None, at(i)) for i in range(3)])
    # the same shapes one degree east, about 100 km away: as if the file's coordinates were wrong
    delivered["geometry"] = delivered.geometry.translate(xoff=1.0)
    with pytest.raises(place.PlacementError, match="none of the 3 rows"):
        place.place(delivered, None, street(), analysed="not_stated")


def test_matched_and_unmatched_rows_are_counted_by_mark():
    delivered = rows(
        ("damaged", None, at(0)),
        ("damaged", None, at(1)),
        ("not_damaged", None, at(2)),
        ("not_assessed", None, box(X0 + 12, Y0 + 2, X0 + 18, Y0 + 8)),  # in the gap
    )
    placed = place.place(delivered, None, street(), analysed="rows")
    assert placed.rows_matched == {"damaged": 2, "not_damaged": 1}
    assert placed.rows_unmatched == {"not_assessed": 1}
