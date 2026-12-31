from email.message import Message
import hashlib
import io
import json
import socket
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.middleware import rate_limit
from app.routes import analysis
from app.services import approved_evidence as ae
from app.services.evidence_graph import synthetic_evidence_graph
from app.services.source_provenance import build_provenance, synthetic_provenance, publication
from app.utils.rate_limiter import InMemoryRateLimiter


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(rate_limit, "rate_limiter", InMemoryRateLimiter())
    monkeypatch.delenv("EVIDENCE_APPROVED_URLS", raising=False)
    return TestClient(app)


def test_synthetic_and_demo_are_offline(client, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected network access")
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(analysis, "retrieve_document", forbidden)
    r = client.post("/analysis/source-provenance", json={"mode": "synthetic"})
    assert r.status_code == 200
    result = r.json()
    assert result == synthetic_provenance()
    assert result["coverage"]["documents"] == 4
    assert result["coverage"]["possible_groups"] == 1
    assert result["coverage"]["unknown_dates"] == 1
    assert len(result["earliest_candidates"]) == 2
    assert len(result["reference_edges"]) == 2
    assert len(result["unresolved_references"]) == 1
    assert all(d["url"] is None for d in result["documents"])
    assert all(r["basis"] == "declared_reference" for r in result["reference_edges"])
    assert client.post("/analysis/demo-case", json={"mode": "synthetic"}).json()["source_trail"] == result


def test_submitted_snapshot_and_unicode_offsets(client, monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: pytest.fail("No submitted URLs may be fetched"))
    body = "  सूचना। 🚉 Metro service closes for 2 hours.\nAnother sentence."
    doc = {"title": "Notice", "url": "https://notice.example.org/report", "body": body, "role": "primary"}
    r = client.post("/analysis/source-provenance", json={"claim": "Metro service closes for 24 hours.", "documents": [doc, doc], "authorized": True})
    assert r.status_code == 200
    result = r.json()
    assert result["coverage"]["duplicate_observations"] == 1
    snapshot = result["documents"][0]
    assert snapshot["body_sha256"] == hashlib.sha256(body.encode()).hexdigest()
    assert snapshot["raw_sha256"] is None
    assert "body" not in snapshot
    assert result["primary_review_leads"] == [snapshot["id"]]
    for span in snapshot["passages"]:
        assert span["excerpt"] == body[span["start"]:span["end"]]
        assert span["excerpt_sha256"] == hashlib.sha256(span["excerpt"].encode()).hexdigest()


def test_revisions_and_unresolved_references():
    a = {"url": "https://notice.example.org/report", "body": "Metro service closes for 2 hours.", "published_at": "2026-06-12T02:00:00Z"}
    b = {**a, "body": "Metro service closes for 24 hours."}
    c = {"body": "A notice was shared.", "links": [a["url"]+"?utm_source=demo", "https://example.com/not-collected", "javascript:alert(1)"]}
    r = build_provenance("Metro service closes for 2 hours.", [a,b,c], mode="submitted")
    assert len(r["documents"]) == 3
    assert not r["reference_edges"]
    assert {x["reason"] for x in r["unresolved_references"]} == {"ambiguous_revision", "document_not_in_collection"}
    assert "same_normalized_url" in r["dependency_edges"][0]["reasons"]
    assert r["coverage"]["possible_groups"] == 1


def test_date_only_is_interval_and_unknown_date_is_not_ordered():
    p = publication("2026-06-12")
    assert p["start"] == "2026-06-11T10:00:00+00:00"
    assert p["end"] == "2026-06-13T12:00:00+00:00"
    assert publication("2026-06-12T02:00:00")["precision"] == "unknown"
    assert publication("2026-02-30")["precision"] == "unknown"
    r = build_provenance("A notice exists.", [{"body": "A notice exists.", "published_at": v} for v in ("2026-06-12", "2026-06-12T02:00:00Z", "2026-06-15T02:00:00Z", None)], mode="submitted")
    assert r["earliest_candidates"] == [r["documents"][0]["id"],r["documents"][1]["id"]]
    assert r["coverage"]["unknown_dates"] == 1


def test_dependency_signals_do_not_claim_independence():
    body = " ".join("word"+str(i) for i in range(60)) + "."
    result = build_provenance("Notice exists.", [
        {"body": body, "publisher": "Publisher A"},
        {"body": body.replace("word26", "changed"), "publisher": "Publisher B"},
        {"body": "An unrelated notice.", "publisher": "publisher a"},
        {"body": "Different facts.", "publisher": "Unknown"},
    ], mode="submitted")
    assert any("strong_shingle_overlap" in x["reasons"] for x in result["dependency_edges"])
    assert any("same_reported_publisher" in x["reasons"] for x in result["dependency_edges"])
    assert sorted(len(x["members"]) for x in result["groups"]) == [1,3]
    assert any(x["status"] == "independence_not_verified" for x in result["groups"])


def test_bounded_passages_abstain_and_report_selection():
    text = "Metro service closes for 2 hours " + "x"*300 + ".\n" + "\n".join("Other fragment "+str(i) for i in range(8))
    r = build_provenance("Metro service closes for 2 hours.", [{"body": text}], mode="submitted")
    d = r["documents"][0]
    assert d["passages_total"] == 9 and len(d["passages"]) == 5
    assert all(len(p["excerpt"]) <= 280 and p["reasoning"]["label"] == "insufficient" for p in d["passages"])
    assert not d["passages"][0]["complete_passage"]


@pytest.mark.parametrize("url", [
    "http://example.com/a", "https://user@example.com/a", "https://example.com:443/a",
    "https://127.0.0.1/a", "https://[::1]/a", "https://localhost/a", "https://x.internal/a",
    "https://example.com/a?key=value", "https://example.com/a#fragment", "https://example.com/../a",
    "https://example.com/%2e%2e/a", "https://example.com/%5cfoo", "https://example.com//foo",
    "https://example.com/a\r\n", "https://example.com/%0d", "https://[invalid/a",
])
def test_reject_unsafe_approved_urls(url):
    assert not ae.approved_url(url)


def test_config_fail_closed(client, monkeypatch):
    assert client.get("/analysis/provenance-sources").json() == {"status":"not_configured","sources":[]}
    monkeypatch.setenv("EVIDENCE_APPROVED_URLS", '{"x":"https://localhost/a"}')
    assert client.get("/analysis/provenance-sources").json() == {"status":"configuration_invalid","sources":[]}
    assert client.get("/health/capabilities").json()["approved_evidence"] == "configuration_invalid"
    monkeypatch.setenv("EVIDENCE_APPROVED_URLS", '{"x":"https://example.com/a"}')
    assert client.get("/analysis/provenance-sources").json()["status"] == "configured_not_verified"
    assert client.get("/health/capabilities").json()["approved_evidence"] == "configured_not_verified"


def test_dns_mixed_addresses_fails_closed(monkeypatch):
    def resolve(values):
        monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2,1,6,"",(v,443)) for v in values])
    resolve(["93.184.216.34", "127.0.0.1"])
    with pytest.raises(ae.AcquisitionError):
        ae._resolve_public("example.com")
    resolve(["93.184.216.34"])
    assert ae._resolve_public("example.com") == "93.184.216.34"
    for v in ["169.254.169.254","100.64.0.1","224.0.0.1","::ffff:127.0.0.1","2002:7f00:1::","64:ff9b::7f00:1","fc00::1"]:
        assert not ae._public_ip(v)


