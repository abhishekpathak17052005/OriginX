"""Isolated real loopback HTTP QA; no live provider, production DB or gold verdict claims."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
from statistics import median
import socket
import sys
import tempfile
from threading import Thread
from time import perf_counter, sleep

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
PROTOCOL = "originx-investigation-http-qa-v1"
ORIGIN = "http://127.0.0.1:5173"
# Set explicitly even when a developer's .env contains credentials.
DISABLED = ("SUPABASE_URL", "SUPABASE_KEY", "SUPABASE_DIRECT_DB_URL", "NEWSAPI_KEY",
            "GOOGLE_AI_STUDIO_API_KEY", "VIRUSTOTAL_API_KEY", "OPENPHISH_FEED_URL",
            "REDDIT_USER_AGENT", "TEST_DB_API_TOKEN", "EVIDENCE_APPROVED_URLS",
            "EVIDENCE_NLI_MODEL_DIR", "CLAIM_DNA_MODEL_DIR")


@contextmanager
def local_server(db_path):
    for key in DISABLED:
        os.environ[key] = ""
    os.environ.update(ORIGINX_SHARED_DEMO_HISTORY="false", ORIGINX_CASE_DB_PATH=str(db_path),
                      BACKEND_CORS_ORIGINS=ORIGIN, SUPABASE_USE_DIRECT_DB="false", RATE_LIMIT_ENABLED="true",
                      RATE_LIMIT_WINDOW_SECONDS="60", RATE_LIMIT_ANALYSIS_PER_WINDOW="45", RATE_LIMIT_VERIFY_PER_WINDOW="30")
    from app.config import settings
    from app.main import app
    from app.services import case_store as store
    assert settings.CASE_DB_PATH == str(db_path) and not settings.SHARED_DEMO_HISTORY
    assert not any(getattr(settings, key, "") for key in DISABLED)
    store.initialize()
    import secrets
    users = {name: secrets.token_urlsafe(24) for name in ("qa-first", "qa-second")}
    for name, password in users.items():
        store.provision_user(name, password)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="critical", access_log=False))
    thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    try:
        thread.start()
        deadline = perf_counter() + 10
        while not server.started:
            if not thread.is_alive() or perf_counter() > deadline:
                raise RuntimeError("Isolated HTTP server did not start.")
            sleep(.025)
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=15, trust_env=False,
                          follow_redirects=False, headers={"Origin": ORIGIN}) as client:
            yield client, store, users
    finally:
        server.should_exit = True
        thread.join(timeout=15)
        sock.close()
        if thread.is_alive():
            raise RuntimeError("Isolated HTTP server did not stop.")


class QA:
    def __init__(self, client):
        self.client = client
        self.results = defaultdict(list)
        self.status = Counter()
        self.ids = set()

    def call(self, group, method, path, expected=200, **kwargs):
        start = perf_counter()
        response = self.client.request(method, path, **kwargs)
        elapsed = (perf_counter() - start) * 1000
        # Do not print claim/evidence text or credentials when a check fails.
        assert response.status_code == expected, f"{group}: expected HTTP {expected}, got {response.status_code}"
        request_id = response.headers.get("x-request-id")
        assert request_id and request_id not in self.ids, f"{group}: missing or duplicate request identifier"
        self.ids.add(request_id)
        assert response.headers.get("cache-control") == "no-store", f"{group}: cache policy"
        assert response.headers.get("x-content-type-options") == "nosniff"
        assert response.headers.get("access-control-allow-origin") == ORIGIN, f"{group}: CORS"
        assert response.headers.get("referrer-policy") == "no-referrer"
        assert response.headers.get("content-type", "").startswith("application/json")
        self.results[group].append((elapsed, len(response.content)))
        self.status[str(expected)] += 1
        return response.json()

    def metrics(self):
        out = {}
        for group, observations in self.results.items():
            times = sorted(t for t, _ in observations)
            out[group] = {"requests": len(times), "median_ms": round(median(times), 2),
                          "p95_ms_nearest_rank": round(times[math.ceil(.95 * len(times)) - 1], 2),
                          "largest_response_bytes": max(size for _, size in observations)}
        return out


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_provenance(report, body):
    assert report["mode"] == "submitted" and report["coverage"]["documents"] == 1
    d = report["documents"][0]
    assert d["body_sha256"] == digest(body) and d["body_characters"] == len(body)
    assert d["acquisition"] == "submitted" and d["retrieved_at"] is None
    for p in d["passages"]:
        assert p["excerpt"] == body[p["start"]:p["end"]] and p["excerpt_sha256"] == digest(p["excerpt"])


def check_agent(report, *, mode):
    assert report["mode"] == mode
    ids = {e["id"] for e in report["evidence"]}
    assert len(ids) == report["coverage"]["unique_passages"]
    assert len(report["trace"]) == 2 * report["coverage"]["parts"]
    assert len(report["trace"]) <= report["budget"]["max_queries"]
    assert len(ids) <= report["budget"]["max_unique_passages"]
    for part in report["parts"]:
        assert set(part["support_ids"] + part["contradiction_ids"]) <= ids
        assert {row["evidence_id"] for row in part["relations"]} == ids
    for trace in report["trace"]:
        assert set(trace["evidence_ids"]) <= ids
    if mode == "submitted":
        assert report["coverage"]["queries_attempted"] == 0
        assert all(t["status"] == "planned_only" for t in report["trace"])
        assert all(o["origin"] == "submitted" for e in report["evidence"] for o in e["observations"])


def key_free_workflows(qa):
    capability = qa.call("health", "GET", "/health/capabilities")
    assert capability["history_mode"] == "private"
    assert capability["private_cases"] == "configured_not_verified"
    assert all(v == "not_configured" for v in capability["providers"].values())
    assert capability["local_nli"] == capability["approved_evidence"] == "not_configured"
    qa.call("health", "GET", "/health")
    # Browser preflight contract over TCP, not a browser interaction test.
    pre = qa.client.options("/cases", headers={"Access-Control-Request-Method": "POST",
                                              "Access-Control-Request-Headers": "authorization,content-type"})
    assert pre.status_code == 200 and pre.headers["access-control-allow-origin"] == ORIGIN
    assert "authorization" in pre.headers["access-control-allow-headers"].lower()
    assert "post" in pre.headers["access-control-allow-methods"].lower()
    demo = qa.call("offline_demo", "POST", "/analysis/demo-case", json={"mode": "synthetic"})
    assert demo["provenance"] == "synthetic" and all(demo[k]["provenance"] == "synthetic" for k in ("evidence", "narrative", "risk", "media"))
    assert demo["source_trail"]["coverage"]["documents"] == 4
    assert demo["evidence"]["review"]["state"] == "conflicting_cues"
    agent = qa.call("offline_demo", "POST", "/analysis/investigation-agent", json={"mode": "demo"})
    check_agent(agent, mode="demo")
    assert [p["state"] for p in agent["parts"]] == ["conflicting_candidates", "support_candidates_only", "insufficient"]
    for lang in ("en", "hi", "mr"):
        r = qa.call("offline_demo", "POST", "/analysis/evidence-reasoning", json={"mode": "synthetic", "language": lang})
        assert r["provenance"] == "synthetic" and r["language"] == lang and r["rows"]
    claim = "The fictional training lasts 150 minutes."
    passage = "The fictional training lasts 150 minutes."
    r = qa.call("provider_unavailable", "POST", "/verify-claim", json={"text": claim, "include_evidence_graph": True})
    assert r["verification_result"] == "unavailable" and r["credibility_score"] is None
    r = qa.call("provider_unavailable", "POST", "/verify-claim/final", json={"text": claim})
    assert r["verification_result"] == "unavailable" and r["credibility_score"] is None
    r = qa.call("provider_unavailable", "POST", "/analysis/investigation-agent",
                json={"mode": "live", "claim": claim, "passages": [passage], "allow_external_search": True})
    check_agent(r, mode="live")
    assert r["stop_reason"] == "provider_unconfigured" and r["coverage"]["unique_passages"] == 1
    assert r["parts"][0]["state"] == "support_candidates_only"
    r = qa.call("provider_unavailable", "POST", "/analysis/evidence-reasoning",
                json={"claim": claim, "passages": [passage], "comparison": "contextual_and_nli"})
    assert r["nli"] is None and r["nli_status"] == "unavailable" and r["rows"][0]["label"] == "support_candidate"
    r = qa.call("provider_unavailable", "POST", "/analysis/investigation-semantic-review",
                json={"claim": claim, "passages": [passage], "allow_local_model": True})
    assert r["status"] == "unavailable", "Local model absence must remain explicit"
    qa.call("provider_unavailable", "POST", "/analysis/source-provenance", 503,
            json={"mode": "approved_fetch", "claim": claim, "source_ids": ["not-configured"], "authorized": True})
    qa.call("validation", "POST", "/analysis/investigation-agent", 422, json={"mode": "live", "claim": claim})
    qa.call("validation", "POST", "/analysis/investigation-semantic-review", 422, json={"claim": claim, "passages": [passage]})
    qa.call("validation", "POST", "/analysis/source-provenance", 422, json={"claim": claim, "documents": [{"body": passage}]})
    qa.call("validation", "POST", "/analysis/investigation-agent", 422,
            content=json.dumps({"claim": claim, "passages": ["\ud800"]}).encode(), headers={"Content-Type": "application/json"})
    qa.call("validation", "POST", "/analysis/investigation-agent", 422, json={"claim": claim, "passages": ["before\u0000after"]})
    qa.call("validation", "POST", "/analysis/investigation-agent", 413, content=b" " * (1024*1024+1),
            headers={"Content-Type": "application/json"})
    return {"browser_preflight_passed": True, "provider_mode": "keys_disabled", "synthetic_demo_mode": True}


def private_workflow(qa, store, users):
    group = "private_case_lifecycle"
    qa.call(group, "GET", "/cases", 401)
    def login(name):
        r = qa.call(group, "POST", "/cases/session/login", json={"username": name, "password": users[name]})
        return {"Authorization": "Bearer " + r["access_token"]}
    first, second = login("qa-first"), login("qa-second")
    claim = "The fictional training lasts 150 minutes."
    case = qa.call(group, "POST", "/cases", 201, headers=first,
                   json={"title": "Synthetic HTTP lifecycle", "claim": claim, "authorized": True, "retention_days": 7})
    path = "/cases/" + case["id"]
    body = "The fictional training lasts 150 minutes."
    case = qa.call(group, "POST", path+"/documents", 201, headers=first,
                   json={"version": case["version"], "authorized": True, "document": {"body": body, "url": "https://example.invalid/notice"}})
    document_id = case["documents"][0]["id"]
    assert case["documents"][0]["body_sha256"] == digest(body)
    stale = case["version"]
    case = qa.call(group, "POST", path+"/analyze", headers=first, json={"version": case["version"]})
    check_provenance(case["report"], body)
    assert case["report_sha256"] == store.text_hash(store.dump(case["report"]))
    assert qa.call(group, "GET", path, headers=first) == case
    assert qa.call(group, "GET", "/cases", headers=second)["cases"] == []
    qa.call(group, "GET", path, 404, headers=second)
    qa.call(group, "POST", path+"/analyze", 404, headers=second, json={"version": case["version"]})
    qa.call(group, "PATCH", path, 409, headers=first,
            json={"title": case["title"], "notes": "", "state": "closed", "version": stale})
    # Deliberately alter only the disposable SQLite fixture; never a user DB.
    with store.database() as db, store.transaction(db):
        original = db.execute("SELECT data FROM documents WHERE id=?", (document_id,)).fetchone()["data"]
        changed = json.loads(original); changed["body"] = "Synthetic changed body."
        db.execute("UPDATE documents SET data=? WHERE id=?", (store.dump(changed), document_id))
    qa.call(group, "GET", path, 409, headers=first)
    qa.call(group, "POST", path+"/analyze", 409, headers=first, json={"version": case["version"]})
    with store.database() as db, store.transaction(db):
        db.execute("UPDATE documents SET data=? WHERE id=?", ("invalid-json", document_id))
    qa.call(group, "GET", path, 409, headers=first)
    qa.call(group, "POST", path+"/analyze", 409, headers=first, json={"version": case["version"]})
    with store.database() as db, store.transaction(db):
        db.execute("UPDATE documents SET data=? WHERE id=?", (original, document_id))
    case = qa.call(group, "PATCH", path, headers=first, json={"title": case["title"], "notes": "Synthetic reviewed.",
                    "state": "closed", "version": case["version"]})
    qa.call(group, "POST", path+"/analyze", 409, headers=first, json={"version": case["version"]})
    case = qa.call(group, "PATCH", path, headers=first, json={"title": case["title"], "notes": case["notes"],
                    "state": "in_review", "version": case["version"]})
    case = qa.call(group, "DELETE", path+"/documents/"+document_id, headers=first, json={"version": case["version"]})
    assert not case["documents"] and case["report"] is None and case["report_sha256"] is None
    qa.call(group, "DELETE", path, headers=first, json={"version": case["version"]})
    qa.call(group, "GET", path, 404, headers=first)
    qa.call(group, "POST", "/cases/session/logout", headers=first)
    qa.call(group, "GET", "/cases", 401, headers=first)
    return {"owner_isolation": True, "saved_document_fingerprints": True, "corrupted_snapshot_refused": True,
            "stale_version_and_closed_case": True, "report_invalidation": True, "delete_and_logout": True,
            "database": "temporary_test_fixture_only"}


def public_sample(path):
    from prepare_public_practice import PILOT_SHA
    from audit_release_corpus import load_jsonl, sha, MAX_ROWS
    from app.services.investigation_agent import valid_text
    if sha(path) != PILOT_SHA:
        raise ValueError("Use the pinned Phase 21 public pilot; no private corpus accepted.")
    rows = load_jsonl(path, MAX_ROWS)
    # Predeclared stratified, deterministic sample; only single-part claims.
    # No use of case verdict, pair relation or model output during selection.
    eligible = [r for r in rows if valid_text(r["claim"]) and valid_text(r["candidate_passage"])
                and not any(c in r["claim"] for c in (";", "\n")) and r["claim"].strip()
                and r["candidate_passage"].strip() and len(r["claim"]) <= 2000
                and len(r["candidate_passage"]) <= 2000]
    selected = []
    for india in (True, False):
        pool = [r for r in eligible if (r["location_as_supplied"] == "IN") == india]
        pool.sort(key=lambda r: digest(PROTOCOL + "\0" + r["id"]))
        if len(pool) < 12:
            raise ValueError("Insufficient candidates for predeclared sample.")
        selected.extend(pool[:12])
    return selected, len(eligible), PILOT_SHA


def real_replay(qa, path):
    selected, eligible, fingerprint = public_sample(path)
    labels, states, provenance_counts = Counter(), Counter(), Counter()
    for row in selected:
        claim, body = row["claim"], row["candidate_passage"]
        result = qa.call("public_reasoning", "POST", "/analysis/evidence-reasoning",
                         json={"claim": claim, "passages": [body], "comparison": "contextual"})
        assert result["provenance"] == "submitted" and result["nli"] is None
        assert result["rows"][0]["text"] == body.strip()
        relation = result["rows"][0]["label"]
        labels[relation] += 1
        r = qa.call("public_investigation", "POST", "/analysis/investigation-agent",
                    json={"mode": "submitted", "claim": claim, "passages": [body]})
        check_agent(r, mode="submitted")
        assert len(r["parts"]) == 1 and len(r["evidence"]) == 1
        assert r["evidence"][0]["text"] == body.strip()
        assert r["parts"][0]["relations"][0]["label"] == relation
        states[r["parts"][0]["state"]] += 1
        p = qa.call("public_provenance", "POST", "/analysis/source-provenance",
                    json={"mode": "submitted", "claim": claim, "authorized": True,
                          "documents": [{"body": body, "url": row["evidence_url"]}]})
        check_provenance(p, body)
        for key in ("passages_returned", "support_candidates", "contradiction_candidates", "insufficient_passages"):
            provenance_counts[key] += p["coverage"][key]
    return {"source": "pinned Phase 21 AVeriTeC public practice candidates (CC BY-NC 4.0)",
            "input_sha256": fingerprint, "eligible_rows": eligible, "cases": len(selected),
            "india_location_as_supplied": 12, "other_location_or_unknown": 12,
            "selection_sha256": digest(json.dumps([r["id"] for r in selected])),
            "api_calls": 3 * len(selected), "cross_route_rule_agreement": len(selected),
            "exact_document_fingerprints_checked": len(selected), "whole_pair_labels": dict(labels),
            "investigation_states": dict(states), "provenance_passage_counts": dict(provenance_counts),
            "accuracy_measured": False, "source_live_verified": False}


def frozen_review(qa, pilot_path, model_path):
    from app.services.local_nli import is_reviewed_frozen_manifest, verify_manifest_files, REVIEWED_MODEL, REVIEWED_REVISION
    directory = model_path.resolve()
    manifest = json.loads((directory / "originx-nli.json").read_text(encoding="utf-8"))
    if not is_reviewed_frozen_manifest(manifest):
        raise ValueError("Only the pinned frozen review model is accepted.")
    verify_manifest_files(directory, manifest)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["EVIDENCE_NLI_MODEL_DIR"] = str(directory)
    import torch
    torch.set_num_threads(2)
    qa.client.timeout = httpx.Timeout(90.0)
    selected, _, _ = public_sample(pilot_path)
    counts, raw_predictions = Counter(), Counter()
    directional = leads = reverse = 0
    for row in selected:
        result = qa.call("public_frozen_review", "POST", "/analysis/investigation-semantic-review",
                         json={"claim": row["claim"], "passages": [row["candidate_passage"]], "allow_local_model": True})
        assert result["status"] == "completed" and result["completed_pairs"] == 1, "Frozen review did not complete"
        assert result["model"] == REVIEWED_MODEL and result["revision"] == REVIEWED_REVISION
        item = result["rows"][0]
        assert item["rule_label"] == "insufficient", "Whole-pair rule output drifted from public replay"
        counts[item["review_category"]] += 1
        raw_predictions[item["forward"]["prediction"] or "abstained_or_unscored"] += 1
        directional += result["directional_forward"]
        leads += result["reciprocal_review_leads"]
        reverse += result["reverse_comparisons"]
    return {"model": REVIEWED_MODEL, "revision": REVIEWED_REVISION, "pairs": len(selected),
            "completed_pairs": sum(counts.values()), "raw_gate_predictions": dict(raw_predictions),
            "review_categories": dict(counts), "directional_forward": directional,
            "reciprocal_review_leads": leads, "reverse_comparisons": reverse,
            "independent_pair_labels": 0, "accuracy_measured": False, "production_model_changed": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--public-pilot", type=Path)
    p.add_argument("--acknowledge-noncommercial", action="store_true")
    p.add_argument("--frozen-model", type=Path, help="Optional pinned local model; requires public pilot.")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.frozen_model and not a.public_pilot:
        p.error("Frozen review requires the same public pilot sample.")
    if a.public_pilot and not a.acknowledge_noncommercial:
        p.error("Public pilot replay is noncommercial research only.")
    from audit_release_corpus import private_path, write_new
    if a.out and private_path(a.out).exists():
        p.error("Use a new output path.")
    with tempfile.TemporaryDirectory(prefix="originx-http-qa-") as temp:
        with local_server(Path(temp)/"qa.sqlite3") as (client, store, users):
            qa = QA(client)
            keyfree = key_free_workflows(qa)
            private = private_workflow(qa, store, users)
            replay = real_replay(qa, a.public_pilot) if a.public_pilot else None
            frozen = frozen_review(qa, a.public_pilot, a.frozen_model) if a.frozen_model else None
            report = {"protocol": PROTOCOL, "status": "passed", "transport": "real loopback HTTP to isolated Uvicorn server",
                      "measured_requests": sum(qa.status.values()), "expected_status_counts": dict(qa.status),
                      "request_groups": qa.metrics(), "key_free_workflows": keyfree, "private_workflow": private,
                      "public_replay": replay, "frozen_review": frozen, "browser_rendering_tested": False, "live_providers_tested": False,
                      "production_data_modified": False,
                      "limitations": ["Local sequential timings exclude deployment, provider and browser latency; not a load test.",
                                      "Previously exposed English public practice data is not an independent benchmark; rule agreement is not accuracy.",
                                      "Synthetic private lifecycle and deliberate corruption in an isolated temporary database only."]}
    if a.out:
        write_new(a.out, report)
    print(json.dumps({"status": report["status"], "measured_requests": report["measured_requests"],
                      "expected_status_counts": report["expected_status_counts"], "public_replay": replay, "frozen_review": frozen}))


if __name__ == "__main__":
    main()
