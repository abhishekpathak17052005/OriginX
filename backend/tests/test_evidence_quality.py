import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.middleware import rate_limit
from app.services.contextual_reasoning import contextual_pair
from app.services.evidence_quality import (
    temporal_cues,numeric_cues,mention,review_quality,
)
from app.utils.rate_limiter import InMemoryRateLimiter


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings,"SHARED_DEMO_HISTORY",False)
    monkeypatch.setattr(rate_limit,"rate_limiter",InMemoryRateLimiter())
    return TestClient(app)


def audit(claim,passage,anchors=None,**metadata):
    return review_quality(claim,[{"passage":passage,**metadata}],anchors or [])["parts"][0]["rows"][0]


def test_absolute_relative_invalid_dates_and_offsets():
    raw="😀 12 January 2026; Jan 12, 2026; 2026-01-12; 30 February 2026; 01/02/26; tomorrow"
    rows=temporal_cues(raw)
    assert [r["value"] for r in rows]==["2026-01-12"]*3+[None]*3
    assert [r["kind"] for r in rows]==["absolute"]*3+["invalid_date","ambiguous_date","relative_date"]
    assert all(raw[r["start"]:r["end"]]==r["text"] for r in rows)


def test_publication_date_separate_from_date_mentions():
    row=audit("The meeting occurred on 12 Jan 2026.","The meeting occurred on 2026-01-13.",published_on="2026-01-12")
    assert row["dates"][0]["status"]=="different_date_mentions"
    assert row["publication_dates"][0]["relative_to_claim_dates"]==[{"claim_date":"2026-01-12","order":"same"}]
    assert row["relation"]["label"]=="insufficient"


def test_no_date_mention_is_not_conflict():
    row=audit("The council meeting happened on 2026-01-12.","A report is available.",published_on="2026-01-15")
    assert row["dates"][0]["status"]=="no_absolute_date_mention"
    assert row["publication_dates"][0]["relative_to_claim_dates"][0]["order"]=="after"


def test_relative_date_does_not_infer_calendar_from_publication():
    row=audit("The road will close tomorrow.","The road will close today.",published_on="2026-01-12")
    assert row["dates"][0]["status"]=="claim_date_unresolved"
    assert row["publication_dates"][0]["relative_to_claim_dates"]==[]


def test_numeric_aliases_dates_excluded_and_offsets():
    text="😀 2026-01-12 had 1,200 passengers, −2.5 kilometres, 10 percent, 3 percentage points."
    rows=numeric_cues(text,temporal_cues(text))
    assert [(r["value"],r["unit"]) for r in rows]==[("1200",""),("-2.5","km"),("10","%"),("3","percentage points")]
    assert all(text[r["start"]:r["end"]]==r["text"] for r in rows)


def test_numeric_units_and_mixed_values_not_truth():
    row=audit("The rate was 10 percent.","The unrelated rate was 10% and another was 12 percent, 10 percentage points.")
    n=row["numbers"][0]
    assert n["status"]=="matching_literal"
    assert [v["value"] for v in n["other_literals"]]==["12"]
    assert all(v["unit"]=="%" for v in n["matches"]+n["other_literals"])


def test_numeric_different_unit_no_comparable_literal():
    row=audit("The distance was 2 km.","The package weighed 2 kg.")
    assert row["numbers"][0]["status"]=="no_comparable_literal"
    assert row["relation"]["label"]=="insufficient"


def test_numeric_typed_conversion_remains_independent():
    claim="The training lasts 150 minutes."
    passage="The training lasts 2 hours and 30 minutes."
    row=audit(claim,passage)
    assert row["numbers"][0]["status"]=="different_comparable_literals"
    assert row["relation"]==contextual_pair(claim,passage)
    assert row["relation"]["label"]=="support_candidate"


def test_entity_anchor_sequence_unicode_and_boundary():
    assert mention("😀 मराठी भाषा बोलतो", "मराठी भाषा")=={"start":2,"end":12,"text":"मराठी भाषा"}
    assert mention("The North Bridgeway reopened.","North Bridge") is None
    assert mention("Bank India","Bank of India") is None
    assert mention("BANK OF INDIA","Bank of India")["text"]=="BANK OF INDIA"


def test_anchor_applicable_only_to_relevant_claim_part():
    report=review_quality("North Bridge reopened; The road closed.",[{"passage":"South Bridge reopened."}],["North Bridge","road"])
    assert [r["anchor"] for r in report["parts"][0]["rows"][0]["entities"]]==["North Bridge"]
    assert [r["anchor"] for r in report["parts"][1]["rows"][0]["entities"]]==["road"]
    assert report["parts"][0]["rows"][0]["entities"][0]["match"] is None


def test_quote_verbatim_echo_not_attribution():
    claim='The mayor said “amber lantern remains closed”.'
    passage='The mayor denied saying “amber lantern remains closed”.'
    row=audit(claim,passage)
    q=row["quotes"][0]
    assert q["status"]=="verbatim_in_quoted_text"
    assert "denied" in q["context"]["text"]
    assert row["relation"]==contextual_pair(claim,passage)


