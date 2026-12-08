"""The parts of the exit-test script that need no network and no inspection record."""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "pipelines" / "check_reader_against_inspection.py"
DATASET = "some-dataset"
FILE_ID = "1b2c3d4e-0000-4000-8000-000000000001"


@pytest.fixture(scope="module")
def check():
    spec = importlib.util.spec_from_file_location("check_reader", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stored(tmp_path, size=10, modified="2026-06-27T14:09:18"):
    """The record kept on the day of the inspection, and the answer HDX gives now."""
    record = {"result": {"resources": [{"id": FILE_ID, "size": size, "last_modified": modified}]}}
    (tmp_path / f"{DATASET}.json").write_text(json.dumps(record))
    return record


def test_an_unchanged_file_passes_the_guard_and_a_changed_or_removed_one_is_named(check, tmp_path):
    now = stored(tmp_path)
    files = [(DATASET, FILE_ID)]
    assert check.changed_on_hdx(files, tmp_path, fetch_json=lambda url: now) == []

    bigger = {"result": {"resources": [{**now["result"]["resources"][0], "size": 11}]}}
    lines = check.changed_on_hdx(files, tmp_path, fetch_json=lambda url: bigger)
    assert len(lines) == 1 and lines[0].startswith("file 01: changed on HDX")

    later = {
        "result": {"resources": [{**now["result"]["resources"][0], "last_modified": "2026-07-19"}]}
    }
    assert len(check.changed_on_hdx(files, tmp_path, fetch_json=lambda url: later)) == 1

    gone = {"result": {"resources": []}}
    assert check.changed_on_hdx(files, tmp_path, fetch_json=lambda url: gone) == [
        "file 01: no longer on HDX"
    ]


def test_when_a_file_changed_nothing_is_read_and_the_exit_code_says_so(
    check, tmp_path, monkeypatch, capsys
):
    records = tmp_path / "hdx-records"
    records.mkdir()
    stored(records)
    (tmp_path / "downloads.tsv").write_text(
        f"{DATASET}\t{FILE_ID}\tbuildings.gpkg\thttps://example.org/x\n"
    )
    (tmp_path / "report.json").write_text(
        json.dumps({DATASET: {f"buildings.gpkg | {FILE_ID[:8]}": []}})
    )
    changed = {
        "result": {"resources": [{"id": FILE_ID, "size": 99, "last_modified": "2026-08-01"}]}
    }
    monkeypatch.setattr(check, "_fetch_json", lambda url: changed)

    def reading_was_started(*args, **kwargs):
        raise AssertionError("a file was read although HDX's copy had changed")

    monkeypatch.setattr(check.subprocess, "run", reading_was_started)
    assert check.main(["--inspection", str(tmp_path)]) == 2
    assert "Nothing was read" in capsys.readouterr().out


def test_the_inspections_words_map_to_kinds_and_unknown_words_stop_the_run(check):
    assert (
        check.expected_kind("building-sized polygons (median 62 m2): footprints")
        == "building_polygons"
    )
    assert (
        check.expected_kind("points from columns longitude/latitude, taken as degrees") == "points"
    )
    assert check.expected_kind("a few large shapes (1): an area or extent") == "areas"
    with pytest.raises(ValueError, match="does not know"):
        check.expected_kind("something new")


def test_differences_names_what_differs_and_compares_a_raster_on_kind_only(check):
    layer = {
        "kind": "building_polygons",
        "rows": 60,
        "columns": [{"name": "damaged"}],
        "extent": [-67.0, 10.0, -66.9, 10.1],
        "geometry": {"Polygon": 60},
        "driver": "GPKG",
        "crs": "EPSG:32619",
    }
    record = {
        "rows": 60,
        "columns": [{"col": "damaged"}],
        "bbox4326": [-67.0, 10.0, -66.9, 10.1],
        "crs": "EPSG:32619",
    }
    reading = {"layers": [layer], "refused": None}
    assert check.differences(reading, record, "building_polygons") == []
    assert check.differences(reading, {**record, "rows": 61}, "building_polygons") == [
        "rows 60 != 61"
    ]
    assert check.differences(reading, record, "cells") == ["kind building_polygons != cells"]
    moved = {**record, "bbox4326": [-67.0, 10.0, -66.9, 10.2]}
    assert len(check.differences(reading, moved, "building_polygons")) == 1
    raster = {
        "layers": [{"kind": "raster"}],
        "refused": {"reason": "a raster image", "rule": "kind raster"},
    }
    assert check.differences(raster, {"mode": "a coloured picture"}, "raster") == []
    unread = {"layers": [], "refused": {"reason": "HDX has no dataset at this link", "rule": "hdx"}}
    assert check.differences(unread, record, "points") == [
        "not read: HDX has no dataset at this link"
    ]
