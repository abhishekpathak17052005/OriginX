import hashlib
import json
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.middleware import rate_limit
from app.routes import analysis
from app.services.contextual_reasoning import contextual_pair, parse_measure, parse_frame, review_model_comparison
from app.services.evidence_reasoning import reason_pair
from app.services.evidence_graph import build_evidence_graph
from app.services.source_provenance import build_provenance
from app.services.local_nli import verify_manifest_files, NliUnavailable
from app.utils.rate_limiter import InMemoryRateLimiter

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from benchmark_evidence_reasoning import evaluate
from benchmark_public_sources import load_cases
from evaluate_labeled_nli import select_cases, metrics, evaluate as evaluate_dataset
from provision_nli_model import build_manifest, LABELS


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings,"SHARED_DEMO_HISTORY",False)
    monkeypatch.setattr(rate_limit,"rate_limiter",InMemoryRateLimiter())
    return TestClient(app)


FIXTURES=json.loads((ROOT/"benchmarks/contextual_reasoning_cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case",FIXTURES,ids=[c["id"] for c in FIXTURES])
def test_authored_contextual_contract(case):
    result=contextual_pair(case["claim"],case["passage"])
    assert result["label"]==case["expected"]
    assert result["baseline"]["label"]==reason_pair(case["claim"],case["passage"])["label"]


def test_reproducible_public_challenge_and_old_contract():
    _,cases=load_cases()
    assert evaluate(cases)["correct"]==8
    report=evaluate(cases,contextual_pair)
    assert report["correct"]==15 and report["total"]==17
    assert {m["id"] for m in report["mismatches"]}=={"crater-lake-1","crater-lake-2"}
    old=json.loads((ROOT/"benchmarks/evidence_reasoning_cases.json").read_text())
    assert evaluate(old)["correct"]==38 # original baseline remains unchanged
    assert {m["id"] for m in evaluate(old,contextual_pair)["mismatches"]}=={"hi10","mr10"}


def test_explicit_approximate_alternative_is_not_exact():
    r=contextual_pair("The duration of the project is 655 hours.","The project lasts 27.3 days (approximately 655 hours).")
    assert r["label"]=="insufficient"
    assert r["rule"]=="rounded_measurement_overlap"
    assert contextual_pair("The duration of the project is 27.3 days.","The project lasts 27.3 days (approximately 655 hours).")["label"]=="support_candidate"


def test_exact_unit_math_and_scope_metadata():
    result=contextual_pair("The duration of the training is 150 minutes.","The training lasts 2 hours and 30 minutes.")
    ctx=result["contextual_alignment"]
    assert ctx["scope_matches"] and ctx["measurement_match"]
    assert ctx["claim"]["measurement"]["canonical_values"]==["9000"]
    assert ctx["passage"]["measurement"]["canonical_values"]==["9000"]
    assert result["baseline"]["label"]=="insufficient"
    assert parse_measure("1,500 meters").payload()["canonical_values"]==["1500"]
    assert parse_measure("594 meters (m)").values[0]==594
    assert parse_measure("3 hours and 75 minutes") is None


def test_indefinite_subject_and_qualifiers_not_dropped():
    assert contextual_pair("The road will be closed for 2 hours.","A road will close for 2 hours.")["label"]=="insufficient"
    assert contextual_pair("The training lasts 2 hours.","The duration of the training is not 2 hours.")["label"]=="insufficient"
    assert parse_frame("शायद सड़क २ घंटे बंद रहेगी।") is None
    assert parse_frame("कदाचित रस्ता २ तास बंद राहणार आहे.") is None
    assert contextual_pair("The training lasts 2 hours.","The training lasts 2 hours and 30 minutes if approved.")["label"]=="insufficient"


def test_default_route_v2_and_explicit_baseline(client,monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail("Offline contextual analysis must not call network or model")
    monkeypatch.setattr("requests.sessions.Session.request",forbidden)
    monkeypatch.setattr(analysis,"score_pairs",forbidden)
    data={"claim":"The road will be closed for 2 hours.","passages":["सड़क १२० मिनट बंद रहेगी।"]}
    v2=client.post("/analysis/evidence-reasoning",json=data)
    assert v2.status_code==200 and v2.json()["version"]=="evidence-reasoning-v2"
    assert v2.json()["counts"]["support_candidate"]==1 and v2.json()["baseline_counts"]["insufficient"]==1
    baseline=client.post("/analysis/evidence-reasoning",json={**data,"comparison":"rules"}).json()
    assert baseline["version"]=="evidence-reasoning-v1" and baseline["counts"]["insufficient"]==1
    assert v2.headers["Cache-Control"]=="no-store"


def test_model_unavailable_retains_contextual_explicitly(client,monkeypatch):
    def unavailable(*args,**kwargs):raise NliUnavailable("secret local model path")
    monkeypatch.setattr(analysis,"score_pairs",unavailable)
    d={"claim":"The training lasts 2 hours.","passages":["The duration of the training is 120 minutes."],"comparison":"contextual_and_nli"}
    r=client.post("/analysis/evidence-reasoning",json=d)
    assert r.status_code==200
    data=r.json()
    assert data["nli_status"]=="unavailable" and data["nli"] is None and "secret" not in r.text
    assert data["counts"]["support_candidate"]==1


def test_model_disagreement_and_neutral_are_not_overrides(client,monkeypatch):
    data={"claim":"The training lasts 2 hours.","passages":["The duration of the training is 120 minutes.","The duration of the training is 3 hours.","The training may take 2 hours.","The workshop lasts 2 hours."],"comparison":"contextual_and_nli"}
    model={"model":"fixture-mock","revision":"a"*40,"status":"scored","rows":[{"prediction":"contradiction"},{"prediction":"neutral"},{"prediction":"entailment"},{"prediction":None}]}
    monkeypatch.setattr(analysis,"score_pairs",lambda *args:model)
    r=client.post("/analysis/evidence-reasoning",json=data).json()
    assert r["nli_review"]==["disagreement_review","model_neutral_review","model_only_review","both_unresolved"]
    assert [x["label"] for x in r["rows"]]==["support_candidate","contradiction_candidate","insufficient","insufficient"]
    assert r["nli"]==model
    assert review_model_comparison([{"label":"insufficient"}],[{"prediction":"neutral"}])==["model_neutral_rule_unresolved"]


def test_malformed_model_row_count_does_not_return_fake_data(client,monkeypatch):
    monkeypatch.setattr(analysis,"score_pairs",lambda *args:{"rows":[]})
    r=client.post("/analysis/evidence-reasoning",json={"claim":"The road is open.","passages":["The road is closed."],"comparison":"contextual_and_nli"})
    assert r.status_code==200 and r.json()["nli_status"]=="unavailable" and r.json()["nli"] is None


def test_graph_and_provenance_integrate_v2_without_changing_claim_verdict():
    claim="The training lasts 2 hours."
    passage="The duration of the training is 120 minutes."
    graph=build_evidence_graph(claim,[{"title":"Training notice","description":passage,"source":"Example"}],provenance="newsapi")
    assert graph["reasoning"]["version"]=="evidence-reasoning-v2"
    relevant=[p for n in graph["nodes"] if n["kind"]=="article" for p in n["passages"] if p["text"]==passage]
    assert relevant[0]["reasoning"]["label"]=="support_candidate"
    report=build_provenance(claim,[{"title":"Training notice","body":passage}],mode="submitted")
    assert report["reasoning_version"]=="evidence-reasoning-v2" and report["coverage"]["support_candidates"]==1
    assert report["documents"][0]["passages"][0]["excerpt"]==passage


def test_model_files_inventory_and_mapping(tmp_path):
    (tmp_path/"config.json").write_text(json.dumps({"id2label":LABELS,"model_type":"xlm-roberta"}))
    (tmp_path/"model.safetensors").write_bytes(b"fixture-only-not-real-model")
    (tmp_path/"tokenizer.json").write_text("{}")
    manifest=build_manifest(tmp_path,"a"*40)
    assert manifest["id2label"]==LABELS
    assert manifest["files"]["model.safetensors"]==hashlib.sha256(b"fixture-only-not-real-model").hexdigest()
    verify_manifest_files(tmp_path,manifest)
    (tmp_path/"model.safetensors").write_bytes(b"changed")
    with pytest.raises(ValueError,match="fingerprint mismatch"):verify_manifest_files(tmp_path,manifest)
    (tmp_path/"model.safetensors").write_bytes(b"fixture-only-not-real-model")
    (tmp_path/"unexpected.py").write_text("# unexpected loader input")
    with pytest.raises(ValueError,match="Unlisted"):verify_manifest_files(tmp_path,manifest)
    with pytest.raises(ValueError):verify_manifest_files(tmp_path,{"files":{"../missing":"a"*64}})
    (tmp_path/"config.json").write_text(json.dumps({"id2label":{"0":"neutral","1":"entailment","2":"contradiction"},"model_type":"xlm-roberta"}))
    with pytest.raises(ValueError,match="label order"):build_manifest(tmp_path,"a"*40)


def test_external_dataset_loader_and_unresolved_not_neutral(tmp_path):
    path=tmp_path/"test.tsv"
    path.write_text("language\tgold_label\tsentence1\tsentence2\tpairID\n"
                    "en\tentailment\tThe road is closed.\tThe road is closed.\t1\n"
                    "en\tcontradiction\tThe road is not closed.\tThe road is closed.\t2\n"
                    "en\tneutral\tThe road is closed.\tThe museum is open.\t3\n"
                    "hi\tentailment\tA\tB\t1\n",encoding="utf-8")
    cases,count=select_cases(path,"xnli",["en"],1,"seed")
    assert count=={"en":{"entailment":1,"contradiction":1,"neutral":1}}
    assert cases==select_cases(path,"xnli",["en"],1,"seed")[0]
    result=metrics([("entailment","entailment"),("contradiction","unresolved"),("neutral","unresolved")])
    assert result["correct"]==1 and result["unresolved"]==2 and result["confusion_matrix"]["neutral"]["unresolved"]==1
    assert result["accuracy_when_decided"]==1 and result["coverage"]==pytest.approx(1/3)
    with pytest.raises(ValueError):select_cases(path,"xnli",["mr"],1,"seed")


def test_custom_labeled_dataset_requires_provenance_and_unique_ids(tmp_path):
    path=tmp_path/"test.jsonl"
    rows=[{"id":str(i),"language":"mr","label":label,"premise":"Text A","hypothesis":"Text B","source":"authored fixture, not independent"} for i,label in enumerate(("entailment","contradiction","neutral"))]
    path.write_text("\n".join(json.dumps(x) for x in rows),encoding="utf-8")
    cases,_=select_cases(path,"jsonl",["mr"],1,"s")
    assert evaluate_dataset(cases,lambda r:"unresolved")["overall"]["correct"]==0
    path.write_text("\n".join(json.dumps(x) for x in rows+[rows[0]]),encoding="utf-8")
    with pytest.raises(ValueError,match="Duplicate"):select_cases(path,"jsonl",["mr"],1,"s")
    rows[0].pop("source")
    path.write_text("\n".join(json.dumps(x) for x in rows),encoding="utf-8")
    with pytest.raises(ValueError,match="provenance"):select_cases(path,"jsonl",["mr"],1,"s")
