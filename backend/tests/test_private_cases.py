import hashlib
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.middleware import rate_limit
from app.routes import cases as routes
from app.services import case_store as store
from app.utils.rate_limiter import InMemoryRateLimiter

PASSWORD = "test-only-long-password"
OTHER = "different-test-password"


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "CASE_DB_PATH", str(tmp_path / "cases.sqlite3"))
    monkeypatch.setattr(settings, "SHARED_DEMO_HISTORY", False)
    monkeypatch.setattr(rate_limit, "rate_limiter", InMemoryRateLimiter())
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    store.initialize()
    store.provision_user("alice", PASSWORD)
    store.provision_user("bob", OTHER)
    client = TestClient(app)
    return client


def sign_in(client, user="alice", password=PASSWORD):
    r = client.post("/cases/session/login", json={"username":user,"password":password})
    assert r.status_code == 200, r.text
    return r.json()


def header(client, username="alice", password=PASSWORD):
    return {"Authorization":"Bearer "+sign_in(client,username,password)["access_token"]}


def create(client, headers, **override):
    data = {"title":"Fictional investigation","claim":"The road closes for 2 hours.","retention_days":7,"authorized":True,**override}
    r = client.post("/cases",headers=headers,json=data)
    assert r.status_code == 201, r.text
    return r.json()


def add(client, headers, case, body="The road closes for 24 hours.", **fields):
    r = client.post(f'/cases/{case["id"]}/documents', headers=headers, json={"version":case["version"],"authorized":True,"document":{"body":body,**fields}})
    assert r.status_code == 201, r.text
    return r.json()


def analyze(client, headers, case):
    r=client.post(f'/cases/{case["id"]}/analyze', headers=headers, json={"version":case["version"]})
    assert r.status_code == 200, r.text
    return r.json()


def test_disabled_default_and_public_demo(workspace, monkeypatch):
    monkeypatch.setattr(settings,"CASE_DB_PATH","")
    c=workspace
    assert c.get("/cases/capabilities").json()["status"]=="disabled"
    assert c.get("/cases").status_code==503
    assert c.post("/cases/session/login",json={"username":"alice","password":PASSWORD}).status_code==503
    assert c.get("/health/capabilities").json()["private_cases"]=="not_configured"
    assert c.post("/analysis/demo-case",json={"mode":"synthetic"}).status_code==200


def test_missing_or_foreign_database_fails_closed(workspace, tmp_path, monkeypatch):
    c=workspace
    p=tmp_path/"missing.sqlite3"
    monkeypatch.setattr(settings,"CASE_DB_PATH",str(p))
    assert c.get("/cases").status_code==503 and not p.exists()
    with sqlite3.connect(p) as db: db.execute("CREATE TABLE unrelated(x)")
    assert c.get("/cases").status_code==503
    with pytest.raises(store.CaseError): store.initialize()
    assert sqlite3.connect(p).execute("SELECT name FROM sqlite_master WHERE name='unrelated'").fetchone()


def test_account_password_and_session_hashes(workspace):
    c=workspace
    session=sign_in(c," ALICE ",PASSWORD)
    token=session["access_token"]
    assert len(token)==43 and session["username"]=="alice"
    assert session["expires_at"]-store.now()<=store.SESSION_SECONDS
    with store.database() as db:
        user=db.execute("SELECT * FROM users WHERE username='alice'").fetchone()
        other=db.execute("SELECT * FROM users WHERE username='bob'").fetchone()
        assert len(user["salt"])==16 and len(user["password_hash"])==32
        assert user["salt"] != other["salt"]
        assert db.execute("SELECT token_hash FROM sessions").fetchone()[0]==hashlib.sha256(token.encode()).hexdigest()
        assert token not in str([tuple(r) for r in db.execute("SELECT * FROM sessions")])
    h={"Authorization":"Bearer "+token}
    assert c.get("/cases/session",headers=h).json()["username"]=="alice"
    assert c.post("/cases/session/logout",headers=h).status_code==200
    assert c.get("/cases",headers=h).status_code==401


def test_invalid_credentials_and_non_reflection(workspace):
    c=workspace
    a=c.post("/cases/session/login",json={"username":"alice","password":"wrong-long-password"})
    b=c.post("/cases/session/login",json={"username":"unknown","password":"wrong-long-password"})
    assert a.status_code==b.status_code==401 and a.json()==b.json()
    assert "wrong-long-password" not in a.text
    assert c.get("/cases",headers={"Authorization":"Bearer bogus"}).status_code==401
    assert c.get("/cases").status_code==401
    assert a.headers["Cache-Control"]=="no-store"


