import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.middleware import rate_limit
from app.services import adaptive_discovery as discovery
from app.services.contextual_reasoning import contextual_pair
from app.utils.rate_limiter import InMemoryRateLimiter


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "SHARED_DEMO_HISTORY", False)
    monkeypatch.setattr(rate_limit, "rate_limiter", InMemoryRateLimiter())
    return TestClient(app)


async def forbidden(*args, **kwargs):
    pytest.fail("External search must not run")


def test_plan_is_offline_and_claim_terms_only(client, monkeypatch):
    monkeypatch.setattr(discovery, "newsapi_provider", forbidden)
    r = client.post("/analysis/adaptive-discovery", json={"mode":"plan", "claim":"North Bridge reopened Monday",
        "seeds":["North Bridge was closed. Private seed SECRET123."]})
    assert r.status_code == 200
    body = r.json()
    step = body["trace"][0]
    assert step["status"] == "planned_only" and step["strategy"] == "missing_claim_terms"
    assert set(step["focus_terms"]) == {"reopened","monday"}
    assert "SECRET" not in step["query"] and "secret" not in step["question"]
    assert body["parts"][0]["initial"] == body["parts"][0]["final"]


def test_local_adapts_and_preserves_exact_passages(client, monkeypatch):
    monkeypatch.setattr(discovery, "newsapi_provider", forbidden)
    claim = "North Bridge reopened Monday after safety inspection."
    pool = ["North Bridge reopened on Monday.", "  North Bridge safety inspection was completed.  ",
            "North Bridge reopened on Monday.", "A North Bridge maintenance notice.", "An irrelevant report."]
    r = client.post("/analysis/adaptive-discovery", json={"mode":"local","claim":claim,"pool":pool,
        "seeds":["North Bridge closed."]})
    assert r.status_code == 200
    body = r.json()
    assert len(body["trace"]) == 2
    assert body["parts"][0]["final"]["missing_terms"] == ["after"]
    assert body["parts"][0]["initial"]["matched"] == 2
    assert body["trace"][1]["before"] == body["trace"][0]["after"]
    assert len({e["normalized_sha256"] for e in body["evidence"]}) == len(body["evidence"])
    assert pool[1] in [e["text"] for e in body["evidence"]]
    for row in body["parts"][0]["relations"]:
        passage = next(e["text"] for e in body["evidence"] if e["id"] == row["evidence_id"])
        assert {k:v for k,v in row.items() if k!="evidence_id"} == contextual_pair(claim,passage)


def test_no_lexical_matches_are_not_truth_decisions(client):
    r = client.post("/analysis/adaptive-discovery",json={"mode":"local","claim":"river bridge","pool":["bananas"]})
    assert r.status_code == 200
    assert r.json()["evidence"] == []
    assert r.json()["parts"][0]["state"] == "insufficient"
    assert all(s["status"]=="no_new_matches" for s in r.json()["trace"])


def test_round_robin_and_budget(client):
    r = client.post("/analysis/adaptive-discovery",json={"mode":"local","claim":"one;two;three;four","pool":["one","two","three","four"]})
    assert r.status_code == 200
    data = r.json()
    assert [(s["part_id"],s["round"]) for s in data["trace"]] == [(f"C{i}",rnd) for rnd in (1,2) for i in range(1,5)]
    assert all(len(s["evidence_ids"])<=2 for s in data["trace"])
    assert len(data["evidence"])<=16


def test_live_consent_provider_safe_query_and_source_metadata(client, monkeypatch):
    calls=[]
    async def provider(query, part, rnd, page, limit):
        calls.append((query,part,rnd,page,limit))
        return [{"text":"The river bridge reopened Monday.", "url":"https://example.org/story#text","publisher":"Reported"},
                {"text":"The river bridge reopened Monday.","url":"javascript:alert(1)"}]
    monkeypatch.setattr(discovery,"newsapi_provider",provider)
    r = client.post("/analysis/adaptive-discovery",json={"mode":"live","claim":"River bridge reopened Monday",
        "seeds":["River bridge closed. HIDDEN SEED TOKEN."],"allow_external_search":True})
    assert r.status_code==200
    body=r.json()
    assert len(calls)==2 and all(len(c[0])<=500 and "hidden" not in c[0] and c[4]==2 for c in calls)
    assert len(body["evidence"])==2
    assert body["evidence"][1]["url"]=="https://example.org/story"
    assert body["evidence"][1]["origin"]=="retrieved_snippet"
    assert body["trace"][1]["status"]=="no_new_matches"


