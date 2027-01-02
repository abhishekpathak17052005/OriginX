import asyncio
import copy
import hashlib

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.middleware import rate_limit
from app.routes import analysis
from app.services import adaptive_discovery
from app.services.contextual_reasoning import contextual_pair
from app.services.investigation_brief import build_brief, fictional_fixture, report_digest
from app.utils.rate_limiter import InMemoryRateLimiter


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "SHARED_DEMO_HISTORY", False)
    monkeypatch.setattr(rate_limit, "rate_limiter", InMemoryRateLimiter())
    return TestClient(app)


def build(*args, **kwargs):
    return asyncio.run(build_brief(*args, **kwargs))


def record(passage, role="candidate", **metadata):
    return {"passage": passage, "role": role, **metadata}


def assert_integrity(report):
    assert report["report_sha256"] == report_digest(report)
    registry = {r["id"]: r for r in report["records"]}
    for p in report["parts"]:
        assert {r["evidence_id"] for r in p["rows"]} == set(registry)
        assert set(p["support_ids"] + p["challenge_ids"]) <= set(registry)
        for r in p["rows"]:
            raw = registry[r["evidence_id"]]["passage"]
            assert r["relation"] == contextual_pair(p["claim"], raw)
            assert all(raw[s["start"]:s["end"]] == s["text"] for s in r["matched_spans"])
    for step in report["discovery_trace"]:
        for eid in step["evidence_ids"]:
            assert registry[eid]["discovery_step"] == step["id"]
    for r in registry.values():
        for o in r["observations"]:
            assert o["exact_sha256"] == hashlib.sha256(o["exact_text"].encode()).hexdigest()


def test_demo_deterministic_conflict_support_abstention(monkeypatch):
    async def forbidden(*args, **kwargs):
        pytest.fail("Offline brief must not invoke NewsAPI")
    monkeypatch.setattr(adaptive_discovery, "newsapi_provider", forbidden)
    r = build("demo")
    assert r == build("demo")
    assert r["mode"] == "demo"
    assert [p["state"] for p in r["parts"]] == [
        "conflicting_candidates", "support_candidates_only", "insufficient"]
    assert r["coverage"] == {"input_records": 6, "unique_passages": 5,
                             "normalized_copies": 1, "prioritized_passages": 4,
                             "audited_pairs": 15, "conflicting_parts": 1, "insufficient_parts": 1}
    assert r["parts"][0]["opposing_candidates"][0]["direct_reciprocal_conflict"]
    assert r["parts"][2]["discovery_final"]["matched"] > r["parts"][2]["discovery_initial"]["matched"]
    assert_integrity(r)


def test_all_passages_audited_even_outside_priority_budget():
    claim = "The road will be closed for 2 hours tomorrow for maintenance."
    rows = [record(claim, "seed")] + [
        record(f"The road will be closed for {n} hours tomorrow for maintenance.") for n in range(3, 14)]
    r = build("submitted", claim, rows)
    unprioritized = {e["id"] for e in r["records"] if e["priority"] == "not_prioritized"}
    assert len(unprioritized) == 7
    assert unprioritized <= set(r["parts"][0]["challenge_ids"])
    assert r["coverage"]["audited_pairs"] == 12
    assert r["parts"][0]["state"] == "conflicting_candidates"
    assert_integrity(r)


def test_seed_duplicate_after_candidate_remap_and_exact_snapshots():
    claim = "The training lasts 150 minutes."
    duplicate = "THE TRAINING LASTS 150 MINUTES."
    rows = [record("Unrelated trees."), record(duplicate, publisher="Copy A"),
            record(claim, "seed", publisher="Copy B", url="https://example.invalid/notice#section", published_on="2026-01-01"),
            record("The training lasts 2 hours and 30 minutes.")]
    r = build("submitted", claim, rows)
    assert r["records"][1]["priority"] == "seed"
    assert r["records"][1]["passage"] == duplicate
    assert [o["exact_text"] for o in r["records"][1]["observations"]] == [duplicate, claim]
    assert r["records"][1]["observations"][1]["submitted_url"].endswith("#section")
    assert r["records"][1]["observations"][1]["url"] == "https://example.invalid/notice"
    assert r["records"][2]["priority"] == "discovered"
    assert_integrity(r)


def test_pool_only_and_seed_only():
    claim = "The training lasts 150 minutes."
    no_seed = build("submitted", claim, [record(claim)])
    no_pool = build("submitted", claim, [record(claim, "seed")])
    assert no_seed["parts"][0]["discovery_initial"]["matched"] == 0
    assert no_seed["records"][0]["priority"] == "discovered"
    assert no_pool["discovery_stop_reason"] == "plan_only"
    assert all(s["status"] == "planned_only" for s in no_pool["discovery_trace"])
    assert no_pool["records"][0]["priority"] == "seed"
    assert_integrity(no_seed)
    assert_integrity(no_pool)