def test_quote_unquoted_echo_and_altered_quote():
    claim='The official said "amber lantern remains closed".'
    row=audit(claim,"The article repeated amber lantern remains closed.")
    assert row["quotes"][0]["status"]=="verbatim_in_passage"
    row=audit(claim,'The official stated “amber lantern remains open”.')
    assert row["quotes"][0]["status"]=="similar_quote_review"
    assert row["quotes"][0]["match"]["text"]=="amber lantern remains open"


def test_quote_context_exact_offsets_and_no_match():
    claim='The notice said “amber lantern remains closed”.'
    passage='😀 A report stated “amber lantern remains closed” yesterday.'
    q=audit(claim,passage)["quotes"][0]
    assert passage[q["match"]["start"]:q["match"]["end"]]==q["match"]["text"]
    assert passage[q["context"]["start"]:q["context"]["end"]]==q["context"]["text"]
    assert audit(claim,"An unrelated report.")["quotes"][0]["status"]=="not_found"


def test_opposing_candidates_reciprocal_and_duplicates():
    claim="The road will be closed for 2 hours tomorrow for maintenance."
    challenge="The road will be closed for 3 hours tomorrow for maintenance."
    result=review_quality(claim,[{"passage":claim},{"passage":claim.upper(),"publisher":"copy"},{"passage":challenge},{"passage":"A cafeteria was opened."}],[])
    assert result["input_records"]==4 and result["unique_passages"]==3
    assert len(result["records"][0]["observations"])==2
    pairs=result["parts"][0]["opposing_candidates"]
    assert len(pairs)==1 and pairs[0]["direct_reciprocal_conflict"]
    assert (pairs[0]["support_id"],pairs[0]["challenge_id"])==("E1","E2")


def test_cue_display_bounds():
    claim=" ".join(f"{i} km" for i in range(1,20))
    passage=claim
    result=audit(claim,passage)
    assert len(result["numbers"])==len(result["passage_numbers"])==12
    assert result["cue_counts"]["claim_numbers"]==19


@pytest.mark.parametrize("payload",[
    {"claim":"bridge","records":[]},
    {"claim":"bridge","records":[{"passage":" "}]},
    {"claim":"bridge","records":[{"passage":"bad\x00"}]},
    {"claim":"bridge","records":[{"passage":"x"}]*13},
    {"claim":"bridge","records":[{"passage":"x"*2001}]},
    {"claim":"a;b;c;d;e","records":[{"passage":"x"}]},
    {"claim":"bridge","records":[{"passage":"x"}],"anchors":["other"]},
    {"claim":"bridge","records":[{"passage":"x"}],"anchors":["bridge","BRIDGE"]},
    {"claim":"bridge","records":[{"passage":"x","published_on":"2026-02-30"}]},
    {"claim":"bridge","records":[{"passage":"x","published_on":"01/02/2026"}]},
    {"claim":"bridge","records":[{"passage":"x","verdict":"true"}]},
    {"claim":"bridge","records":[{"passage":"x"}],"allow_external_search":True},
])
def test_strict_http_request(client,payload):
    assert client.post("/analysis/evidence-quality",json=payload).status_code==422


def test_http_safe_source_metadata_no_store(client):
    r=client.post("/analysis/evidence-quality",json={"claim":"bridge","records":[
        {"passage":"bridge","url":"javascript:alert(1)","publisher":"submitted"},
        {"passage":"BRIDGE","url":"https://example.org/a#fragment","published_on":"2026-01-02"}]})
    assert r.status_code==200 and r.headers["cache-control"]=="no-store"
    data=r.json()
    assert data["unique_passages"]==1
    obs=data["records"][0]["observations"]
    assert obs[0]["url"] is None and obs[1]["url"]=="https://example.org/a"
    assert obs[1]["exact_text"]=="BRIDGE"


def test_rate_limit(client,monkeypatch):
    monkeypatch.setattr(settings,"RATE_LIMIT_ENABLED",True)
    monkeypatch.setattr(settings,"RATE_LIMIT_ANALYSIS_PER_WINDOW",1)
    p={"claim":"bridge","records":[{"passage":"bridge"}]}
    assert client.post("/analysis/evidence-quality",json=p).status_code==200
    assert client.post("/analysis/evidence-quality",json=p).status_code==429


def test_aggregate_report_controlled_not_accuracy():
    path=Path(__file__).resolve().parents[2]/"frontend/src/app/data/evidenceQualityReport.json"
    report=json.loads(path.read_text())
    assert report["records"]==591 and report["controlled_variants"]==240
    for k,v in report["controlled_checks"].items():
        if k.endswith("_checks"):
            assert report["controlled_checks"][k.replace("_checks","_passed")]==v
    assert "fictional" in " ".join(report["limitations"])


def test_quote_word_fragment_is_not_verbatim():
    row=audit('The mayor said “go”.','The notice stated “good”.')
    assert row["quotes"][0]["status"]=="not_found"
