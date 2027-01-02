"""Exercise the unified report over real, key-free loopback HTTP."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile

from verify_investigation_http import QA, local_server

PATH = "/analysis/investigation-brief"


def validate(report):
    from app.services.investigation_brief import report_digest
    assert report["report_sha256"] == report_digest(report)
    registry = {e["id"]: e for e in report["records"]}
    assert len(registry) == report["coverage"]["unique_passages"]
    assert sum(len(r["observations"]) for r in registry.values()) == report["coverage"]["input_records"]
    assert report["coverage"]["audited_pairs"] == len(registry) * len(report["parts"])
    for r in registry.values():
        for o in r["observations"]:
            assert hashlib.sha256(o["exact_text"].encode()).hexdigest() == o["exact_sha256"]
    for p in report["parts"]:
        assert {r["evidence_id"] for r in p["rows"]} == set(registry)
        for r in p["rows"]:
            raw = registry[r["evidence_id"]]["passage"]
            for span in r["matched_spans"]:
                assert raw[span["start"]:span["end"]] == span["text"]
    for step in report["discovery_trace"]:
        for eid in step["evidence_ids"]:
            assert registry[eid]["discovery_step"] == step["id"]


def main():
    with tempfile.TemporaryDirectory() as tmp, local_server(Path(tmp)/"qa.db") as (client, _, _):
        qa = QA(client)
        capability = qa.call("capability", "GET", "/health/capabilities")
        assert all(v == "not_configured" for v in capability["providers"].values())
        demo = qa.call("fictional", "POST", PATH, json={"mode": "demo"})
        validate(demo)
        assert [p["state"] for p in demo["parts"]] == ["conflicting_candidates", "support_candidates_only", "insufficient"]
        assert demo["coverage"]["normalized_copies"] == 1
        assert demo == qa.call("fictional", "POST", PATH, json={"mode": "demo"})
        claim = "The road will be closed for 2 hours tomorrow for maintenance."
        records = [{"role": "seed", "passage": claim}]+[
            {"role": "candidate", "passage": f"The road will be closed for {n} hours tomorrow for maintenance."}
            for n in range(3, 14)]
        r = qa.call("full_collection", "POST", PATH, json={"claim": claim, "records": records})
        validate(r)
        not_prioritized = {e["id"] for e in r["records"] if e["priority"] == "not_prioritized"}
        assert len(not_prioritized) == 7 and not_prioritized <= set(r["parts"][0]["challenge_ids"])
        for role in ("seed", "candidate"):
            r = qa.call("submitted", "POST", PATH, json={"claim": claim, "records": [{"role": role, "passage": claim}]})
            validate(r)
            assert r["parts"][0]["state"] == "support_candidates_only"
            assert r["records"][0]["priority"] == ("seed" if role == "seed" else "discovered")
        r = qa.call("unicode", "POST", PATH, json={"claim": "मराठी भाषा", "records": [{"passage": "😀 मराठी भाषा"}], "anchors": ["मराठी भाषा"]})
        validate(r)
        for payload in [
            {"mode": "live"}, {"mode": "demo", "claim": "changed"},
            {"mode": "demo", "allow_external_search": True}, {"claim": claim, "records": []},
            {"claim": claim, "records": [{"passage": " "}]},
            {"claim": claim, "records": [{"passage": claim, "url": "file:///secret"}]},
            {"claim": claim, "records": [{"passage": claim, "published_on": "2026-02-30"}]},
            {"claim": claim, "records": [{"passage": claim}]*13},
            {"claim": claim, "records": [{"passage": claim}], "anchors": ["different"]},
        ]:
            qa.call("rejected", "POST", PATH, 422, json=payload)
        qa.call("rejected", "POST", PATH, 413, content=b" "* (512*1024+1), headers={"Content-Type": "application/json"})
        print(json.dumps({"status": "passed", "responses": dict(qa.status), "metrics": qa.metrics(),
                          "fictional_coverage": demo["coverage"], "fictional_report_sha256": demo["report_sha256"],
                          "limitations": "Loopback HTTP, fictional data. Not browser testing or fact accuracy."}, indent=2))


if __name__ == "__main__":
    main()
