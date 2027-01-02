"""Real loopback scope-audit QA, optionally verify pinned local model second opinion."""
import argparse
import json
import os
from pathlib import Path
import tempfile

import httpx

from verify_investigation_http import QA, local_server, public_sample

ENDPOINT="/analysis/evidence-quality"
SEMANTIC="/analysis/investigation-semantic-review"


def verify(path,model_path=None):
    with tempfile.TemporaryDirectory(prefix="originx-evidence-quality-") as temp:
        with local_server(Path(temp)/"qa.sqlite") as (client,_store,_users):
            from app.services.contextual_reasoning import contextual_pair
            selected,_,_=public_sample(path)
            qa=QA(client)
            for row in selected:
                claim,passage=row["claim"],row["candidate_passage"]
                report=qa.call("public_scope","POST",ENDPOINT,json={"claim":claim,"records":[{"passage":passage}]})
                assert report["records"][0]["passage"]==passage
                returned=report["parts"][0]["rows"][0]
                assert returned["relation"]==contextual_pair(claim.strip(),passage)
                for span in returned["passage_dates"]+returned["passage_numbers"]:
                    assert passage[span["start"]:span["end"]]==span["text"]
                for q in returned["quotes"]:
                    for key in ("match","context"):
                        span=q[key]
                        if span:
                            assert passage[span["start"]:span["end"]]==span["text"]
            # Legal/semantic flags deliberately separate from actual data.
            claim='The North Bridge reopened on 12 January 2026, spans 2 km, and the mayor said “safety inspection results are final”.; The road will be closed for 2 hours tomorrow for maintenance.'
            passages=[
                'The North Bridge reopened on 2026-01-12 and spans 2 km. The mayor stated “safety inspection results are final”.',
                'The South Bridge reopened on 2026-01-15 and spans 3 km. The mayor stated “safety inspection results are not final”.',
                'The road will be closed for 2 hours tomorrow for maintenance.',
                'The road will be closed for 3 hours tomorrow for maintenance.',
            ]
            fixture=qa.call("fictional_scope","POST",ENDPOINT,json={"claim":claim,"anchors":["North Bridge","road"],
                            "records":[{"passage":p} for p in passages]})
            row=fixture["parts"][0]["rows"][1]
            assert row["entities"][0]["match"] is None and row["dates"][0]["status"]=="different_date_mentions"
            assert row["numbers"][0]["status"]=="different_comparable_literals"
            assert row["quotes"][0]["status"]=="similar_quote_review"
            assert fixture["parts"][1]["opposing_candidates"][0]["direct_reciprocal_conflict"]
            for payload in ({"claim":"bridge","records":[]},
                            {"claim":"bridge","records":[{"passage":"x","published_on":"2026-02-30"}]},
                            {"claim":"bridge","records":[{"passage":"x"}],"anchors":["other"]},
                            {"claim":"bridge","records":[{"passage":"x","verdict":"true"}]}):
                qa.call("invalid_request","POST",ENDPOINT,expected=422,json=payload)
            qa.call("body_limit","POST",ENDPOINT,expected=413,content=b"x"*(1024*1024+1),headers={"Content-Type":"application/json"})
            semantic_payload={"claim":fixture["claim"],"passages":[r["passage"] for r in fixture["records"]],"allow_local_model":True}
            unavailable=qa.call("unconfigured_model","POST",SEMANTIC,json=semantic_payload)
            assert unavailable["status"]=="unavailable" and unavailable["completed_pairs"]==0
            model_summary="unconfigured model fallback checked"
            if model_path:
                from app.services.local_nli import is_reviewed_frozen_manifest, verify_manifest_files, REVIEWED_MODEL, REVIEWED_REVISION
                directory=model_path.resolve()
                manifest=json.loads((directory/"originx-nli.json").read_text())
                assert is_reviewed_frozen_manifest(manifest)
                verify_manifest_files(directory,manifest)
                os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",EVIDENCE_NLI_MODEL_DIR=str(directory))
                import torch
                torch.set_num_threads(2)
                client.timeout=httpx.Timeout(90)
                result=qa.call("frozen_second_opinion","POST",SEMANTIC,json=semantic_payload)
                assert result["status"]=="completed" and result["completed_pairs"]==8
                assert result["model"]==REVIEWED_MODEL and result["revision"]==REVIEWED_REVISION
                lookup={(p["id"],r["evidence_id"]):r["relation"]["label"] for p in fixture["parts"] for r in p["rows"]}
                assert all(lookup[(r["part_id"],r["evidence_id"])]==r["rule_label"] for r in result["rows"])
                model_summary=f"pinned model completed {result['completed_pairs']} fictional text pairs, {result['reciprocal_review_leads']} reciprocal review leads; labels unchanged"
            print(f"Verified {len(qa.ids)} real HTTP responses: {dict(qa.status)}; 24 public cases; {model_summary}.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot",type=Path,required=True)
    p.add_argument("--frozen-model",type=Path)
    args=p.parse_args()
    verify(args.pilot,args.frozen_model)
