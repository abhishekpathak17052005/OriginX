import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.middleware import rate_limit
from app.services.contextual_reasoning import contextual_pair
from app.services.evidence_context import EvidenceIndex, combined_scores, ranks, review_context, tokens
from app.utils.rate_limiter import InMemoryRateLimiter


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "SHARED_DEMO_HISTORY", False)
    monkeypatch.setattr(rate_limit, "rate_limiter", InMemoryRateLimiter())
    return TestClient(app)


def record(passage, question=""):
    return {"passage": passage, "question": question}


def test_question_never_enters_relation_premise():
    claim = "The training lasts 150 minutes."
    passage = "The cafeteria opened."
    report = review_context(claim, [record(passage, claim), record("The training lasts 2 hours and 30 minutes.")])
    rows = {r["evidence_id"]: r for r in report["parts"][0]["rows"]}
    assert rows["E1"]["match_status"] == "question_only"
    assert rows["E1"]["answer_rank"] is None and rows["E1"]["context_rank"] is not None
    assert rows["E1"]["relation"] == contextual_pair(claim, passage)
    assert rows["E1"]["relation"]["label"] == "insufficient"
    assert rows["E2"]["relation"]["label"] == "support_candidate"


def test_question_metadata_cannot_flip_contradiction():
    claim = "The training lasts 150 minutes."
    passage = "The training lasts 60 minutes."
    before = review_context(claim, [record(passage)])["parts"][0]["rows"][0]
    after = review_context(claim, [record(passage, claim)])["parts"][0]["rows"][0]
    assert before["relation"] == after["relation"]
    assert after["relation"]["label"] == "contradiction_candidate"


def test_unicode_offsets_and_preservation():
    claim = "मराठी भाषा उद्या"
    passage = "  😀 मराठी भाषा उद्या.\n"
    q = "उद्या काय?"
    report = review_context(claim, [record(passage,q)])
    row = report["parts"][0]["rows"][0]
    assert report["records"][0]["passage"] == passage
    assert row["answer_spans"][0] == {"start":4,"end":9,"text":"मराठी"}
    for key,raw in [("answer_spans",passage),("question_spans",q)]:
        assert all(raw[s["start"]:s["end"]] == s["text"] for s in row[key])
    assert len(tokens("मराठी")) == 1


def test_duplicates_and_multi_part():
    result = review_context("river; bridge", [record(" River bridge "), record("river  BRIDGE","river")])
    assert len(result["parts"]) == 2 and result["unique_passages"] == 1
    assert result["records"][0]["normalized_sha256"] == result["records"][1]["normalized_sha256"]


def test_no_match_is_unranked_and_equal_scores_stable():
    index = EvidenceIndex([record("river"), record("river"), record("bridge")])
    _, a,q = index.score("river")
    assert ranks(a) == {0:1,1:2}
    assert ranks(combined_scores(a,q)) == ranks(a)
    result = review_context("the and", [record("river")])
    assert result["parts"][0]["rows"][0]["context_rank"] is None


def test_question_helps_ranking_and_missing_terms_visible():
    result = review_context("river bridge opening", [record("meeting", "river bridge opening"), record("river"), record("weather")])
    rows = result["parts"][0]["rows"]
    assert rows[0]["context_rank"] == 1
    assert rows[0]["evidence_id"] == "E1"
    assert rows[0]["missing_answer_terms"] == ["bridge","opening","river"]
    assert rows[-1]["context_rank"] is None


@pytest.mark.parametrize("claim,records", [
    (" ", [record("x")]), ("one;two;three;four;five", [record("x")]),
    ("x", []), ("x", [record("x")]*13), ("x", [record(" ")]),
    ("x", [record("ok","q"*501)]), ("x", [record("x"*2001)]),
    ("x", [record("bad\x00")]), ("bad\ud800", [record("ok")]),
    ("x", [record("ok","bad\ud800")]), ("x"*2001,[record("ok")]),
])
def test_rejects_invalid_inputs(claim, records):
    with pytest.raises(ValueError):
        review_context(claim,records)


def test_http_contract_and_untrusted_fields(client):
    response = client.post("/analysis/evidence-context", json={"claim":"river","records":[record("meeting","river?")]})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["parts"][0]["rows"][0]["match_status"] == "question_only"
    for bad in [{"claim":"x","records":[{"passage":"x","verdict":"true"}]},
                {"claim":"x","records":[record("x")],"allow_external_search":True},
                {"claim":"x","records":[record(" ")]},
                {"claim":"x","records":[record("x")]*13}]:
        assert client.post("/analysis/evidence-context",json=bad).status_code == 422


def test_rate_limit(client, monkeypatch):
    monkeypatch.setattr(settings,"RATE_LIMIT_ENABLED",True)
    monkeypatch.setattr(settings,"RATE_LIMIT_ANALYSIS_PER_WINDOW",1)
    request = {"claim":"river","records":[record("river")]}
    assert client.post("/analysis/evidence-context",json=request).status_code == 200
    assert client.post("/analysis/evidence-context",json=request).status_code == 429


def test_aggregate_report_no_private_data():
    report = json.loads((Path(__file__).resolve().parents[2] / "frontend/src/app/data/evidenceContextReport.json").read_text())
    assert report["records"] == 591 and report["question_weight"] == 0.75
    for pool in ("full_pool","bounded_12"):
        r = report[pool]
        assert r["improved"]+r["regressed"]+r["unchanged"] == r["queries"] == 591
        for mode in ("answer_only","question_aware"):
            m = r[mode]
            assert 0 <= m["hit_at_1"] <= m["hit_at_3"] <= m["hit_at_5"] <= 591-m["unranked"]
            assert 0 <= m["mrr"] <= 1
    assert report["full_pool"]["regressed"] > 0
    assert "privileged metadata" in " ".join(report["limitations"])
