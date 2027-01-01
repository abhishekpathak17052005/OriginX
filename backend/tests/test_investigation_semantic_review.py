import copy
import json

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.middleware import rate_limit
from app.services import investigation_semantic_review as review, local_nli
from app.utils.rate_limiter import InMemoryRateLimiter


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "SHARED_DEMO_HISTORY", False)
    monkeypatch.setattr(rate_limit, "rate_limiter", InMemoryRateLimiter())
    return TestClient(app)


def prediction(label="entailment"):
    scores = {"entailment": .025, "contradiction": .025, "neutral": .025}
    scores[label] = .95
    return {"status": "scored", "prediction": label, "scores": scores}


def result(rows):
    return {"status": "scored", "model": local_nli.REVIEWED_MODEL, "revision": local_nli.REVIEWED_REVISION, "rows": rows}


def forbidden(*args, **kwargs):
    pytest.fail("Model should not run")


def test_fixed_manifest_cannot_be_spoofed_by_model_name_alone():
    manifest = {"model": local_nli.REVIEWED_MODEL, "revision": local_nli.REVIEWED_REVISION,
                "id2label": {"0":"entailment","1":"neutral","2":"contradiction"}, "files": dict(local_nli.REVIEWED_FILES)}
    assert local_nli.is_reviewed_frozen_manifest(manifest)
    tampered = copy.deepcopy(manifest)
    tampered["files"]["model.safetensors"] = "a" * 64
    assert not local_nli.is_reviewed_frozen_manifest(tampered)
    tampered = copy.deepcopy(manifest)
    del tampered["files"]
    assert not local_nli.is_reviewed_frozen_manifest(tampered)


def test_wrong_cached_model_is_not_used(monkeypatch, tmp_path):
    monkeypatch.setenv("EVIDENCE_NLI_MODEL_DIR", str(tmp_path))
    monkeypatch.setattr(local_nli, "_MODEL", object())
    monkeypatch.setattr(local_nli, "_PATH", tmp_path.resolve())
    monkeypatch.setattr(local_nli, "_MODEL_IS_REVIEWED_FROZEN", False)
    with pytest.raises(local_nli.NliUnavailable, match="pinned frozen"):
        local_nli._load_model(require_frozen=True)


def test_wrong_inventory_rejected_before_loading(monkeypatch, tmp_path):
    manifest = {"model": local_nli.REVIEWED_MODEL, "revision": local_nli.REVIEWED_REVISION,
                "id2label": {"0":"entailment","1":"neutral","2":"contradiction"}, "files": dict(local_nli.REVIEWED_FILES)}
    manifest["files"]["model.safetensors"] = "a"*64
    (tmp_path/"originx-nli.json").write_text(json.dumps(manifest))
    (tmp_path/"model.safetensors").write_bytes(b"not a model")
    monkeypatch.setenv("EVIDENCE_NLI_MODEL_DIR", str(tmp_path))
    with pytest.raises(local_nli.NliUnavailable, match="pinned frozen"):
        local_nli._load_model(require_frozen=True)


def test_pair_budget_round_robin_and_rule_rank():
    claim = "The training lasts 150 minutes.; The library opens.; The museum opens.; The road closes."
    passages = [f"Unrelated passage {i}" for i in range(27)] + ["The training lasts 150 minutes."]
    planned, total = review.plan_pairs(claim, passages)
    assert total == 112 and len(planned) == 12
    assert [p["part_id"] for p in planned] == ["C1","C2","C3","C4"]*3
    assert planned[0]["evidence_id"] == "E28"
    assert len({(p["part_id"],p["evidence_id"]) for p in planned}) == 12


@pytest.mark.parametrize("claim, passage, markers", [
    ("The road is not open.", "The road is open.", ["explicit_negation_marker"]),
    ("The road isn’t open.", "Road opens.", ["explicit_negation_marker"]),
    ("रस्ता उद्या बंद राहणार नाही.", "रस्ता २ दिवस बंद राहणार आहे.", ["explicit_negation_marker","numeric_marker","qualifier_or_time_marker"]),
    ("कल स्कूल बंद नहीं रहेगा।", "स्कूल खुला है।", ["explicit_negation_marker","qualifier_or_time_marker"]),
    ("The museum opens.", "Visitors enter the museum.", []),
])
def test_scope_flags(claim, passage, markers):
    assert review.scope_markers(claim, passage) == markers