def test_unicode_and_complete_matrix():
    claim = "मराठी भाषा; हिंदी भाषा; The duration of the training is 150 minutes.; रेल"
    rows = [record(f"😀 मराठी भाषा हिंदी भाषा रेल {i}.", "seed" if i == 0 else "candidate") for i in range(12)]
    r = build("submitted", claim, rows, ["मराठी भाषा", "रेल"])
    assert r["coverage"]["audited_pairs"] == 48
    assert_integrity(r)


def test_hash_changes_for_observation_and_scope():
    r = build("demo")
    edited = copy.deepcopy(r)
    edited["records"][0]["observations"][0]["publisher"] = "Changed"
    assert report_digest(edited) != r["report_sha256"]
    edited = copy.deepcopy(r)
    edited["parts"][0]["state"] = "insufficient"
    assert report_digest(edited) != r["report_sha256"]


def test_demo_and_submitted_api(client):
    r = client.post("/analysis/investigation-brief", json={"mode": "demo"})
    assert r.status_code == 200 and r.json() == build("demo")
    assert r.headers["cache-control"] == "no-store"
    claim, rows, anchors = fictional_fixture()
    r = client.post("/analysis/investigation-brief", json={"claim": claim, "records": rows, "anchors": anchors})
    assert r.status_code == 200 and r.json()["mode"] == "submitted"
    assert_integrity(r.json())


@pytest.mark.parametrize("payload", [
    {"mode": "live"}, {"mode": "demo", "claim": "x"}, {"mode": "demo", "records": [{"passage": "x"}]},
    {"mode": "demo", "anchors": ["x"]}, {"mode": "demo", "allow_external_search": True},
    {"claim": "a;b;c;d;e", "records": [{"passage": "x"}]},
    {"claim": "x", "records": []}, {"claim": "x", "records": [{"passage": " "}]},
    {"claim": "x", "records": [{"passage": "x", "role": "other"}]},
    {"claim": "x", "records": [{"passage": "x", "url": "javascript:alert(1)"}]},
    {"claim": "x", "records": [{"passage": "x", "url": "https://u:p@example.invalid/"}]},
    {"claim": "x", "records": [{"passage": "x", "published_on": "2026-02-30"}]},
    {"claim": "x", "records": [{"passage": "x"}], "anchors": ["missing"]},
    {"claim": "x", "records": [{"passage": "x"}]*13},
    {"claim": "x", "records": [{"passage": "a"*2001}]},
    {"claim": "x", "records": [{"passage": "a\u0000b"}]},
    {"claim": "x", "records": [{"passage": "x", "question": "Fake claim"}]},
])
def test_invalid_payload(client, payload):
    assert client.post("/analysis/investigation-brief", json=payload).status_code == 422


def test_body_and_rate_bound(client, monkeypatch):
    assert client.post("/analysis/investigation-brief", content=b" " * (512*1024+1),
                       headers={"content-type": "application/json"}).status_code == 413
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_ANALYSIS_PER_WINDOW", 1)
    monkeypatch.setattr(rate_limit, "rate_limiter", InMemoryRateLimiter())
    assert client.post("/analysis/investigation-brief", json={"mode": "demo"}).status_code == 200
    r = client.post("/analysis/investigation-brief", json={"mode": "demo"})
    assert r.status_code == 429 and "retry-after" in r.headers


def test_busy_returns_explicit_error(client):
    assert analysis._brief_slots.acquire(blocking=False)
    assert analysis._brief_slots.acquire(blocking=False)
    try:
        r = client.post("/analysis/investigation-brief", json={"mode": "demo"})
        assert r.status_code == 503
    finally:
        analysis._brief_slots.release()
        analysis._brief_slots.release()


def test_standalone_export_verifier():
    import importlib.util
    import json
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("verify_brief_export", Path(__file__).resolve().parents[1]/"scripts"/"verify_brief_export.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    report = json.loads(json.dumps(build("demo"), indent=2))
    assert module.verify(report)
    with pytest.raises(ValueError):
        json.loads('{"key":1,"key":2}', object_pairs_hook=module.unique_object)
    report["records"][0]["observations"][0]["exact_text"] = "changed"
    assert not module.verify(report)
    report["report_sha256"] = "é"*64
    assert not module.verify(report)
