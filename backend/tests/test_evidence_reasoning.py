from contextlib import nullcontext
from types import SimpleNamespace
import json
import sys

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.middleware import rate_limit
from app.routes import analysis
from app.services import local_nli
from app.services.evidence_graph import build_evidence_graph, synthetic_evidence_graph
from app.services.evidence_reasoning import reason_pair, synthetic_reasoning
from app.utils.rate_limiter import InMemoryRateLimiter


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "SHARED_DEMO_HISTORY", False)
    monkeypatch.setattr(rate_limit, "rate_limiter", InMemoryRateLimiter())
    return TestClient(app)


def stop(*args, **kwargs):
    pytest.fail("Unexpected provider or model call")


@pytest.mark.parametrize("language,expected_total", [("en", 7), ("hi", 6), ("mr", 6)])
def test_fictional_language_cases(client, monkeypatch, language, expected_total):
    monkeypatch.setattr("requests.sessions.Session.request", stop)
    monkeypatch.setattr(analysis, "score_pairs", stop)
    response = client.post("/analysis/evidence-reasoning", json={"mode": "synthetic", "language": language})
    assert response.status_code == 200
    data = response.json()
    assert data["provenance"] == "synthetic" and data["nli"] is None
    assert data["counts"] == {"support_candidate": 2, "contradiction_candidate": 2, "insufficient": expected_total-4}


def test_quantities_are_exact_and_traceable():
    r = reason_pair("The route spans 1.25 km.", "The route spans 1250 meters.")
    assert r["label"] == "support_candidate"
    assert r["rule"] == "equivalent_quantity"
    assert r["quantity_comparison"]["claim"]["canonical_value"] == "1250.00"
    assert r["quantity_comparison"]["passage"]["canonical_value"] == "1250"
    assert r["quantity_comparison"]["equal"] is True


@pytest.mark.parametrize("claim,passage", [
    ("The tunnel closes for 24 hours.", "The tunnel closes for at least 2 hours."),
    ("The tunnel closes for 24 hours.", "The tunnel closes for 2 hours tomorrow."),
    ("The tunnel closes for 24 hours.", "The tunnel closes for 2 hours if approved."),
    ("The tunnel closes for 24 hours.", "Officials denied that the tunnel closes for 2 hours."),
    ("The tunnel closes for 24 hours.", "The tunnel closes for 2 hours and the bridge closes."),
    ("The tunnel closes for 24 hours.", "The tunnel closes for 2-24 hours."),
    ("The tunnel closes for 24 hours.", "The tunnel closes for 2 hours..."),
    ("The route spans 1 km.", "The route spans 1 kilogram."),
    ("The train travels 1 km in 2 hours.", "The train travels 1 km in 3 hours."),
    ("The school is open.", "The school is not only open."),
    ("The school is open.", "The school is not not open."),
    ("The school is open.", "The school may not be open."),
    ("The school is open.", '"The school is open."'),
    ("The road is open.", "The road is open?"),
])
def test_ambiguity_abstains(claim, passage):
    assert reason_pair(claim, passage)["label"] == "insufficient"


def test_graph_separates_group_counts_from_passages():
    graph = synthetic_evidence_graph("lexical")
    summary = graph["reasoning"]
    assert summary["groups_with_support_candidates"] == 1
    assert summary["groups_with_contradiction_candidates"] == 2
    assert summary["passage_counts"]["support_candidate"] == 2
    assert sum(summary["passage_counts"].values()) == summary["passages_returned"]
    assert graph["review"]["state"] == "conflicting_cues"  # legacy cues unchanged
    assert all("reasoning" in p for n in graph["nodes"] if n["kind"] == "article" for p in n["passages"])


def test_shortened_source_abstains():
    claim = "The road is open."
    graph = build_evidence_graph(claim, [{"title": claim, "description": "x " * 1200}], provenance="newsapi")
    passages = next(n["passages"] for n in graph["nodes"] if n["kind"] == "article")
    assert all(p["reasoning"]["rule"] == "truncated_source" for p in passages)


