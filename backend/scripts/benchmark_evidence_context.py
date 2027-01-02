"""Public-pilot diagnostic: known attached answer retrieval, not claim verification."""
import argparse
import hashlib
import json
from pathlib import Path

from app.services.evidence_context import EvidenceIndex, QUESTION_WEIGHT, combined_scores, ranks

SHA = "b39530f1226e1f7e8133a28cb66a7b0ee7828c793b768ae39bc1c6f6c7f35f1f"
SEED = "originx-evidence-context-v1"


def order(key):
    return hashlib.sha256(f"{SEED}:{key}".encode()).hexdigest()


def aggregate(pairs):
    n = len(pairs)
    def metric(col):
        vals = [p[col] for p in pairs]
        return {"hit_at_1": sum(r == 1 for r in vals), "hit_at_3": sum(0 < r <= 3 for r in vals),
                "hit_at_5": sum(0 < r <= 5 for r in vals), "mrr": round(sum(1/r for r in vals if r)/n, 6),
                "unranked": vals.count(0)}
    def value(rank):
        return 1/rank if rank else 0
    return {"queries": n, "answer_only": metric(0), "question_aware": metric(1),
            "improved": sum(value(b)>value(a) for a,b in pairs),
            "regressed": sum(value(b)<value(a) for a,b in pairs),
            "unchanged": sum(a==b for a,b in pairs)}


def run(path):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("Expected exact pinned Phase 21 public pilot.")
    rows = sorted((json.loads(line) for line in raw.splitlines()), key=lambda r: order(r["id"]))
    if len(rows) != 591 or len({r["identity_group"] for r in rows}) != 591:
        raise ValueError("Expected 591 distinct identity groups.")
    records = [{"passage": r["candidate_passage"], "question": r["upstream_question"]} for r in rows]
    full = EvidenceIndex(records)
    full_pairs, bounded_pairs = [], []
    for i,r in enumerate(rows):
        _, a, q = full.score(r["claim"])
        full_pairs.append((ranks(a).get(i,0), ranks(combined_scores(a,q)).get(i,0)))
        # Eleven deterministic distractors, independent of text and scores.
        ids = sorted((j for j in range(len(rows)) if j != i), key=lambda j: order(r["id"]+":"+rows[j]["id"]))[:11]
        ids = sorted(ids + [i])
        index = EvidenceIndex([records[j] for j in ids])
        _, a, q = index.score(r["claim"])
        j = ids.index(i)
        bounded_pairs.append((ranks(a).get(j,0), ranks(combined_scores(a,q)).get(j,0)))
    return {"version": "evidence-context-v1", "input_sha256": SHA, "dataset": "Phase 21 AVeriTeC English public research pilot",
            "source_revision": rows[0]["source_revision"], "license": "CC-BY-NC-4.0", "seed": SEED,
            "question_weight": QUESTION_WEIGHT, "records": len(rows), "full_pool": aggregate(full_pairs),
            "bounded_12": aggregate(bounded_pairs),
            "limitations": [
                "Known upstream attached record is the target, not an independently judged relevant or sufficient passage. Other relevant records may exist.",
                "Upstream questions were created for the claim; they are privileged metadata and can leak claim wording. This is an optimistic diagnostic, not blind live-search performance.",
                "The public English pilot was previously exposed; not a fresh private holdout. No pair labels, fact-check accuracy, or multilingual quality metrics.",
                "The bounded pool uses deterministic unrelated distractors, not realistic hard negatives. Raw noncommercial research records are not distributed in this report.",
            ]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = run(args.pilot)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n")
    print(json.dumps(report, indent=2))
