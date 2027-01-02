"""All submitted judgments in these tests are fictional fixtures, not human labels."""
from copy import deepcopy
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.middleware import rate_limit
from app.services import case_store as store
from app.services import human_review as review
from app.utils.rate_limiter import InMemoryRateLimiter

PW="test-only-review-password"
NAMES=("owner","alice","bob","adjudicator","outsider")
ROOT="/cases/reviews"


@pytest.fixture
def workspace(tmp_path,monkeypatch):
    monkeypatch.setattr(settings,"CASE_DB_PATH",str(tmp_path/"cases.sqlite"))
    monkeypatch.setattr(settings,"SHARED_DEMO_HISTORY",False)
    monkeypatch.setattr(settings,"RATE_LIMIT_ENABLED",False)
    monkeypatch.setattr(rate_limit,"rate_limiter",InMemoryRateLimiter())
    store.initialize()
    for name in NAMES:
        store.provision_user(name,PW)
    c=TestClient(app)
    headers={}
    for name in NAMES:
        r=c.post("/cases/session/login",json={"username":name,"password":PW})
        assert r.status_code==200
        headers[name]={"Authorization":"Bearer "+r.json()["access_token"]}
    return c,headers


def make_case(c,h,body="The road will be closed for 2 hours tomorrow for maintenance.",claim="The road will be closed for 2 hours tomorrow for maintenance."):
    r=c.post("/cases",headers=h,json={"title":"Synthetic review","claim":claim,"authorized":True,"retention_days":7})
    assert r.status_code==201
    case=r.json()
    r=c.post(f"/cases/{case['id']}/documents",headers=h,json={"version":case["version"],"authorized":True,"document":{
        "body":body,"title":"Fictional source","publisher":"Synthetic","url":"https://example.org/notice"}})
    assert r.status_code==201
    return r.json()


def payload(case,**overrides):
    doc=case["documents"][0]
    return {"case_id":case["id"],"case_version":case["version"],"document_id":doc["id"],"start":0,
            "end":len(doc["document"]["body"]),"language":"en","reviewer_a":"alice","reviewer_b":"bob",
            "adjudicator":"adjudicator","authorized":True,**overrides}


def assign(c,h,case,**overrides):
    o=c.post(ROOT+"/tasks",headers=h,json=payload(case,**overrides))
    assert o.status_code==201,o.text
    return o.json()


def judgment(rel="entailment",rationale="Fictional test-only judgment.",**overrides):
    return {"relation":rel,"source_fidelity":"verified","language_fidelity":"verified","clarity":"clear",
            "dimensions":{"entity":"aligned","date":"aligned","number":"aligned","quotation":"not_applicable"},
            "rationale":rationale,"independent":True,**overrides}


def submit(c,h,t,j=None,adjud=False,**extra):
    return c.post(ROOT+"/tasks/"+t["id"]+("/adjudicate" if adjud else "/first-pass"),headers=h,
                  json={"snapshot_sha256":t["snapshot_sha256"],"judgment":j or judgment(),**extra})


def read(c,h,t):
    return c.get(ROOT+"/tasks/"+t["id"],headers=h)