def test_review_categories_do_not_treat_reciprocity_as_truth():
    support = {"label":"support_candidate", "rule":"same_measurement"}
    unresolved = {"label":"insufficient", "rule":"unresolved"}
    mismatch = {"label":"insufficient", "rule":"context_scope_mismatch"}
    f = prediction("entailment")
    assert review.classify_review(unresolved, f, f) == ("reciprocal_model_only_review", "entailment")
    assert review.classify_review(unresolved, f, prediction("neutral")) == ("one_way_model_only_review", None)
    assert review.classify_review(unresolved, f, f, ["numeric_marker"]) == ("scope_sensitive_model_review", None)
    assert review.classify_review(support, f, f, ["numeric_marker"]) == ("reciprocal_rule_agreement", "entailment")
    assert review.classify_review(support, prediction("contradiction"), prediction("contradiction")) == ("rule_model_disagreement", None)
    assert review.classify_review(mismatch, f, f) == ("scope_mismatch_review", None)
    assert review.classify_review(unresolved, prediction("neutral"), None) == ("model_neutral", None)


@pytest.mark.parametrize("bad", [
    {"status":"scored","prediction":"entailment","scores":{"entailment":.6,"neutral":.2,"contradiction":.2}},
    {"status":"abstained","prediction":None,"scores":{"entailment":.95,"neutral":.025,"contradiction":.025}},
    {"status":"scored","prediction":"entailment","scores":{"entailment":float("nan"),"neutral":.025,"contradiction":.025}},
    {"status":"scored","prediction":"entailment","scores":{"entailment":.95,"neutral":.9,"contradiction":.9}},
    {"status":"scored","prediction":"fake","scores":{"entailment":.95,"neutral":.025,"contradiction":.025}},
])
def test_invalid_model_output_fails_closed(bad):
    with pytest.raises(ValueError):
        review.validate_model_row(bad)


def test_api_batched_forward_reciprocal_direction_preserves_offline_report(client, monkeypatch):
    calls = []
    def model(claim, passages, *, require_frozen):
        assert require_frozen is True
        calls.append((claim, list(passages)))
        return result([prediction() for _ in passages])
    monkeypatch.setattr(review, "score_pairs", model)
    initial = client.post("/analysis/investigation-agent", json={"claim":"The museum opens.", "passages":["Visitors enter the museum."]}).json()
    assert calls == []
    response = client.post("/analysis/investigation-semantic-review", json={"claim":initial["claim"],"passages":[e["text"] for e in initial["evidence"]], "allow_local_model":True})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    report = response.json()
    assert calls == [("The museum opens.", ["Visitors enter the museum."]), ("Visitors enter the museum.", ["The museum opens."])]
    assert report["status"] == "completed" and report["completed_pairs"] == 1
    assert report["reciprocal_review_leads"] == 1
    assert report["rows"][0]["part_id"] == "C1" and report["rows"][0]["evidence_id"] == "E1"
    assert report["rows"][0]["rule_label"] == "insufficient"
    assert initial["parts"][0]["state"] == "insufficient"
    assert "verdict" not in report
    assert client.post("/analysis/investigation-agent", json={"claim":initial["claim"],"passages":[e["text"] for e in initial["evidence"]]}).json() == initial


def test_marker_hold_keeps_raw_direction_and_reverse(monkeypatch):
    monkeypatch.setattr(review, "score_pairs", lambda claim, passages, **kw: result([prediction() for _ in passages]))
    r = review.review_investigation("The office is not open.", ["Visitors enter the office."])
    assert r["rows"][0]["review_category"] == "scope_sensitive_model_review"
    assert r["rows"][0]["forward"]["prediction"] == "entailment"
    assert r["rows"][0]["reverse"]["prediction"] == "entailment"
    assert r["reciprocal_review_leads"] == 0


def test_non_directional_and_long_input_do_not_run_reverse(monkeypatch):
    calls = []
    def model(claim, passages, **kw):
        calls.append(claim)
        return result([prediction("neutral"), {"status":"input_too_long","prediction":None,"scores":None}])
    monkeypatch.setattr(review,"score_pairs",model)
    r = review.review_investigation("The museum opens.",["One passage", "Another passage"])
    assert len(calls) == 1
    assert r["reverse_comparisons"] == 0
    assert r["counts"] == {"model_neutral":1,"input_too_long":1}


