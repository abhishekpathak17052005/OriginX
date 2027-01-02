"""Public observed cue profile + controlled excerpt-perturbation checks; no truth labels."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from app.services.evidence_quality import review_quality, temporal_cues, numeric_cues, quotes, verbatim_position

SHA="b39530f1226e1f7e8133a28cb66a7b0ee7828c793b768ae39bc1c6f6c7f35f1f"
SEED="originx-evidence-quality-v1"


def row_for(claim, passage, anchors=None):
    return review_quality(claim,[{"passage":passage}],anchors or [])["parts"][0]["rows"][0]


def run(path):
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA:
        raise ValueError("Expected pinned Phase 21 public research pilot.")
    rows=[json.loads(line) for line in raw.splitlines()]
    if len(rows)!=591 or len({r["identity_group"] for r in rows})!=591:
        raise ValueError("Expected 591 public identity groups.")
    profile=Counter()
    for r in rows:
        claim,passage=r["claim"],r["candidate_passage"]
        cd,pd=temporal_cues(claim),temporal_cues(passage)
        cn,pn=numeric_cues(claim,cd),numeric_cues(passage,pd)
        cq,pq=quotes(claim),quotes(passage)
        profile.update({"claim_explicit_date":bool(any(c["value"] for c in cd)),
                        "passage_explicit_date":bool(any(c["value"] for c in pd)),
                        "claim_unresolved_date":bool(any(not c["value"] for c in cd)),
                        "claim_numeric_literal":bool(cn),"passage_numeric_literal":bool(pn),
                        "claim_direct_quote":bool(cq),"passage_direct_quote":bool(pq)})
        # Profile mentions only, no inferred relation or accuracy.
        if any(c["value"] for c in cd):
            profile["both_have_absolute_date"]+=bool(any(p["value"] for p in pd))
            profile["shared_absolute_date_mention"]+=bool({c["value"] for c in cd if c["value"]}&{p["value"] for p in pd if p["value"]})
        if cq:
            profile["at_least_one_verbatim_quote_in_passage"]+=any(verbatim_position(passage,q["text"])>=0 for q in cq)
    # Select by ID hash, not by quality/pair label. Append fictional marker sentences
    # to existing excerpts, with expected literal contracts independent of factual truth.
    eligible=[r for r in rows if len(r["candidate_passage"])<=1500 and
              not any(s in r["candidate_passage"] for s in ("2096-02-08","2096-02-09","Zyphora Observatory","Nerith Observatory",
                                                            "987654 km","987653 km","amber lantern remains closed","amber lantern remains open"))]
    sample=sorted(eligible,key=lambda r:hashlib.sha256((SEED+":"+r["id"]).encode()).hexdigest())[:120]
    if len(sample)!=120:
        raise ValueError("Insufficient controlled challenge cases.")
    counters=Counter()
    for r in sample:
        base=r["candidate_passage"]
        # Fictional markers deliberately not attached to the original proposition.
        claim='Zyphora Observatory was inspected on 2096-02-08, measured 987654 km and stated “amber lantern remains closed”.'
        variants=[
            ("exact",base+'\nFictional fixture: Zyphora Observatory on 2096-02-08 measured 987654 km and stated “amber lantern remains closed”.',
             {"entity":True,"date":"matching_date_mention","number":"matching_literal","quote":"verbatim_in_quoted_text"}),
            ("changed",base+'\nFictional fixture: Nerith Observatory on 2096-02-09 measured 987653 km and stated “amber lantern remains open”.',
             {"entity":False,"date":"different_date_mentions","number":"different_comparable_literals","quote":"similar_quote_review"}),
        ]
        for name,passage,expected in variants:
            result=row_for(claim,passage,["Zyphora Observatory"])
            actual={"entity":result["entities"][0]["match"] is not None,"date":result["dates"][0]["status"],
                    "number":result["numbers"][0]["status"],"quote":result["quotes"][0]["status"]}
            for key,value in expected.items():
                counters[f"{name}_{key}_checks"]+=1
                counters[f"{name}_{key}_passed"]+=actual[key]==value
            # Invariance: audit cues cannot change the existing passage-only relation.
            from app.services.contextual_reasoning import contextual_pair
            counters["relation_invariance_checks"]+=1
            counters["relation_invariance_passed"]+=result["relation"]==contextual_pair(claim,passage)
    return {"version":SEED,"input_sha256":SHA,"source_revision":rows[0]["source_revision"],"records":len(rows),
            "license":"CC-BY-NC-4.0","observed_profile":dict(profile),"controlled_cases":len(sample),
            "controlled_variants":2*len(sample),"controlled_checks":dict(counters),
            "limitations":[
                "Observed public profile counts literal cues only; upstream questions, verdicts and pair labels are not used.",
                "Controlled contrasts append explicitly fictional date, numeric, anchor and quote markers to real candidate excerpts; they are synthetic extraction contracts, not independent real-world scope-error labels.",
                "Public English pilot is previously exposed; no fresh held-out evaluation, source verification, entity disambiguation, semantic quality accuracy, or multilingual generalization is measured.",
                "Only aggregate outputs are committed; raw licensed research texts remain outside Git."
            ]}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    report=run(args.pilot)
    args.out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