def test_blind_consensus_end_to_end(workspace):
    c,h=workspace
    case=make_case(c,h["owner"],body="😀 The road will be closed for 2 hours tomorrow for maintenance. Private unrelated remainder.")
    body=case["documents"][0]["document"]["body"]
    excerpt="The road will be closed for 2 hours tomorrow for maintenance."
    t=assign(c,h["owner"],case,start=2,end=2+len(excerpt))
    assert t["snapshot"]["passage"]==excerpt
    assert t["role"]=="owner" and t["state"]=="waiting_first_pass"
    assert read(c,h["outsider"],t).status_code==404
    assert c.get("/cases/"+case["id"],headers=h["alice"]).status_code==404
    a=read(c,h["alice"],t).json()
    assert a["snapshot"]["passage"]==excerpt and "Private unrelated" not in str(a)
    assert a["assignments"] is None and a["first_pass"]==[] and a["final"] is None
    early=read(c,h["adjudicator"],t).json()
    assert early["snapshot"] is None and early["snapshot_sha256"] is None
    assert submit(c,h["alice"],t).status_code==200
    peer=read(c,h["bob"],t).json()
    assert peer["first_pass"]==[] and peer["final"] is None and peer["own_judgment"] is None
    assert read(c,h["owner"],t).json()["first_pass"]==[]
    assert submit(c,h["alice"],t).status_code==409
    assert submit(c,h["bob"],t).status_code==200
    completed=read(c,h["owner"],t).json()
    assert completed["state"]=="consensus_retain" and len(completed["first_pass"])==2
    assert read(c,h["alice"],t).json()["first_pass"]==[]
    assert read(c,h["adjudicator"],t).json()["snapshot"] is None
    assert submit(c,h["adjudicator"],t,judgment(decision="retain"),adjud=True).status_code==409
    m=c.get(ROOT+"/metrics/"+case["id"],headers=h["owner"]).json()
    assert m["paired"]==1 and m["relation_agreement"]==1 and m["cohen_kappa"] is None
    assert m["retained"]==1 and m["rule_comparison"]["correct_directional"]==1
    exported=c.get(ROOT+"/export/"+case["id"],headers=h["owner"])
    assert exported.status_code==200 and exported.json()["status"]=="self_attested_candidates_not_promoted"
    assert c.get(ROOT+"/export/"+case["id"],headers=h["alice"]).status_code==404
    assert c.get(ROOT+"/metrics/"+case["id"],headers=h["bob"]).status_code==404


def test_disagreement_adjudication_and_exclusion(workspace):
    c,h=workspace
    case=make_case(c,h["owner"])
    t=assign(c,h["owner"],case)
    assert submit(c,h["alice"],t).status_code==200
    assert submit(c,h["adjudicator"],t,judgment(decision="retain"),adjud=True).status_code==409
    assert submit(c,h["bob"],t,judgment("contradiction")).status_code==200
    adj=read(c,h["adjudicator"],t).json()
    assert adj["state"]=="needs_adjudication" and len(adj["first_pass"])==2
    assert adj["assignments"] is None and all("reviewer_id" not in v for v in adj["first_pass"])
    assert c.get(ROOT+"/export/"+case["id"],headers=h["owner"]).status_code==409
    assert submit(c,h["adjudicator"],t,judgment("cannot_determine",decision="retain"),adjud=True).status_code==422
    assert submit(c,h["bob"],t,judgment(decision="retain"),adjud=True).status_code==409
    result=submit(c,h["adjudicator"],t,judgment("cannot_determine",decision="exclude",source_fidelity="uncertain"),adjud=True)
    assert result.status_code==200 and result.json()["state"]=="adjudicated_exclude"
    assert c.get(ROOT+"/export/"+case["id"],headers=h["owner"]).status_code==409
    assert c.get(ROOT+"/metrics/"+case["id"],headers=h["owner"]).json()["relation_agreement"]==0


def test_dimension_disagreement_escalates_and_retains_after_adjudication(workspace):
    c,h=workspace
    case=make_case(c,h["owner"])
    t=assign(c,h["owner"],case)
    a=judgment()
    b=deepcopy(a)
    b["dimensions"]["date"]="uncertain"
    assert submit(c,h["alice"],t,a).status_code==200
    assert submit(c,h["bob"],t,b).status_code==200
    assert read(c,h["adjudicator"],t).json()["state"]=="needs_adjudication"
    assert submit(c,h["adjudicator"],t,dict(a,decision="retain"),adjud=True).status_code==200
    m=c.get(ROOT+"/metrics/"+case["id"],headers=h["owner"]).json()
    assert m["relation_agreement"]==1 and m["dimension_agreement"]["date_agreement"]==0 and m["export_ready"]


