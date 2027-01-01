"""Replay the bounded investigator on licensed, local AVeriTeC development QA.

No live retrieval, case-level verdict predictions, raw text exports, or model fitting.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter, defaultdict
import json
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import investigation_agent as agent
from app.services.contextual_reasoning import contextual_pair
from benchmark_public_sources import load_cases as load_excerpt_contracts
from benchmark_averitec_retrieval import BM25, load_development
from import_averitec import LICENSE, REVISION, tokens, usable_answers

PROTOCOL = "originx-investigation-replay-v1"
MODES = ("neutral_top_four", "adaptive_top_two", "coverage_aware_v2")


def build_pool(rows):
    """Answer-only snippets; questions, labels and IDs never enter rank features."""
    documents, gold = {}, defaultdict(set)
    skipped = 0
    for row in rows:
        for _, answer in usable_answers(row):
            text = " ".join(x for x in (answer["answer"], answer.get("boolean_explanation")) if x).strip()
            if not text or len(text) > 2000 or not tokens(text):
                skipped += 1
                continue
            key = agent._fingerprint(text)
            documents.setdefault(key, text)
            gold[row["case_id"]].add(key)
    return documents, gold, skipped


def query_tokens(query):
    # Treat the agent's generated suffix as soft expansion, not NewsAPI's
    # Boolean syntax. Preserve "and"/"or" words inside the original claim.
    if query.startswith("(") and ") AND (" in query and query.endswith(")"):
        initial, followup = query[1:-1].split(") AND (", 1)
        return tokens(initial) + [word for word in tokens(followup) if word != "or"]
    return tokens(query)


async def replay_case(row, mode, index, documents):
    initial = {}

    async def provider(query, part, round_number, page, limit):
        if round_number == 1:
            ranking = index.rank(query_tokens(query), limit=4)
            initial[part] = ranking
            selected = ranking[:2]
        elif mode == "neutral_top_four":
            # Fair nonadaptive comparator: same initial query, next two ranks.
            selected = initial.get(part, [])[2:4]
        elif page == 2:
            selected = index.rank(query_tokens(query), limit=page * limit)[limit:page * limit]
        else:
            selected = index.rank(query_tokens(query), limit=limit)
        return [{"text": documents[key], "field": "description"} for key in selected]

    # Use the actual production orchestration with a private in-process provider.
    # Neither the payload nor the misleading live-mode marker is exported.
    return await agent.investigate("live", row["claim"], provider=provider, replay_legacy=mode != "coverage_aware_v2")


def summarize_case(report, gold):
    fingerprints = {item["id"]: item["normalized_sha256"] for item in report["evidence"]}
    first = {fingerprints[e] for q in report["trace"] if q["round"] == 1 for e in q["evidence_ids"]}
    second = {fingerprints[e] for q in report["trace"] if q["round"] == 2 for e in q["evidence_ids"]}
    final = first | second
    states = Counter(p["state"] for p in report["parts"])
    return {
        "first_hit": bool(first & gold), "final_hit": bool(final & gold),
        "first_recall": len(first & gold) / len(gold), "final_recall": len(final & gold) / len(gold),
        "all_attached": gold <= final, "second_new": len(second - first),
        "second_new_gold": len((second - first) & gold), "unique_passages": len(final),
        "no_novel_followup": not (second - first), "second_rescues_missed_case": not first & gold and bool(final & gold),
        "queries": report["coverage"]["queries_attempted"],
        "all_parts_insufficient": states["insufficient"] == len(report["parts"]),
        "part_states": dict(states),
    }


def aggregate(results):
    if not results:
        return None
    rates = ("first_hit", "final_hit", "first_recall", "final_recall", "all_attached",
             "no_novel_followup", "second_rescues_missed_case", "all_parts_insufficient")
    means = ("second_new", "second_new_gold", "unique_passages", "queries")
    states = Counter()
    for record in results:
        states.update(record["part_states"])
    return {
        "cases": len(results),
        **{key: statistics.mean(r[key] for r in results) for key in rates},
        **{f"mean_{key}": statistics.mean(r[key] for r in results) for key in means},
        "part_states": dict(sorted(states.items())),
    }


def attached_answer_diagnostic(rows, documents, gold):
    """Isolate rule coverage with case-attached QA supplied directly.

    There is no relation gold here. Count abstentions, never score them as
    correct/incorrect using the case's upstream verdict.
    """
    labels = Counter()
    all_insufficient = 0
    for row in rows:
        case_labels = Counter()
        for part in agent.decompose(row["claim"]):
            for identifier in sorted(gold[row["case_id"]]):
                result = contextual_pair(part, documents[identifier])
                case_labels[result["label"]] += 1
        labels.update(case_labels)
        all_insufficient += int(not (case_labels["support_candidate"] or case_labels["contradiction_candidate"]))
    return {"cases": len(rows), "comparisons": sum(labels.values()), "candidate_counts": dict(sorted(labels.items())),
            "cases_all_insufficient": all_insufficient}


async def authored_excerpt_diagnostic():
    """Existing, developer-authored public-excerpt relation contracts only."""
    _, cases = load_excerpt_contracts()
    counts = Counter()
    for case in cases:
        result = await agent.investigate("submitted", case["claim"], [case["passage"]])
        if len(result["parts"]) != 1 or len(result["parts"][0]["relations"]) != 1:
            raise ValueError("Public excerpt contract is not a single claim/passage.")
        observed = result["parts"][0]["relations"][0]["label"]
        counts["matches"] += int(observed == case["expected"])
        counts["directional"] += int(observed != "insufficient")
    return {"cases": len(cases), **counts, "scope": "Previously known developer-authored public-excerpt contracts; not held-out accuracy."}


async def evaluate(directory, modes=MODES):
    rows, provenance = load_development(directory)
    documents, gold, skipped = build_pool(rows)
    eligible = []
    excluded = Counter()
    for row in rows:
        try:
            if len(row["claim"]) > 2000:
                raise ValueError
            agent.decompose(row["claim"])
        except ValueError:
            excluded["outside_claim_contract"] += 1
            continue
        if not gold[row["case_id"]]:
            excluded["no_eligible_attached_answer"] += 1
            continue
        eligible.append(row)
    if not eligible:
        raise ValueError("No eligible cases.")
    index = BM25({key: tokens(text) for key, text in documents.items()})
    metrics = {}
    first_round = None
    for mode in modes:
        results = [(row, summarize_case(await replay_case(row, mode, index, documents), gold[row["case_id"]])) for row in eligible]
        signature = [(r["first_hit"], r["first_recall"]) for _, r in results]
        if first_round is not None and first_round != signature:
            raise ValueError("Comparators differ in their initial retrieval.")
        first_round = signature
        metrics[mode] = {
            "overall": aggregate([r for _, r in results]),
            "location_IN_as_supplied": aggregate([r for row, r in results if row["location_iso_as_supplied"] == "IN"]),
        }
    return {
        "protocol": PROTOCOL, "status": "completed_local_public_development_replay",
        "dataset_revision": REVISION, "dataset_license": LICENSE,
        "development_sha256": provenance["local_artifact_sha256"]["development_diagnostic.jsonl"],
        "eligible_cases": len(eligible), "input_cases": len(rows), "excluded_cases": dict(excluded),
        "unique_answer_passages": len(documents), "excluded_answer_observations": skipped,
        "annotated_case_passage_links": sum(len(gold[row["case_id"]]) for row in eligible),
        "method": {
            "ranker": "Fixed BM25 answer-only, content-hash tie break; generated follow-up terms treated as soft expansion",
            "initial": "Top 2 per part (identical for all arms)",
            "neutral_top_four": "Next two from original ranking; fixed nonadaptive comparator",
            "adaptive_top_two": "Top two from the adaptive query; Phase 17 candidate budget",
            "coverage_aware_v2": "Continue neutral ranking when initial results have no aligned evidence; otherwise inspect up to four adaptive candidates and prioritize unseen passages",
            "relevance": "Attached eligible QA answers by normalized passage fingerprint, not independent relevance or NLI labels",
            "retention_budget": 4, "provider_calls_per_part": 2,
            "fitted_on_dev": False, "policy_revised_after_dev_baseline": True, "network": False,
        },
        "metrics": metrics,
        "attached_answer_diagnostic": attached_answer_diagnostic(eligible, documents, gold),
        "authored_excerpt_diagnostic": await authored_excerpt_diagnostic(),
        "limitations": [
            "Curated QA answer pool, not independent web evidence or live NewsAPI ranking. Boolean operators are approximated as soft lexical expansion.",
            "Public development data is not blind. Other cases' answers are unlabeled for a query; attached answers can be incomplete.",
            "Only aggregate metrics are exported; source observations, case labels and text remain private. India tag does not measure language performance.",
            "Candidate coverage and rule abstention are descriptive, not verdict accuracy, NLI accuracy or a measure of source authenticity.",
            "Coverage-aware arm may inspect up to four adaptive second-round candidates instead of two; retention and provider-call budgets are unchanged.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--research-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--acknowledge-noncommercial", action="store_true", required=True)
    parser.add_argument("--baseline-only", action="store_true", help="Replay only the original strategies")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Refusing to overwrite a prior report.")
    try:
        report = asyncio.run(evaluate(args.research_dir, MODES[:2] if args.baseline_only else MODES))
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (KeyError, ValueError, TypeError, OSError) as exc:
        parser.exit(2, f"Benchmark stopped: {type(exc).__name__}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
