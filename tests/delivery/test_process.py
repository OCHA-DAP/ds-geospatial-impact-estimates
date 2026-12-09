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


def run_process(delivery, make, tmp_path, *, sha256=None):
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


def test_the_parent_never_opens_the_provider_file(delivery, make, tmp_path, storage, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the parent opened a provider's file")

    monkeypatch.setattr(delivery.facts, "frames", refuse)
    monkeypatch.setattr(delivery.facts, "read_file", refuse)
    code, _ = run_process(delivery, make, tmp_path)
    assert code == 0  # the separate process read it