def test_invalid_assignment_and_cross_owner(workspace):
    c,h=workspace
    case=make_case(c,h["owner"])
    for x in ({"reviewer_a":"owner"},{"reviewer_b":"alice"},{"adjudicator":"missing-user"},{"authorized":False},
              {"authorized":"true"},{"end":25000},{"start":10,"end":1},{"case_version":1}):
        assert c.post(ROOT+"/tasks",headers=h["owner"],json=payload(case,**x)).status_code in (409,422)
    assert c.post(ROOT+"/tasks",headers=h["outsider"],json=payload(case)).status_code==404
    t=assign(c,h["owner"],case)
    assert c.post(ROOT+"/tasks",headers=h["owner"],json=payload(case,language="hi")).status_code==409
    assert c.get(ROOT+"/tasks",headers=h["outsider"]).json()["items"]==[]
    assert c.get(ROOT+"/tasks",headers=h["bob"]).json()["items"][0]["id"]==t["id"]
    assert c.get(ROOT+"/tasks",headers=h["alice"],params={"case_id":case["id"]}).status_code==404


def test_invalid_judgments_owner_and_attestation(workspace):
    c,h=workspace
    case=make_case(c,h["owner"])
    t=assign(c,h["owner"],case)
    for j in (judgment(independent=False),judgment(independent=1),judgment(independent="true"),
              judgment(rationale="short"),judgment(rationale="valid words\x00 here"),judgment(relation="true"),
              judgment(decision="retain")):
        assert submit(c,h["alice"],t,j).status_code==422
    assert submit(c,h["owner"],t).status_code==409
    bad=dict(t,snapshot_sha256="0"*64)
    assert submit(c,h["alice"],bad).status_code==409
    assert submit(c,h["outsider"],t).status_code==404
    assert read(c,h["alice"],t).json()["own_judgment"] is None


def test_concurrent_duplicate_first_pass_lock(workspace):
    c,h=workspace
    case=make_case(c,h["owner"])
    t=assign(c,h["owner"],case)
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses=sorted(pool.map(lambda _:submit(c,h["alice"],t).status_code,range(2)))
    assert statuses==[200,409]


def test_revoke_and_document_deletion_cascade(workspace):
    c,h=workspace
    case=make_case(c,h["owner"])
    t=assign(c,h["owner"],case)
    assert submit(c,h["alice"],t).status_code==200
    assert c.delete(ROOT+"/tasks/"+t["id"],headers=h["alice"]).status_code==404
    assert c.delete(ROOT+"/tasks/"+t["id"],headers=h["owner"]).status_code==200
    assert read(c,h["alice"],t).status_code==404
    t=assign(c,h["owner"],case)
    doc=case["documents"][0]
    assert c.request("DELETE",f"/cases/{case['id']}/documents/{doc['id']}",headers=h["owner"],json={"version":case["version"]}).status_code==200
    assert read(c,h["bob"],t).status_code==404
    with store.database() as db:
        assert db.execute("SELECT count(*) FROM review_judgments").fetchone()[0]==0


def test_closed_case_pauses_review(workspace):
    c,h=workspace
    case=make_case(c,h["owner"])
    t=assign(c,h["owner"],case)
    r=c.patch("/cases/"+case["id"],headers=h["owner"],json={"title":case["title"],"notes":"","state":"closed","version":case["version"]})
    assert r.status_code==200
    assert submit(c,h["alice"],t).status_code==409
    assert read(c,h["alice"],t).status_code==200
    r=c.patch("/cases/"+case["id"],headers=h["owner"],json={"title":case["title"],"notes":"","state":"open","version":r.json()["version"]})
    assert r.status_code==200 and submit(c,h["alice"],t).status_code==200


def test_expiry_and_account_deletion_cascade(workspace,monkeypatch):
    c,h=workspace
    case=make_case(c,h["owner"])
    t=assign(c,h["owner"],case)
    with store.database() as db,store.transaction(db):
        db.execute("UPDATE cases SET expires_at=? WHERE id=?",(store.now()-1,case["id"]))
    assert read(c,h["alice"],t).status_code==404
    assert c.get(ROOT+"/tasks",headers=h["alice"]).json()["items"]==[]
    store.purge_expired()
    with store.database() as db:
        assert db.execute("SELECT count(*) FROM review_tasks").fetchone()[0]==0
    case=make_case(c,h["owner"])
    t=assign(c,h["owner"],case)
    store.delete_user("alice")
    assert read(c,h["bob"],t).status_code==404


