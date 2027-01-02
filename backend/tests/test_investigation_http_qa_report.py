"""Regression checks for the measured aggregate rather than fabricated QA counts."""
import json
from pathlib import Path


def test_recorded_http_qa_and_research_limits():
    path = Path(__file__).resolve().parents[2] / "frontend/src/app/data/investigationHttpQaReport.json"
    r = json.loads(path.read_text())
    assert r["protocol"] == "originx-investigation-http-qa-v1"
    assert r["status"] == "passed"
    assert sum(r["expected_status_counts"].values()) == r["measured_requests"] == 138
    assert sum(x["requests"] for x in r["request_groups"].values()) == r["measured_requests"]
    assert r["expected_status_counts"]["409"] == 6
    assert r["private_workflow"]["corrupted_snapshot_refused"] is True
    assert r["public_replay"]["cases"] == 24
    assert r["public_replay"]["whole_pair_labels"] == {"insufficient": 24}
    assert r["public_replay"]["accuracy_measured"] is False
    assert r["frozen_review"]["completed_pairs"] == 24
    assert r["frozen_review"]["reciprocal_review_leads"] == 0
    assert r["frozen_review"]["production_model_changed"] is False
    assert not r["browser_rendering_tested"] and not r["live_providers_tested"] and not r["production_data_modified"]