def test_model_failure_atomic_and_redacted(client, monkeypatch):
    count = 0
    def model(claim, passages, **kw):
        nonlocal count
        count += 1
        if count > 1:
            raise local_nli.NliUnavailable("private local filesystem path")
        return result([prediction() for _ in passages])
    monkeypatch.setattr(review,"score_pairs",model)
    response = client.post("/analysis/investigation-semantic-review",json={"claim":"A claim","passages":["Another statement"],"allow_local_model":True})
    assert response.status_code == 200
    r=response.json()
    assert r["status"]=="unavailable" and r["rows"]==[] and r["completed_pairs"]==0
    assert "private local filesystem path" not in response.text


@pytest.mark.parametrize("payload",[
    {"claim":"x","passages":["y"]},
    {"claim":"x","passages":["y"],"allow_local_model":"true"},
    {"claim":"x","passages":[],"allow_local_model":True},
    {"claim":"x","passages":["y"]*29,"allow_local_model":True},
    {"claim":"x","passages":["y"," Y "],"allow_local_model":True},
    {"claim":"x","passages":[" "],"allow_local_model":True},
    {"claim":"x","passages":["a"*2001],"allow_local_model":True},
    {"claim":"a;b;c;d;e","passages":["y"],"allow_local_model":True},
    {"claim":"x","passages":["y"],"allow_local_model":True,"verdict":"verified"},
])
def test_validation_and_consent(client,monkeypatch,payload):
    monkeypatch.setattr(review,"score_pairs",forbidden)
    assert client.post("/analysis/investigation-semantic-review",json=payload).status_code==422


def test_model_no_config_and_rate_limit(client,monkeypatch):
    monkeypatch.delenv("EVIDENCE_NLI_MODEL_DIR",raising=False)
    monkeypatch.setattr(settings,"RATE_LIMIT_ENABLED",True)
    monkeypatch.setattr(settings,"RATE_LIMIT_ANALYSIS_PER_WINDOW",1)
    payload={"claim":"One claim","passages":["A passage"],"allow_local_model":True}
    first=client.post("/analysis/investigation-semantic-review",json=payload)
    assert first.status_code==200 and first.json()["status"]=="unavailable"
    assert client.post("/analysis/investigation-semantic-review",json=payload).status_code==429


def test_recorded_actual_model_report_is_conservative():
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "frontend/src/app/data/investigationSemanticReport.json"
    report = json.loads(path.read_text())
    assert report["protocol"] == "originx-investigation-semantic-review-v1"
    assert report["revision"] == local_nli.REVIEWED_REVISION
    assert report["weights_sha256"] == local_nli.REVIEWED_FILES["model.safetensors"]
    assert report["method"]["trained"] is False
    assert report["method"]["runtime_promotion"] is False
    data = report["labeled_diagnostics"]
    assert sum(g["overall"]["one_way"]["pairs"] for g in data.values()) == 780
    for group in data.values():
        row = group["overall"]
        first, reciprocal, held = (row[k] for k in ("one_way", "reciprocal_only", "guarded_reciprocal"))
        assert first["directional_leads"] >= reciprocal["directional_leads"] >= held["directional_leads"]
        assert first["wrong_directional"] >= reciprocal["wrong_directional"] >= held["wrong_directional"]
        assert held["correct_directional"] + held["wrong_directional"] == held["directional_leads"]
    nan = data["nan_nli"]["overall"]
    assert nan["reciprocal_only"]["wrong_directional"] == 53
    assert nan["guarded_reciprocal"]["directional_leads"] == 1
    assert nan["guarded_reciprocal"]["wrong_directional"] == 0
    attached = report["attached_answer_diagnostic"]
    assert (attached["cases"], attached["pairs"], attached["rule_directional"], attached["one_way_directional"], attached["guarded_reciprocal"]) == (486, 1258, 0, 94, 6)
    assert attached["review_categories"]["scope_sensitive_model_review"] == 78
    assert attached["forward_input_too_long"] == 2


def test_malformed_whole_model_response_fails_atomic(monkeypatch):
    monkeypatch.setattr(review,"score_pairs",lambda *a,**k:None)
    report=review.review_investigation("Claim",["Evidence"])
    assert report["status"]=="unavailable" and report["rows"]==[]
