"""Actual local frozen-model semantic review diagnostic (aggregate output only).

Known public NLI selections and local licensed AVeriTeC QA; no verdict labels
are assigned to AVeriTeC pairs. No remote inference or training.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.contextual_reasoning import contextual_pair
from app.services.investigation_agent import decompose
from app.services.investigation_semantic_review import (
    DIRECTIONS, classify_review, _model_rows, scope_markers,
)
from app.services.local_nli import REVIEWED_MODEL, REVIEWED_REVISION, REVIEWED_FILES, NliUnavailable
from benchmark_averitec_retrieval import load_development
from benchmark_investigation_agent import build_pool
from benchmark_nli_regression import external_cases, SELECTION_SHA

PROTOCOL = "originx-investigation-semantic-review-v1"


def compare(claim, passage):
    rule = contextual_pair(claim, passage)
    forward = _model_rows(claim, [passage])[0]
    reverse = _model_rows(passage, [claim])[0] if forward["prediction"] in DIRECTIONS else None
    _, reciprocal_only = classify_review(rule, forward, reverse)
    category, reciprocal = classify_review(rule, forward, reverse, scope_markers(claim, passage))
    return {
        "rule_label": rule["label"],
        "forward": forward["prediction"], "reciprocal_only": reciprocal_only, "reciprocal": reciprocal, "category": category,
        "forward_status": forward["status"],
    }


def directional_metrics(rows, key):
    decisions = [(gold, result[key]) for gold, result in rows if result[key] in DIRECTIONS]
    correct = sum(gold == pred for gold, pred in decisions)
    wrong = len(decisions) - correct
    return {
        "pairs": len(rows), "directional_leads": len(decisions), "correct_directional": correct,
        "wrong_directional": wrong, "directional_precision": correct / len(decisions) if decisions else None,
        "directional_coverage": len(decisions) / len(rows) if rows else None,
        "contradiction_as_entailment": sum(gold == "contradiction" and pred == "entailment" for gold, pred in decisions),
        "neutral_as_directional": sum(gold == "neutral" for gold, _ in decisions),
    }


def evaluate_labeled(groups):
    metrics = {}
    for name in ("xnli_held_out", "nan_nli", "indic_mr", "fictional_contrast"):
        rows = [(row, compare(row["hypothesis"], row["premise"])) for row in groups[name]]

        def summarize(records):
            labeled = [(row["label"], r) for row, r in records]
            return {"one_way": directional_metrics(labeled, "forward"),
                    "reciprocal_only": directional_metrics(labeled, "reciprocal_only"),
                    "guarded_reciprocal": directional_metrics(labeled, "reciprocal"),
                    "review_categories": dict(sorted(Counter(r["category"] for _, r in records).items())),
                    "forward_input_too_long": sum(r["forward_status"] == "input_too_long" for _, r in records)}

        metrics[name] = {"overall": summarize(rows), "by_language": {
            lang: summarize([(row, r) for row, r in rows if row["language"] == lang])
            for lang in sorted({row["language"] for row, _ in rows})}}
        print(f"Completed {name}: {len(rows)} pairs", file=sys.stderr, flush=True)
    return metrics


def evaluate_attached(directory):
    cases, provenance = load_development(directory)
    docs, gold, skipped = build_pool(cases)
    totals = Counter()
    categories = Counter()
    case_counts = Counter()
    for index, row in enumerate(cases, 1):
        if not gold[row["case_id"]]:
            raise ValueError("Case has no eligible attached passage.")
        case = Counter()
        for part in decompose(row["claim"]):
            for fingerprint in sorted(gold[row["case_id"]]):
                result = compare(part, docs[fingerprint])
                case["pairs"] += 1
                case["rule_directional"] += result["rule_label"] != "insufficient"
                case["one_way_directional"] += result["forward"] in DIRECTIONS
                case["reciprocal_only"] += result["reciprocal_only"] in DIRECTIONS
                case["guarded_reciprocal"] += result["reciprocal"] in DIRECTIONS
                case["forward_input_too_long"] += result["forward_status"] == "input_too_long"
                categories[result["category"]] += 1
        totals.update(case)
        case_counts["cases"] += 1
        for key in ("rule_directional", "one_way_directional", "reciprocal_only", "guarded_reciprocal"):
            case_counts[f"cases_with_{key}"] += case[key] > 0
        if index % 100 == 0:
            print(f"Completed attached answer cases: {index}/{len(cases)}", file=sys.stderr, flush=True)
    return {"development_sha256": provenance["local_artifact_sha256"]["development_diagnostic.jsonl"],
            "excluded_answer_observations": skipped, **dict(case_counts), **dict(totals),
            "review_categories": dict(sorted(categories.items())),
            "scope": "Case-attached QA comparison coverage only; no pair relation labels or accuracy."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--xnli-test", type=Path, required=True)
    p.add_argument("--nan", type=Path, required=True)
    p.add_argument("--indic-mr", type=Path, required=True)
    p.add_argument("--research-dir", type=Path, required=True)
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--acknowledge-noncommercial", action="store_true", required=True)
    args = p.parse_args()
    if args.out.exists():
        p.error("Refusing to overwrite a prior report.")
    try:
        os.environ["EVIDENCE_NLI_MODEL_DIR"] = str(args.base.resolve())
        import torch
        torch.set_num_threads(2)
        groups = external_cases(args.xnli_test, args.nan, args.indic_mr)
        report = {
            "protocol": PROTOCOL, "status": "completed_actual_frozen_model_research",
            "model": REVIEWED_MODEL, "revision": REVIEWED_REVISION, "weights_sha256": REVIEWED_FILES["model.safetensors"],
            "external_selection_sha256": {k: v for k, v in SELECTION_SHA.items() if k != "xnli_calibration"},
            "method": {"forward_gate": {"minimum_top_score": .85, "minimum_margin": .20},
                       "reciprocal": "Same gated direction in reversed order; block typed scope mismatch and opposing directional rule.",
                       "scope_guard": "Manual review hold for explicit negation, numeric or qualifier/time markers without directional rule alignment. Added after initial diagnostic; not a blind policy evaluation.",
                       "trained": False, "new_blind_data": False, "runtime_promotion": False},
            "labeled_diagnostics": evaluate_labeled(groups),
            "attached_answer_diagnostic": evaluate_attached(args.research_dir),
            "limitations": [
                "Previously evaluated public sentence-pair selections and a fictional challenge, not independent OriginX fact-check validation.",
                "Reciprocal gating changes directional coverage, not the underlying model. Asymmetric entailment may be rejected.",
                "Marker hold is a finite heuristic chosen after the initial evaluation. It cannot certify safety; unmarked text may still be wrong.",
                "AVeriTeC attached QA has no pairwise gold labels, so model-only candidate counts cannot be described as correct predictions.",
                "Attached QA research compares all eligible pairs; the interactive UI instead selects at most 12 pairs.",
                "No raw text, case IDs or individual model scores are exported; no experimental adapter is promoted.",
            ],
        }
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (ValueError, TypeError, KeyError, OSError, NliUnavailable) as exc:
        p.exit(2, f"Benchmark stopped: {type(exc).__name__}\n")
    print(f"Recorded aggregate report: {args.out}")


if __name__ == "__main__":
    main()
