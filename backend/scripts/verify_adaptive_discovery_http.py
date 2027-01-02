"""Run real HTTP discovery QA against isolated, provider-disabled local server."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

from verify_investigation_http import QA, local_server, public_sample

ENDPOINT = "/analysis/adaptive-discovery"


def verify(path):
    with tempfile.TemporaryDirectory(prefix="originx-discovery-") as temp:
        with local_server(Path(temp)/"qa.sqlite") as (client, _store, _users):
            from app.services.adaptive_discovery import PassageIndex, terms, covered
            from app.services.contextual_reasoning import contextual_pair
            selected, _, _ = public_sample(path)
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            qa = QA(client)
            hits = 0
            for row in selected:
                others = sorted((r for r in rows if r["identity_group"]!=row["identity_group"]),
                                key=lambda r: hashlib.sha256((row["id"]+":"+r["id"]).encode()).hexdigest())[:11]
                pool = [r["candidate_passage"] for r in sorted(others+[row],key=lambda r:r["id"])]
                result = qa.call("public_local_discovery","POST",ENDPOINT,json={"mode":"local","claim":row["claim"],"pool":pool})
                claim = row["claim"].strip()
                query = terms(claim)
                index = PassageIndex(pool)
                first = index.select(query,set(),set(),has_evidence=False)
                seen = {index.fingerprints[i] for i in first}
                observed = covered(query,[pool[i] for i in first])
                second = index.select(query,observed,seen,has_evidence=bool(first))
                assert [r["text"] for r in result["evidence"]] == [pool[i] for i in first+second]
                assert result["parts"][0]["final"]["matched"] == len(covered(query,[r["text"] for r in result["evidence"]]))
                for relation in result["parts"][0]["relations"]:
                    text=next(r["text"] for r in result["evidence"] if r["id"]==relation["evidence_id"])
                    assert {k:v for k,v in relation.items() if k!="evidence_id"}==contextual_pair(claim,text)
                hits += row["candidate_passage"] in [r["text"] for r in result["evidence"]]
            plan=qa.call("offline_plan","POST",ENDPOINT,json={"claim":"River bridge reopened Monday","seeds":["River bridge closed."]})
            assert plan["trace"][0]["status"]=="planned_only" and "monday" in plan["trace"][0]["focus_terms"]
            live=qa.call("unconfigured_provider","POST",ENDPOINT,json={"mode":"live","claim":"River bridge","allow_external_search":True})
            assert live["stop_reason"]=="provider_unavailable"
            for payload in [{"mode":"live","claim":"bridge"}, {"mode":"plan","claim":"bridge","pool":["source"]},
                            {"mode":"local","claim":"bridge","pool":["x"]*41}, {"claim":"bridge","verdict":"true"}]:
                qa.call("invalid_request","POST",ENDPOINT,expected=422,json=payload)
            qa.call("body_limit","POST",ENDPOINT,expected=413,content=b"x"*(2*1024*1024+1),
                    headers={"Content-Type":"application/json"})
            print(f"Verified {len(qa.ids)} real HTTP responses: {dict(qa.status)}; 24 public cases, {hits} exact attachments found. No external provider call.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot", type=Path,required=True)
    verify(p.parse_args().pilot)
