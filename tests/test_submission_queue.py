"""What pipelines/submission_queue.py lists for an event: pure, on parsed deliveries; no storage."""

import importlib.util
from pathlib import Path

import pytest

from gie import submissions
from tests.test_submissions import EVENT, _at, _delivery

SCRIPT = Path(__file__).resolve().parents[1] / "pipelines" / "submission_queue.py"


@pytest.fixture(scope="module")
def queue():
    spec = importlib.util.spec_from_file_location("submission_queue", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_delivery_an_accepted_correction_replaced_is_counted_apart(queue):
    first = _delivery(_at("10-00"), "accepted")
    fix = _delivery(_at("11-00"), "accepted", corrects=first.path)
    lines = queue.summary([first, fix], EVENT)
    assert "  accepted, feeding a known source: 1" in lines
    assert "  replaced by an accepted correction: 1" in lines


def test_a_broken_correction_stops_the_listing_instead_of_being_listed_as_fine(queue):
    stray = _delivery(_at("11-00"), "accepted", corrects=_at("08-00"))
    with pytest.raises(submissions.SubmissionError, match="not in the registry"):
        queue.summary([stray], EVENT)