def test_session_expiry_reset_and_account_deletion(workspace, monkeypatch):
    c=workspace; stamp=store.now()
    h=header(c); c1=create(c,h)
    store.reset_password("alice","new-test-password-long")
    assert c.get("/cases",headers=h).status_code==401
    h=header(c,"alice","new-test-password-long")
    assert c.get(f'/cases/{c1["id"]}',headers=h).status_code==200
    monkeypatch.setattr(store,"now",lambda: stamp+store.SESSION_SECONDS+10)
    assert c.get("/cases",headers=h).status_code==401
    h=header(c,"alice","new-test-password-long")
    store.delete_user("alice")
    assert c.get("/cases",headers=h).status_code==401
    with store.database() as db:
        assert db.execute("SELECT count(*) FROM cases").fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM sessions").fetchone()[0]==0


def test_owner_isolation_all_read_write_routes(workspace):
    c=workspace; alice=header(c); bob=header(c,"bob",OTHER)
    a=add(c,alice,create(c,alice)); a=analyze(c,alice,a)
    b=create(c,bob,title="Bob private")
    path=f'/cases/{a["id"]}'; doc=a["documents"][0]["id"]
    assert [r["id"] for r in c.get("/cases",headers=bob).json()["cases"]]==[b["id"]]
    assert c.get(path,headers=bob).status_code==404
    assert c.patch(path,headers=bob,json={"title":"stolen","notes":"","state":"closed","version":a["version"]}).status_code==404
    assert c.post(path+"/documents",headers=bob,json={"version":a["version"],"authorized":True,"document":{"body":"injected"}}).status_code==404
    assert c.request("DELETE",path+"/documents/"+doc,headers=bob,json={"version":a["version"]}).status_code==404
    assert c.post(path+"/analyze",headers=bob,json={"version":a["version"]}).status_code==404
    assert c.request("DELETE",path,headers=bob,json={"version":a["version"]}).status_code==404
    assert c.request("DELETE",f'/cases/{b["id"]}/documents/{doc}',headers=bob,json={"version":b["version"]}).status_code==404
    assert c.get(path,headers=alice).json()==a
    assert "owner_id" not in a
    assert b["audit"][0]["seq"]==1 # no cross-account audit sequence disclosure


def test_persistence_exact_hash_report_and_local_only(workspace, monkeypatch):
    c=workspace; h=header(c)
    monkeypatch.setattr("socket.getaddrinfo", lambda *a,**k: pytest.fail("Case analysis must not retrieve URLs"))
    a=create(c,h)
    body="  The road closes for 24 hours.\nसूचना। "
    a=add(c,h,a,body,title="Fictional report",url="https://example.com/notice",published_at="2026-06-12")
    assert a["documents"][0]["body_sha256"]==hashlib.sha256(body.encode()).hexdigest()
    assert a["documents"][0]["document"]["body"]==body
    a=analyze(c,h,a)
    assert a["report"]["coverage"]["contradiction_candidates"]==1
    assert a["report_sha256"]==store.text_hash(store.dump(a["report"]))
    for span in a["report"]["documents"][0]["passages"]:
        assert body[span["start"]:span["end"]]==span["excerpt"]
    # New client/connection, not a process-only dictionary.
    c2=TestClient(app)
    h2=header(c2)
    assert c2.get(f'/cases/{a["id"]}',headers=h2).json()==a
    assert "documents" not in c2.get("/cases",headers=h2).json()["cases"][0]


def test_report_invalidated_when_document_changes(workspace):
    c=workspace; h=header(c)
    a=analyze(c,h,add(c,h,create(c,h)))
    a=add(c,h,a,"The road closes for 2 hours.",title="Primary notice")
    assert a["report"] is None and a["report_sha256"] is None and a["report_at"] is None
    a=analyze(c,h,a)
    assert a["report"]["coverage"]["documents"]==2
    r=c.request("DELETE",f'/cases/{a["id"]}/documents/{a["documents"][0]["id"]}',headers=h,json={"version":a["version"]})
    assert r.status_code==200
    out=r.json()
    assert out["document_count"]==1 and out["report"] is None and out["audit"][0]["event"]=="document_deleted"