def test_submitted_mode_is_local_and_separate(client, monkeypatch):
    monkeypatch.setattr("requests.sessions.Session.request", stop)
    monkeypatch.setattr(analysis, "score_pairs", stop)
    response = client.post("/analysis/evidence-reasoning", json={
        "claim": "The road closes for 24 hours.", "passages": ["The road closes for 2 hours."]})
    assert response.status_code == 200
    r = response.json()
    assert r["provenance"] == "submitted" and r["nli"] is None
    assert r["rows"][0]["rule"] == "changed_quantity"
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("data", [
    {"mode": "synthetic", "claim": "custom"},
    {"mode": "synthetic", "comparison": "rules_and_nli"},
    {"mode": "synthetic", "language": "xx"},
    {"claim": " ", "passages": ["a"]},
    {"claim": "x", "passages": [" "]},
    {"claim": "x", "passages": ["y"]*13},
    {"claim": "x", "passages": ["y"*2001]},
    {"claim": "x", "passages": ["y"], "language": "en"},
])
def test_invalid_requests(client, data):
    assert client.post("/analysis/evidence-reasoning", json=data).status_code == 422


def test_validation_does_not_echo_extra_data(client):
    secret = "private-input"
    r = client.post("/analysis/evidence-reasoning", json={"mode":"synthetic", secret: secret})
    assert r.status_code == 422 and secret not in r.text


def test_missing_model_fails_closed(client, monkeypatch):
    monkeypatch.delenv("EVIDENCE_NLI_MODEL_DIR", raising=False)
    monkeypatch.setattr("requests.sessions.Session.request", stop)
    r = client.post("/analysis/evidence-reasoning", json={"claim":"The road is open.", "passages":["The road is closed."], "comparison":"rules_and_nli"})
    assert r.status_code == 503
    assert "not configured" in r.json()["detail"]
    assert client.get("/health/capabilities").json()["local_nli"] == "not_configured"


def test_model_output_does_not_override_rule(client, monkeypatch):
    model_result = {"status":"scored", "model":"mock", "revision":"a"*40, "rows":[{"status":"scored", "prediction":"entailment", "scores":{"entailment":.9,"contradiction":.05,"neutral":.05}}]}
    monkeypatch.setattr(analysis, "score_pairs", lambda claim, passages: model_result)
    r = client.post("/analysis/evidence-reasoning", json={"claim":"The road closes for 2 hours.", "passages":["The road closes for 24 hours."], "comparison":"rules_and_nli"})
    assert r.status_code == 200
    assert r.json()["nli"] == model_result
    assert r.json()["rows"][0]["label"] == "contradiction_candidate"


def test_local_nli_pair_direction_truncation_abstention(monkeypatch):
    calls = []
    values = iter([[.92,.04,.04], [.40,.35,.25]])
    def tokenizer(premise, hypothesis, **kwargs):
        calls.append((premise, hypothesis, kwargs))
        return {"input_ids": SimpleNamespace(shape=(1, 600 if premise == "long" else 8))}
    def model(**kwargs):
        return SimpleNamespace(logits=SimpleNamespace(shape=(1,3)))
    model.config = SimpleNamespace(max_position_embeddings=512)
    class FakeOutput:
        def __getitem__(self, i):
            return self
        def tolist(self):
            return next(values)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(inference_mode=nullcontext, softmax=lambda *a, **k: FakeOutput()))
    monkeypatch.setattr(local_nli, "_load_model", lambda: (tokenizer, model, {"0":"entailment","1":"contradiction","2":"neutral"}, "fake", "a"*40))
    result = local_nli.score_pairs("claim", ["evidence", "long", "uncertain"])
    assert [row["status"] for row in result["rows"]] == ["scored", "input_too_long", "abstained"]
    assert result["rows"][0]["prediction"] == "entailment"
    assert result["rows"][2]["prediction"] is None
    assert calls[0][:2] == ("evidence", "claim")
    assert calls[0][2]["truncation"] is False


def test_invalid_manifest_and_no_secret_error(tmp_path, monkeypatch):
    monkeypatch.setenv("EVIDENCE_NLI_MODEL_DIR", str(tmp_path))
    (tmp_path/"originx-nli.json").write_text(json.dumps({"model":"test", "revision":"a"*40, "id2label":{"0":"neutral","1":"neutral","2":"entailment"}}))
    with pytest.raises(local_nli.NliUnavailable) as exc:
        local_nli._load_model()
    assert str(tmp_path) not in str(exc.value)


def test_reasoning_rate_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_ANALYSIS_PER_WINDOW", 1)
    assert client.post("/analysis/evidence-reasoning", json={"mode":"synthetic"}).status_code == 200
    assert client.post("/analysis/evidence-reasoning", json={"mode":"synthetic"}).status_code == 429
