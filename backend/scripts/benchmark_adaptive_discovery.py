"""Answer-only public replay; no upstream research questions or case labels."""
import argparse
import hashlib
import json
from pathlib import Path

from app.services.adaptive_discovery import GAP_WEIGHT, PassageIndex, covered, terms

SHA = "b39530f1226e1f7e8133a28cb66a7b0ee7828c793b768ae39bc1c6f6c7f35f1f"
SEED = "originx-adaptive-discovery-v1"


def ordered(key):
    return hashlib.sha256(f"{SEED}:{key}".encode()).hexdigest()


def compare(index, claim, target):
    query = terms(claim)
    scores = index.base_scores(query)
    first = index.select(query, set(), set(), has_evidence=False, base=scores)
    seen = {index.fingerprints[i] for i in first}
    observed = covered(query, [index.passages[i] for i in first])
    baseline = first + index.select(query, observed, seen, has_evidence=bool(first), adaptive=False, base=scores)
    adaptive = first + index.select(query, observed, seen, has_evidence=bool(first), base=scores)
    def summary(ids):
        # Count a single matching normalized attachment, not duplicate records.
        hit = index.fingerprints[target] in {index.fingerprints[i] for i in ids}
        coverage = len(covered(query, [index.passages[i] for i in ids])) / len(query) if query else 0
        return hit, coverage, len(ids)
    return summary(baseline), summary(adaptive), summary(first)


def aggregate(rows):
    n = len(rows)
    def stats(j):
        return {"known_attachment_hits": sum(r[j][0] for r in rows),
                "mean_lexical_coverage": round(sum(r[j][1] for r in rows)/n, 6),
                "mean_selected": round(sum(r[j][2] for r in rows)/n, 6)}
    return {"queries": n, "initial_top_2": stats(2), "neutral_top_4": stats(0), "adaptive_top_4": stats(1),
            "attachment_gains": sum(not a[0] and b[0] for a,b,_ in rows),
            "attachment_losses": sum(a[0] and not b[0] for a,b,_ in rows),
            "coverage_improved": sum(b[1] > a[1] for a,b,_ in rows),
            "coverage_regressed": sum(b[1] < a[1] for a,b,_ in rows)}


def run(path):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("Expected exact pinned Phase 21 public pilot.")
    rows = sorted((json.loads(line) for line in raw.splitlines()), key=lambda r: ordered(r["id"]))
    if len(rows) != 591 or len({r["identity_group"] for r in rows}) != 591:
        raise ValueError("Expected 591 distinct identity groups.")
    passages = [r["candidate_passage"] for r in rows]
    full_index = PassageIndex(passages)
    full, bounded = [], []
    for i,r in enumerate(rows):
        full.append(compare(full_index, r["claim"], i))
        ids = sorted((j for j in range(len(rows)) if j != i), key=lambda j: ordered(r["id"]+":"+rows[j]["id"]))[:39]
        ids = sorted(ids+[i])
        bounded.append(compare(PassageIndex([passages[j] for j in ids]), r["claim"], ids.index(i)))
    return {"version": SEED, "input_sha256": SHA, "source_revision": rows[0]["source_revision"],
            "records": len(rows), "license": "CC-BY-NC-4.0", "gap_weight": GAP_WEIGHT,
            "full_pool": aggregate(full), "bounded_40": aggregate(bounded),
            "limitations": [
                "Known upstream attachment retrieval, not relevance labels or misinformation accuracy. Matching normalized copies count as a hit.",
                "Same first two selections and at most two more in both arms. Adaptive adds a fixed missing-term boost; no upstream questions, labels or provider results are used.",
                "Public English development pilot was previously exposed; not independent holdout. The 40-item pool uses hash-selected distractors, not independently judged hard negatives.",
                "Lexical coverage can increase with irrelevant or contradictory passages. No live NewsAPI or source verification performance is measured.",
                "Aggregate only; raw research data and source records stay outside Git.",
            ]}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    report = run(args.pilot)
    args.out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