def test_connection_pins_ip_and_preserves_tls_hostname(monkeypatch):
    calls = []
    conn = ae._PinnedHTTPS("example.com", "93.184.216.34")
    class Sock:
        def settimeout(self,t): calls.append(("timeout",t))
        def connect(self,addr): calls.append(("connect",addr))
        def close(self): pass
    sock = Sock()
    monkeypatch.setattr(socket, "socket", lambda *a: sock)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: pytest.fail("Second DNS lookup"))
    conn._context = SimpleNamespace(wrap_socket=lambda s,server_hostname: calls.append(("tls",server_hostname)) or s)
    conn.connect()
    assert calls == [("timeout",5.0),("connect",("93.184.216.34",443)),("tls","example.com")]


def fake_transport(monkeypatch, *, data=b"Notice.", status=200, headers=None):
    h = Message()
    for key, value in headers if headers is not None else [("Content-Type","text/plain"),("Content-Length",str(len(data)))]:
        h[key] = value
    response = SimpleNamespace(status=status, headers=h, getheader=h.get, read1=io.BytesIO(data).read1)
    calls = []
    class Connection:
        def __init__(self, host, ip): calls.append((host,ip))
        def request(self, method, path, headers): calls.append((method,path,headers))
        def getresponse(self): return response
        def close(self): calls.append("closed")
    monkeypatch.setattr(ae, "_PinnedHTTPS", Connection)
    monkeypatch.setattr(ae, "_resolve_public", lambda host: "93.184.216.34")
    return calls


def test_plain_retrieval_and_raw_hash(monkeypatch):
    calls = fake_transport(monkeypatch)
    r = ae.retrieve_document("https://example.com/report")
    assert r["body"] == "Notice."
    assert r["raw_sha256"] == hashlib.sha256(b"Notice.").hexdigest()
    assert calls[0] == ("example.com","93.184.216.34")
    assert calls[1][:2] == ("GET","/report")
    assert calls[1][2]["Accept-Encoding"] == "identity"
    assert calls[-1] == "closed"