def test_tampered_snapshot_and_judgment_refused(workspace):
    c,h=workspace
    case=make_case(c,h["owner"])
    t=assign(c,h["owner"],case)
    assert submit(c,h["alice"],t).status_code==200
    with store.database() as db,store.transaction(db):
        db.execute("UPDATE review_judgments SET data='{}' WHERE task_id=?",(t["id"],))
    assert read(c,h["bob"],t).status_code==409
    assert c.get(ROOT+"/metrics/"+case["id"],headers=h["owner"]).status_code==409
    with store.database() as db,store.transaction(db):
        db.execute("DELETE FROM review_judgments WHERE task_id=?",(t["id"],))
        db.execute("UPDATE review_tasks SET snapshot='{}' WHERE id=?",(t["id"],))
    assert read(c,h["alice"],t).status_code==409


def test_explicit_v1_migration_preserves_case_and_session(workspace):
    c,h=workspace
    case=make_case(c,h["owner"])
    with store.database() as db,store.transaction(db):
        db.execute("DROP TABLE review_judgments")
        db.execute("DROP TABLE review_tasks")
        db.execute("PRAGMA user_version=1")
    assert c.get("/cases/"+case["id"],headers=h["owner"]).status_code==200
    assert c.get(ROOT+"/capabilities",headers=h["owner"]).json()["status"]=="migration_required"
    assert c.get(ROOT+"/tasks",headers=h["owner"]).status_code==503
    assert store.migrate_reviews()=="migrated" and store.migrate_reviews()=="already_current"
    assert c.get("/cases/"+case["id"],headers=h["owner"]).json()["documents"]==case["documents"]
    assert assign(c,h["owner"],case)["state"]=="waiting_first_pass"


def test_unauthenticated_and_unresolved_candidate_export(workspace):
    c,h=workspace
    case=make_case(c,h["owner"])
    t=assign(c,h["owner"],case)
    assert c.get(ROOT+"/tasks").status_code==401
    assert read(c,{},t).status_code==401
    assert c.post(ROOT+"/tasks",json=payload(case)).status_code==401
    assert c.get(ROOT+"/export/"+case["id"],headers=h["owner"]).status_code==409
    r=c.get(ROOT+"/tasks",headers=h["owner"])
    assert r.headers["cache-control"]=="no-store"


def test_metric_abstention_not_neutral_correct(workspace):
    c,h=workspace
    case=make_case(c,h["owner"],claim="The bridge reopened on Monday.",body="The library held a meeting.")
    t=assign(c,h["owner"],case)
    for who in ["alice","bob"]:
        assert submit(c,h[who],t,judgment("neutral")).status_code==200
    m=c.get(ROOT+"/metrics/"+case["id"],headers=h["owner"]).json()
    assert m["retained"]==1 and m["rule_comparison"]["abstained"]==1
    assert m["rule_comparison"]["directional"]==m["rule_comparison"]["correct_directional"]==0
    assert m["rule_comparison"]["missed_directional"]==m["rule_comparison"]["directional_on_neutral"]==0


def test_metric_error_categories(workspace):
    c,h=workspace
    examples=[
        ("The road will be closed for 2 hours tomorrow for maintenance.","The road will be closed for 2 hours tomorrow for maintenance.","neutral","directional_on_neutral"),
        ("The bridge reopened Monday.","The library held a meeting.","entailment","missed_directional"),
        ("The road will be closed for 2 hours tomorrow for maintenance.","The road will be closed for 3 hours tomorrow for maintenance.","entailment","opposite_directional"),
    ]
    for claim,body,relation,key in examples:
        case=make_case(c,h["owner"],body=body,claim=claim)
        t=assign(c,h["owner"],case)
        for who in ("alice","bob"):
            assert submit(c,h[who],t,judgment(relation)).status_code==200
        m=c.get(ROOT+"/metrics/"+case["id"],headers=h["owner"]).json()["rule_comparison"]
        assert m[key]==1
