"""`delivery.py process`: one delivery from its specification to its facts, by hand. Storage is
replaced by small fixtures; normalising runs in the real separate process."""

import importlib.util
import json
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from gie.events import Event
from tests.delivery.test_normalise import spec_for, values

SCRIPT = Path(__file__).resolve().parents[2] / "pipelines" / "delivery.py"
EVENT = Event("open-a", "Open A", "earthquake", "2026-06-24", ["VE"], [-68, 9, -66, 11], "active")


@pytest.fixture
def delivery():
    spec = importlib.util.spec_from_file_location("delivery_process", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def storage(delivery, make, monkeypatch):
    """The event's reference buildings are the squares `make.buildings` draws (60 of them), in one
    region, `distrito_capital`; one admin unit covers them all."""
    squares = gpd.read_file(make.buildings("_reference.gpkg", n=60)).to_crs(4326)
    reference = gpd.GeoDataFrame(
        {"id": [f"g{i:02}" for i in range(60)]}, geometry=squares.geometry, crs=4326
    )
    whole = box(*reference.total_bounds).buffer(0.01)
    admin = gpd.GeoDataFrame(
        {
            "adm0_id": ["VE"],
            "adm0_name": ["Venezuela"],
            "adm1_id": ["VE24"],
            "adm1_name": ["Distrito Capital"],
        },
        geometry=[whole],
        crs=4326,
    )
    held = {"regions": {"distrito_capital"}}
    monkeypatch.setattr(delivery, "load_event", lambda event_id: EVENT)
    monkeypatch.setattr(delivery, "load_reference", lambda event: (reference, held["regions"]))
    monkeypatch.setattr(delivery, "load_admin", lambda event: (admin, admin))
    return held


def run_process(delivery, make, tmp_path, *, sha256=None, located=None):
    grades = ["a", "b"] * 30
    path = make.buildings("b.gpkg", n=60, columns={"grade": grades})
    spec = spec_for(path, values("grade", damaged=["a"], not_damaged=["b"]))
    spec["event"] = "open-a"
    spec["analysed"] = {"mode": "rows"}
    if sha256:
        spec["file"]["sha256"] = sha256
    spec_file = tmp_path / "spec.json"
    spec_file.write_text(json.dumps(spec))
    out = tmp_path / "out"
    args = ["process", "--spec", str(spec_file), "--file", str(path), "--source", "some_org"]
    if located:
        args += ["--located", str(located)]
    return delivery.main([*args, "--out", str(out)]), out


def test_process_writes_the_three_outputs(delivery, make, tmp_path, storage):
    code, out = run_process(delivery, make, tmp_path)
    assert code == 0
    summary = json.loads((out / "summary.json").read_text())
    assert summary["rows_matched"] == {"damaged": 30, "not_damaged": 30}
    assert (summary["buildings_damaged"], summary["buildings_analysed"]) == (30, 60)
    buildings = pd.read_parquet(out / "buildings.parquet")
    assert int(buildings["damaged"].sum()) == 30
    facts = pd.read_parquet(out / "facts.parquet")
    unit = facts[(facts.unit_type == "adm1") & (facts.unit_id == "VE24")].set_index("metric")
    assert unit.loc["exposed_buildings", "value"] == 60
    assert unit.loc["damaged_detected", "value"] == 30
    assert set(facts["source"]) == {"some_org"}


def test_process_stops_with_the_reason_when_the_file_changed(
    delivery, make, tmp_path, storage, capsys
):
    code, out = run_process(delivery, make, tmp_path, sha256="00" * 32)
    assert code == 1
    assert "changed since it was read" in capsys.readouterr().err
    assert not (out / "facts.parquet").exists()


def test_process_names_the_missing_regions(delivery, make, tmp_path, storage, capsys):
    storage["regions"] = set()  # the event's set holds no region yet
    code, out = run_process(delivery, make, tmp_path)
    assert code == 1
    assert "distrito_capital" in capsys.readouterr().err
    assert not (out / "facts.parquet").exists()


def test_ids_are_matched_against_the_events_whole_set(
    delivery, make, tmp_path, storage, monkeypatch
):
    # 18 rows with shapes and ids, and 2 rows with ids only, whose buildings stand about 5 km away
    # from the others: outside the buildings near the shapes, inside the event's set
    reference, regions = delivery.load_reference(EVENT)
    far = reference.iloc[:2].copy()
    far["id"] = ["f00", "f01"]
    far["geometry"] = far.geometry.translate(xoff=0.05)
    whole = pd.concat([reference, far], ignore_index=True)
    monkeypatch.setattr(delivery, "load_reference", lambda event: (whole, regions))
    ids = ["f00", "f01"] + [f"g{i:02}" for i in range(2, 20)]
    path = make.buildings("ids.gpkg", n=20, missing=2, columns={"grade": ["a"] * 20, "ref": ids})
    spec = spec_for(path, values("grade", damaged=["a"]), ids={"column": "ref"})
    spec_file = tmp_path / "spec.json"
    spec_file.write_text(json.dumps(spec))
    out = tmp_path / "out"
    args = ["process", "--spec", str(spec_file), "--file", str(path), "--source", "some_org"]
    assert delivery.main([*args, "--out", str(out)]) == 0
    summary = json.loads((out / "summary.json").read_text())
    assert (summary["method"], summary["rows_unmatched"]) == ("ids", {})
    assert summary["buildings_damaged"] == 20


def with_one_more_building(delivery, monkeypatch):
    """The event's reference set, then the same set with one building more (g99, about 330 m
    north of the others, in the same admin unit)."""
    reference, regions = delivery.load_reference(EVENT)
    extra = reference.iloc[:1].copy()
    extra["id"] = ["g99"]
    extra["geometry"] = extra.geometry.translate(yoff=0.003)
    grown = pd.concat([reference, extra], ignore_index=True)
    monkeypatch.setattr(delivery, "load_reference", lambda event: (grown, regions))


def exposed(out):
    facts = pd.read_parquet(out / "facts.parquet")
    unit = facts[(facts.unit_type == "adm1") & (facts.unit_id == "VE24")].set_index("metric")
    return unit.loc["exposed_buildings", "value"]


def test_a_located_set_made_from_another_reference_set_is_made_again(
    delivery, make, tmp_path, storage, monkeypatch, capsys
):
    assert run_process(delivery, make, tmp_path)[0] == 0
    with_one_more_building(delivery, monkeypatch)
    code, out = run_process(delivery, make, tmp_path)
    assert code == 0
    assert exposed(out) == 61  # not the 60 of the located set kept from the first run
    assert "another reference set" in capsys.readouterr().err


def test_a_named_located_file_from_another_set_stops_and_is_left_as_it_was(
    delivery, make, tmp_path, storage, monkeypatch, capsys
):
    named = tmp_path / "kept" / "located.parquet"
    code, out = run_process(delivery, make, tmp_path, located=named)
    assert code == 0
    before = named.read_bytes()
    with_one_more_building(delivery, monkeypatch)
    code, out = run_process(delivery, make, tmp_path, located=named)
    assert code == 2
    assert "another reference set" in capsys.readouterr().err
    assert named.read_bytes() == before
    assert not (out / "facts.parquet").exists()


def test_a_placed_building_the_located_set_lacks_is_an_error_not_a_refusal(
    delivery, make, tmp_path, storage, monkeypatch, capsys
):
    real = delivery._located
    monkeypatch.setattr(
        delivery, "_located", lambda *a, **k: real(*a, **k).iloc[5:].reset_index(drop=True)
    )
    code, out = run_process(delivery, make, tmp_path)
    assert code == 2
    assert "error, not a refusal" in capsys.readouterr().err
    assert not (out / "facts.parquet").exists()


def test_a_stopped_run_leaves_no_numbers_or_map_from_an_earlier_run(
    delivery, make, tmp_path, storage
):
    code, out = run_process(delivery, make, tmp_path)
    assert code == 0
    earlier = ["index.html", "preview.pmtiles", "buildings.geojson", "area.geojson"]
    for name in earlier:  # as `preview` leaves them
        (out / name).write_text("from the earlier run")
    (out / "notes.txt").write_text("somebody's own file")
    code, out = run_process(delivery, make, tmp_path, sha256="00" * 32)
    assert code == 1
    outputs = ["delivered.parquet", "buildings.parquet", "facts.parquet", "summary.json"]
    assert [name for name in outputs + earlier if (out / name).exists()] == []
    assert (out / "notes.txt").exists()  # only the step's own files go


def test_the_parent_never_opens_the_provider_file(delivery, make, tmp_path, storage, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the parent opened a provider's file")

    monkeypatch.setattr(delivery.facts, "frames", refuse)
    monkeypatch.setattr(delivery.facts, "read_file", refuse)
    code, _ = run_process(delivery, make, tmp_path)
    assert code == 0  # the separate process read it