@pytest.mark.parametrize("kwargs", [
    {"status":302}, {"status":404},
    {"headers":[("Content-Type","text/html"),("Content-Encoding","gzip")]},
    {"headers":[("Content-Type","application/pdf")]},
    {"headers":[("Content-Type","text/plain; charset=latin1")]},
    {"headers":[("Content-Type","text/plain"),("Content-Length","9999999")]},
    {"headers":[("Content-Type","text/plain"),("Content-Length","100")]},
    {"headers":[("Content-Type","text/plain"),("Content-Length","7"),("Content-Length","7")]},
    {"headers":[("Content-Type","text/plain"),("Content-Length","7"),("Transfer-Encoding","chunked")]},
    {"headers":[("Content-Type","text/plain")],"data":b"x"*(ae.MAX_BYTES+1)},
])
def test_reject_response_failures(monkeypatch, kwargs):
    calls = fake_transport(monkeypatch, **kwargs)
    with pytest.raises(ae.AcquisitionError):
        ae.retrieve_document("https://example.com/report")
    assert calls[-1] == "closed"


def test_html_extraction_links_metadata_and_safety():
    raw = b'<html><head><title>Notice</title><meta property="og:site_name" content="Reported Publisher"><meta property="article:published_time" content="2026-06-12"><link rel="canonical" href="/original"></head><body><main><p>Outer paragraph.</p><article><h1>Notice</h1><p>Metro service closes for 2 hours. <a href="/source">Reference</a></p><nav><p>Skip nav.</p></nav><script>secret()</script><p><a href="javascript:alert(1)">Unsafe</a></p></article></main></body></html>'
    r = ae.extract_document(raw,"text/html","https://example.com/report")
    assert r["extraction"] == "html_article_blocks"
    assert r["publisher"] == "Reported Publisher" and r["published_at"] == "2026-06-12"
    assert r["declared_canonical"] == "https://example.com/original"
    assert r["links"] == ["https://example.com/source"]
    assert "Metro service closes for 2 hours." in r["body"]
    assert not any(x in r["body"] for x in ("Outer paragraph", "Skip nav", "secret()"))
    assert ae.extract_document(b"<main><p>Notice.</p></main>","text/html","https://example.com/report")["extraction"] == "html_main_blocks"
    for bad, mime in [(b"<body><p>Not article or main</p></body>","text/html"), (b"\xff","text/plain"), (b"x"*25001,"text/plain"), (b"<div>"*129,"text/html")]:
        with pytest.raises(ae.AcquisitionError):
            ae.extract_document(bad,mime,"https://example.com/report")


def test_route_requires_acknowledgement_and_exact_ids(client, monkeypatch):
    monkeypatch.setattr(analysis, "retrieve_document", lambda *a: pytest.fail("Unauthorized acquisition"))
    monkeypatch.setenv("EVIDENCE_APPROVED_URLS", '{"one":"https://example.com/a"}')
    base = {"mode":"approved_fetch", "claim":"A notice exists.","source_ids":["one"]}
    assert client.post("/analysis/source-provenance", json=base).status_code == 422
    assert client.post("/analysis/source-provenance",json={**base,"authorized":True,"source_ids":["https://example.com/a"]}).status_code == 422
    assert client.post("/analysis/source-provenance",json={**base,"authorized":True,"source_ids":["one","one"]}).status_code == 422
    assert client.post("/analysis/source-provenance",json={"mode":"synthetic","authorized":True}).status_code == 422
    assert client.post("/analysis/source-provenance",json={"claim":"Notice","authorized":True,"documents":[{"body":" "}]}).status_code == 422


def test_partial_acquisition_never_substitutes_fiction(client, monkeypatch):
    monkeypatch.setenv("EVIDENCE_APPROVED_URLS", '{"one":"https://example.com/a","two":"https://example.com/b"}')
    def retrieve(url):
        if url.endswith("/b"):
            raise ae.AcquisitionError("Approved source timed out.")
        return ae.extract_document(b"A notice exists.","text/plain",url)
    monkeypatch.setattr(analysis,"retrieve_document",retrieve)
    base = {"mode":"approved_fetch","claim":"A notice exists.","authorized":True}
    r = client.post("/analysis/source-provenance",json={**base,"source_ids":["one","two"]}).json()
    assert r["acquisition_status"] == "partial"
    assert r["documents"][0]["acquisition"] == "approved_fetch"
    assert r["failures"] == [{"source_id":"two","reason":"Approved source timed out."}]
    r = client.post("/analysis/source-provenance",json={**base,"source_ids":["two"]}).json()
    assert r["acquisition_status"] == "unavailable" and not r["documents"]


def test_new_endpoint_rate_limit(client, monkeypatch):
    monkeypatch.setattr(settings,"RATE_LIMIT_ENABLED",True)
    monkeypatch.setattr(settings,"RATE_LIMIT_ANALYSIS_PER_WINDOW",1)
    assert client.post("/analysis/source-provenance",json={"mode":"synthetic"}).status_code == 200
    assert client.post("/analysis/source-provenance",json={"mode":"synthetic"}).status_code == 429


def test_graph_displayed_snippet_hash():
    for node in synthetic_evidence_graph()["nodes"]:
        if node["kind"] != "article":
            continue
        snapshot = node["source_snapshot"]
        assert snapshot["kind"] == "displayed_snippet"
        assert snapshot["sha256"] == hashlib.sha256(json.dumps([node["title"],node["description"]],ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