def test_state_close_reopen_and_stale_version(workspace):
    c=workspace; h=header(c); a=add(c,h,create(c,h)); path=f'/cases/{a["id"]}'
    req={"title":"Renamed","notes":"Reviewed","state":"closed","version":a["version"]}
    closed=c.patch(path,headers=h,json=req).json()
    assert closed["state"]=="closed" and closed["notes"]=="Reviewed"
    assert c.patch(path,headers=h,json=req).status_code==409
    assert c.post(path+"/analyze",headers=h,json={"version":closed["version"]}).status_code==409
    assert c.post(path+"/documents",headers=h,json={"version":closed["version"],"authorized":True,"document":{"body":"New."}}).status_code==409
    reopened=c.patch(path,headers=h,json={**req,"state":"in_review","version":closed["version"]}).json()
    assert reopened["state"]=="in_review" and reopened["audit"][0]["event"]=="state_in_review"
    assert analyze(c,h,reopened)["report"]


def test_atomic_conflict_during_report_generation(workspace, monkeypatch):
    c=workspace; h=header(c); a=add(c,h,create(c,h)); original=routes.build_provenance
    def concurrent_change(*args,**kwargs):
        add(c,h,a,"Newly saved text.")
        return original(*args,**kwargs)
    monkeypatch.setattr(routes,"build_provenance",concurrent_change)
    r=c.post(f'/cases/{a["id"]}/analyze',headers=h,json={"version":a["version"]})
    assert r.status_code==409
    latest=c.get(f'/cases/{a["id"]}',headers=h).json()
    assert latest["document_count"]==2 and latest["report"] is None


def test_retention_expiry_cascade_and_purge(workspace, monkeypatch):
    c=workspace; h=header(c); a=analyze(c,h,add(c,h,create(c,h)))
    stamp=store.now(); assert a["expires_at"]-a["created_at"]==7*86400
    b=create(c,h,retention_days=90)
    monkeypatch.setattr(store,"now",lambda:stamp+8*86400)
    h=header(c)
    ids=[x["id"] for x in c.get("/cases",headers=h).json()["cases"]]
    assert ids==[b["id"]]
    assert c.get(f'/cases/{a["id"]}',headers=h).status_code==404
    with store.database() as db:
        for table in ("cases","documents","audit"):
            field="id" if table=="cases" else "case_id"
            assert db.execute(f"SELECT count(*) FROM {table} WHERE {field}=?",(a["id"],)).fetchone()[0]==0
    monkeypatch.setattr(store,"now",lambda:stamp+91*86400)
    assert store.purge_expired()["expired_cases"]==1


def test_case_permanent_deletion_cascades(workspace):
    c=workspace; h=header(c); a=analyze(c,h,add(c,h,create(c,h)))
    path=f'/cases/{a["id"]}'
    assert c.request("DELETE",path,headers=h,json={"version":1}).status_code==409
    assert c.request("DELETE",path,headers=h,json={"version":a["version"]}).json()=={"status":"deleted"}
    assert c.get(path,headers=h).status_code==404
    with store.database() as db:
        for table in ("cases","audit","documents"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]==0


def test_limits_authorization_and_reject_client_generated_reports(workspace, monkeypatch):
    c=workspace; h=header(c)
    monkeypatch.setattr(store,"MAX_CASES",2); monkeypatch.setattr(store,"MAX_DOCUMENTS",2)
    for invalid in ({"title":" ","claim":"a","authorized":True},{"title":"a","claim":"b","authorized":False},{"title":"a","claim":"b","authorized":True,"owner_id":"bob"},{"title":"a","claim":"b","authorized":True,"retention_days":999}):
        assert c.post("/cases",headers=h,json=invalid).status_code==422
    a=create(c,h); create(c,h)
    assert c.post("/cases",headers=h,json={"title":"Limit","claim":"claim","authorized":True}).status_code==409
    path=f'/cases/{a["id"]}'
    assert c.post(path+"/analyze",headers=h,json={"version":1}).status_code==422
    for d in ({"body":" "},{"body":"x","url":"file:///etc/passwd"},{"body":"x","links":["javascript:alert(1)"]},{"body":"x","raw_sha256":"forged"}):
        assert c.post(path+"/documents",headers=h,json={"version":1,"authorized":True,"document":d}).status_code==422
    assert c.post(path+"/documents",headers=h,json={"version":1,"authorized":False,"document":{"body":"no"}}).status_code==422
    a=add(c,h,a)
    assert c.post(path+"/documents",headers=h,json={"version":a["version"],"authorized":True,"document":{"body":"The road closes for 24 hours."}}).status_code==409
    a=add(c,h,a,"Different body.")
    assert c.post(path+"/documents",headers=h,json={"version":a["version"],"authorized":True,"document":{"body":"Over limit"}}).status_code==409
    assert c.post(path+"/analyze",headers=h,json={"version":a["version"],"report":{"trusted":True}}).status_code==422