def test_repeated_live_query_uses_second_page(client,monkeypatch):
    calls=[]
    async def provider(query,part,rnd,page,limit):
        calls.append((query,page))
        return []
    monkeypatch.setattr(discovery,"newsapi_provider",provider)
    r=client.post("/analysis/adaptive-discovery",json={"mode":"live","claim":"River bridge","allow_external_search":True})
    assert r.status_code==200
    assert calls[0][0]==calls[1][0] and [c[1] for c in calls]==[1,2]


@pytest.mark.parametrize("error,status",[(discovery.ProviderUnavailable(),"provider_unavailable"),
    (discovery.ProviderBlocked(),"provider_blocked")])
def test_provider_terminal_stops_remaining_searches(client,monkeypatch,error,status):
    calls=[]
    async def provider(*args):
        calls.append(args)
        raise error
    monkeypatch.setattr(discovery,"newsapi_provider",provider)
    r=client.post("/analysis/adaptive-discovery",json={"mode":"live","claim":"River bridge;Library opens",
        "allow_external_search":True,"seeds":["River bridge closed."]})
    assert r.status_code==200
    body=r.json()
    assert body["stop_reason"]==status and len(calls)==1
    assert [s["status"] for s in body["trace"]]==[status,"provider_skipped","provider_skipped","provider_skipped"]
    assert body["evidence"][0]["text"]=="River bridge closed."


@pytest.mark.parametrize("error,status",[(TimeoutError(),"timed_out"),(httpx.HTTPError("no"),"provider_error")])
def test_recoverable_provider_errors(client,monkeypatch,error,status):
    async def provider(*args): raise error
    monkeypatch.setattr(discovery,"newsapi_provider",provider)
    body=client.post("/analysis/adaptive-discovery",json={"mode":"live","claim":"River bridge","allow_external_search":True}).json()
    assert all(s["status"]==status for s in body["trace"])
    assert body["stop_reason"]=="round_budget_completed"


def test_unicode_query_safe_and_injection_free():
    part='मराठी भाषा २०२४ OR "evil" NOT AND (桥) '+'z'*100
    plan=discovery.focus_plan(part,set(),has_evidence=False)
    assert set(plan["focus_terms"]) <= discovery.terms(part)
    assert 'z'*100 not in plan["query"]
    assert '"not"' in plan["query"] or "not" not in plan["focus_terms"]
    assert len(plan["query"])<=500
    assert discovery.terms("मराठी") == {"मराठी"}


@pytest.mark.parametrize("payload",[
    {"claim":"bridge","mode":"live"},
    {"claim":"bridge","mode":"live","allow_external_search":"true"},
    {"claim":"bridge","allow_external_search":True},
    {"claim":"bridge","mode":"local"},
    {"claim":"bridge","mode":"plan","pool":["bridge"]},
    {"claim":"bridge","mode":"live","allow_external_search":True,"pool":["bridge"]},
    {"claim":"bridge","seeds":["x"]*13},
    {"claim":"bridge","mode":"local","pool":["x"]*41},
    {"claim":"bridge","seeds":["x"*2001]},
    {"claim":"bridge","seeds":[" "]},
    {"claim":"a;b;c;d;e"},
    {"claim":"bridge","question":"untrusted"},
    {"claim":"bridge","seeds":["bad\x00"]},
])
def test_invalid_requests_never_call_provider(client,monkeypatch,payload):
    monkeypatch.setattr(discovery,"newsapi_provider",forbidden)
    assert client.post("/analysis/adaptive-discovery",json=payload).status_code==422


def test_rate_limit_and_no_store(client,monkeypatch):
    monkeypatch.setattr(settings,"RATE_LIMIT_ENABLED",True)
    monkeypatch.setattr(settings,"RATE_LIMIT_ANALYSIS_PER_WINDOW",1)
    r=client.post("/analysis/adaptive-discovery",json={"claim":"bridge"})
    assert r.status_code==200 and r.headers["cache-control"]=="no-store"
    assert client.post("/analysis/adaptive-discovery",json={"claim":"bridge"}).status_code==429


def test_aggregate_report_includes_regressions():
    path=Path(__file__).resolve().parents[2]/"frontend/src/app/data/adaptiveDiscoveryReport.json"
    report=json.loads(path.read_text())
    for name in ("full_pool","bounded_40"):
        x=report[name]
        assert x["queries"]==591
        assert x["initial_top_2"]["known_attachment_hits"]<=x["neutral_top_4"]["known_attachment_hits"]
        assert x["adaptive_top_4"]["known_attachment_hits"]-x["neutral_top_4"]["known_attachment_hits"]==x["attachment_gains"]-x["attachment_losses"]
        assert x["attachment_losses"]>0 and x["coverage_regressed"]>0
        assert x["neutral_top_4"]["mean_selected"]<=4 and x["adaptive_top_4"]["mean_selected"]<=4
