"""Preview: one placed delivery as points with its marks, and the command that maps it. Made-up
buildings; only the last test needs tippecanoe, and it is skipped, visibly, where it is missing."""

import importlib.util
import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from gie.delivery import preview

SCRIPT = Path(__file__).resolve().parents[2] / "pipelines" / "delivery.py"


@pytest.fixture
def delivery():
    spec = importlib.util.spec_from_file_location("delivery_preview", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def processed(tmp_path):
    """The folder `process` writes: the matched buildings and the summary, with the located
    buildings beside it."""
    out = tmp_path / "out"
    out.mkdir()
    pd.DataFrame(
        {
            "id": ["g1", "g2", "g3"],
            "matched": [True, True, True],
            "damaged": [True, False, False],
            "analysed": [True, True, False],
            "mark": ["damaged", "not_damaged", "not_assessed"],
        }
    ).to_parquet(out / "buildings.parquet")
    summary = {"event": "open-a", "source": "some_org", "buildings_damaged": 1}
    summary["buildings_analysed"] = 2
    summary["method"] = "shapes"
    summary["rows_matched"] = {"damaged": 1, "not_damaged": 1, "not_assessed": 1}
    summary["rows_unmatched"] = {"not_assessed": 2}
    summary["notes"] = ["the ids were not used: 90% of them are among the event's buildings"]
    (out / "summary.json").write_text(json.dumps(summary))
    located().to_parquet(tmp_path / "located-open-a.parquet")
    return out


def located():
    return pd.DataFrame(
        {"id": ["g1", "g2", "g3"], "lon": [-66.9, -66.8, -66.7], "lat": [10.5, 10.6, 10.7]}
    )


def test_each_building_a_row_landed_on_becomes_one_point_with_its_marks():
    buildings = pd.DataFrame(
        {
            "id": ["g1", "g2", "g3"],
            "matched": [True, False, True],  # g2 is analysed by the area file only
            "damaged": [True, False, False],
            "analysed": [True, True, False],
            "mark": ["damaged", None, "not_assessed"],
        }
    )
    points = preview.preview_features(buildings, located())
    assert points.crs.to_epsg() == 4326
    assert list(points["id"]) == ["g1", "g3"]
    assert list(points["damaged"]) == [True, False]
    assert list(points["mark"]) == ["damaged", "not_assessed"]  # drawn apart from not damaged
    assert (points.geometry.x.tolist(), points.geometry.y.tolist()) == (
        [-66.9, -66.7],
        [10.5, 10.7],
    )


def test_a_placed_building_missing_from_the_located_set_stops():
    buildings = pd.DataFrame(
        {"id": ["g1", "zz"], "matched": [True, True], "damaged": [True, True]}
    ).assign(analysed=False)
    with pytest.raises(ValueError, match="1 placed building"):
        preview.preview_features(buildings, located())


def test_preview_stops_and_says_so_when_tippecanoe_is_missing(
    delivery, monkeypatch, tmp_path, capsys
):
    out = processed(tmp_path)
    monkeypatch.setattr(delivery.shutil, "which", lambda name: None)
    assert delivery.main(["preview", "--out", str(out)]) == 2
    assert "tippecanoe" in capsys.readouterr().err
    assert not (out / "index.html").exists()


@pytest.mark.skipif(shutil.which("tippecanoe") is None, reason="tippecanoe is not installed here")
def test_preview_writes_the_map_and_the_page_with_its_counts(delivery, tmp_path):
    out = processed(tmp_path)
    assert delivery.main(["preview", "--out", str(out)]) == 0
    assert (out / "preview.pmtiles").stat().st_size > 0
    page = (out / "index.html").read_text()
    assert "1 damaged of 2 analysed buildings" in page and "some_org" in page
    assert "3 of 5 rows found a building, by their shapes" in page
    assert "Rows that found none: 2 not assessed" in page
    assert "the ids were not used: 90% of them" in page
    assert "not assessed" in page.split('class="key"')[1]  # in the legend too
    assert "__" not in page  # every placeholder was filled
    assert json.loads((out / "summary.json").read_text())["tippecanoe"].startswith("tippecanoe")