def test_report_and_document_hash_corruption(workspace):
    c=workspace; h=header(c); a=add(c,h,create(c,h))
    path=f'/cases/{a["id"]}'
    with store.database() as db, store.transaction(db):
        db.execute("UPDATE documents SET body_sha256='broken' WHERE case_id=?",(a["id"],))
    assert c.post(path+"/analyze",headers=h,json={"version":a["version"]}).status_code==409
    with store.database() as db, store.transaction(db):
        db.execute("UPDATE documents SET body_sha256=? WHERE case_id=?",(a["documents"][0]["body_sha256"],a["id"]))
    a=analyze(c,h,a)
    with store.database() as db, store.transaction(db):
        db.execute("UPDATE cases SET report_sha256='broken' WHERE id=?",(a["id"],))
    assert c.get(path,headers=h).status_code==409


def test_rate_limits_login_and_dynamic_ids(workspace, monkeypatch):
    c=workspace
    for _ in range(8):
        assert c.post("/cases/session/login",json={"username":"alice","password":"wrong-long-password"}).status_code==401
    assert c.post("/cases/session/login",json={"username":"alice","password":PASSWORD}).status_code==429
    monkeypatch.setattr(rate_limit,"rate_limiter",InMemoryRateLimiter())
    for i in range(90):
        assert c.get(f"/cases/{i}").status_code==401
    assert c.get("/cases/another-id").status_code==429


def test_cors_bearer_patch_delete_and_body_limit(workspace):
    c=workspace
    origin=settings.BACKEND_CORS_ORIGINS[0]
    for method in ("PATCH","DELETE"):
        r=c.options("/cases/example",headers={"Origin":origin,"Access-Control-Request-Method":method,"Access-Control-Request-Headers":"authorization,content-type"})
        assert r.status_code==200 and "Authorization" in r.headers["Access-Control-Allow-Headers"]
    assert c.post("/cases",content=b"x"*(1024*1024+1)).status_code==413


def test_bounded_audit_and_session_count(workspace, monkeypatch):
    c=workspace; monkeypatch.setattr(store,"MAX_SESSIONS",2); monkeypatch.setattr(store,"MAX_AUDIT",3)
    first=header(c); second=header(c); third=header(c)
    assert c.get("/cases",headers=first).status_code==401
    assert c.get("/cases",headers=second).status_code==200
    a=create(c,third)
    for i in range(5):
        r=c.patch(f'/cases/{a["id"]}',headers=third,json={"title":f"Change {i}","notes":"","state":"open","version":a["version"]})
        assert r.status_code==200
        a=r.json()
    assert len(a["audit"])==3 and a["audit"][0]["seq"]==6


@pytest.mark.parametrize("corruption", ["body", "json", "metadata", "wrong_shape"])
def test_corrupt_saved_document_refused_on_read_and_analyze(workspace, corruption):
    c = workspace
    h = header(c)
    case = analyze(c, h, add(c, h, create(c, h)))
    path = f'/cases/{case["id"]}'
    document_id = case["documents"][0]["id"]
    with store.database() as db, store.transaction(db):
        raw = db.execute("SELECT data FROM documents WHERE id=?", (document_id,)).fetchone()["data"]
        data = json.loads(raw)
        if corruption == "body":
            data["body"] = "Changed fixture"
        elif corruption == "metadata":
            data["links"] = False
        elif corruption == "wrong_shape":
            data = {"body": data["body"]}
        raw = "not-json" if corruption == "json" else store.dump(data)
        db.execute("UPDATE documents SET data=? WHERE id=?", (raw, document_id))
    for r in (c.get(path, headers=h), c.post(path+"/analyze", headers=h, json={"version": case["version"]})):
        assert r.status_code == 409 and "snapshot or fingerprint mismatch" in r.json()["detail"]
        assert "Changed fixture" not in r.text
    # No write/report mutation from rejected reads or analyses.
    with store.database() as db:
        stored = db.execute("SELECT version,report_sha256 FROM cases WHERE id=?", (case["id"],)).fetchone()
        assert stored["version"] == case["version"] and stored["report_sha256"] == case["report_sha256"]


def test_corrupt_report_matching_digest_still_not_exported(workspace):
    c = workspace; h = header(c); case = analyze(c, h, add(c, h, create(c, h)))
    with store.database() as db, store.transaction(db):
        raw = "not-json"
        db.execute("UPDATE cases SET report=?,report_sha256=? WHERE id=?", (raw, store.text_hash(raw), case["id"]))
    r = c.get(f'/cases/{case["id"]}', headers=h)
    assert r.status_code == 409 and "snapshot or fingerprint mismatch" in r.json()["detail"]
