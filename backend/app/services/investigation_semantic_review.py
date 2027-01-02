"""Explicit local semantic second opinion; never changes rule findings or search plans."""
from __future__ import annotations

from collections import Counter
import math
import re
import unicodedata
from typing import Any

from app.services.contextual_reasoning import contextual_pair
from app.services.investigation_agent import MAX_PASSAGES, _fingerprint, decompose, valid_text
from app.services.local_nli import LABELS, REVIEWED_MODEL, REVIEWED_REVISION, NliUnavailable, score_pairs

MAX_REVIEW_PAIRS = 12
DIRECTIONS = {"entailment": "support_candidate", "contradiction": "contradiction_candidate"}
LIMITATIONS = [
    "Local frozen MiniLM scores are uncalibrated text-relation hypotheses, not factual claims, source authenticity, or proof of independent evidence.",
    "Reciprocal agreement is a conservative review filter: valid entailment can be asymmetric, and models can confidently agree on wrong relations.",
    "Typed scope mismatch, rule/model disagreement, and explicit negation, quantity or qualifier markers without rule alignment are flagged for manual review; neither system overrides the other.",
    "Selection is bounded and deterministic; unselected pairs are unreviewed, not neutral. Lexical overlap may miss cross-language matches.",
    "No experimental adapter, remote model, URLs, database writes or automatic verdict changes are used.",
]


def terms(text):
    # Unicode combining marks are retained for Devanagari and other scripts.
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return set("".join(c if c.isalnum() or unicodedata.category(c).startswith("M") else " " for c in normalized).split())


# Deliberately finite marker inventory. A marker is a caution, not a parsed
# negation/number/scope relation; absence does not establish safety.
_NEGATION = set("no not never none neither nor nobody nothing without cannot hardly नहीं नही नहि न ना नाही नका नव्हता नव्हती नव्हते नसेल नसणार नसून".split())
_QUALIFIERS = set("all every only some any most least more less fewer before after yesterday tomorrow today currently may might could would allegedly reportedly approximately about around until unless except always usually सभी केवल सिर्फ कुछ पहले बाद आज कल लगभग शक्य सर्व फक्त काही आधी नंतर उद्या काल सुमारे".split())


def scope_markers(claim: str, passage: str) -> list[str]:
    combined = unicodedata.normalize("NFKC", f"{claim} {passage}").casefold().replace("’", "'")
    words = terms(combined)
    return [kind for kind, present in (
        ("explicit_negation_marker", bool(words & _NEGATION or re.search(r"n['’]t\b", combined))),
        ("numeric_marker", any(c.isdecimal() for c in combined)),
        ("qualifier_or_time_marker", bool(words & _QUALIFIERS)),
    ) if present]


def plan_pairs(claim: str, passages: list[str]):
    if not isinstance(claim, str) or len(claim) > 2000:
        raise ValueError("Claim exceeds review input limit.")
    parts = decompose(claim)
    if not 1 <= len(passages) <= MAX_PASSAGES or any(not valid_text(p) or not p.strip() or len(p) > 2000 for p in passages):
        raise ValueError("Supply 1–28 nonempty passages of at most 2,000 characters.")
    if len({_fingerprint(p) for p in passages}) != len(passages):
        raise ValueError("Evidence register must contain unique normalized passages.")
    passage_terms = [terms(p) for p in passages]
    queues = []
    for i, part in enumerate(parts, 1):
        claim_terms = terms(part)
        queue = []
        for j, passage in enumerate(passages, 1):
            rule = contextual_pair(part, passage)
            overlap = len(claim_terms & passage_terms[j - 1])
            queue.append({"part_id": f"C{i}", "evidence_id": f"E{j}", "claim": part, "passage": passage,
                          "rule": rule, "overlap": overlap, "index": j})
        # Preserve rule-directional comparisons as review controls; then overlap and evidence order.
        queue.sort(key=lambda item: (item["rule"]["label"] == "insufficient", -item["overlap"], item["index"]))
        queues.append(queue)
    planned = []
    for offset in range(len(passages)):
        for queue in queues:
            planned.append(queue[offset])
            if len(planned) == MAX_REVIEW_PAIRS:
                return planned, len(parts) * len(passages)
    return planned, len(parts) * len(passages)


def validate_model_row(row: Any) -> dict:
    if not isinstance(row, dict):
        raise ValueError("Invalid model response.")
    status, prediction, scores = row.get("status"), row.get("prediction"), row.get("scores")
    if status == "input_too_long" and prediction is None and scores is None:
        return {"status": status, "prediction": None, "scores": None}
    if status not in {"scored", "abstained"} or not isinstance(scores, dict) or set(scores) != set(LABELS):
        raise ValueError("Invalid model response.")
    if any(type(v) not in {int, float} or not math.isfinite(v) or not 0 <= v <= 1 for v in scores.values()) or abs(sum(scores.values()) - 1) > 0.00001:
        raise ValueError("Invalid model scores.")
    order = sorted(LABELS, key=lambda label: scores[label], reverse=True)
    gated = order[0] if scores[order[0]] >= .85 and scores[order[0]] - scores[order[1]] >= .20 else None
    if gated != prediction or status != ("scored" if gated else "abstained"):
        raise ValueError("Inconsistent model gate.")
    return {"status": status, "prediction": prediction, "scores": scores}


def classify_review(rule: dict, forward: dict, reverse: dict | None, markers: list[str] | None = None) -> tuple[str, str | None]:
    """Review category and reciprocal direction if guard allows; no verdict."""
    prediction = forward["prediction"]
    direction = DIRECTIONS.get(prediction)
    if not direction:
        if forward["status"] == "input_too_long":
            return "input_too_long", None
        return ("model_neutral" if prediction == "neutral" else "model_abstained"), None
    if rule.get("rule") == "context_scope_mismatch":
        return "scope_mismatch_review", None
    rule_direction = rule["label"] if rule["label"] in DIRECTIONS.values() else None
    if rule_direction and rule_direction != direction:
        return "rule_model_disagreement", None
    if not rule_direction and markers:
        return "scope_sensitive_model_review", None
    reciprocal = reverse is not None and reverse["prediction"] == prediction
    if reciprocal:
        return ("reciprocal_rule_agreement" if rule_direction else "reciprocal_model_only_review"), prediction
    return ("one_way_rule_agreement" if rule_direction else "one_way_model_only_review"), None


def _model_rows(claim: str, passages: list[str]) -> list[dict]:
    result = score_pairs(claim, passages, require_frozen=True)
    if not isinstance(result, dict) or result.get("status") != "scored" or result.get("model") != REVIEWED_MODEL or result.get("revision") != REVIEWED_REVISION or not isinstance(result.get("rows"), list) or len(result["rows"]) != len(passages):
        raise ValueError("Unexpected frozen-model response.")
    return [validate_model_row(row) for row in result["rows"]]


def review_investigation(claim: str, passages: list[str]) -> dict:
    planned, total = plan_pairs(claim, passages)
    base = {
        "version": "investigation-semantic-review-v1", "total_pairs": total, "selected_pairs": len(planned),
        "unselected_pairs": total - len(planned), "max_review_pairs": MAX_REVIEW_PAIRS,
        "model": REVIEWED_MODEL, "revision": REVIEWED_REVISION, "rows": [], "counts": {},
        "limitations": LIMITATIONS,
    }
    # Batch forward comparisons by the same hypothesis; reverse only gated directional rows.
    grouped = {}
    for pair in planned:
        grouped.setdefault(pair["part_id"], []).append(pair)
    forward_results = {}
    try:
        for group in grouped.values():
            rows = _model_rows(group[0]["claim"], [p["passage"] for p in group])
            for p, row in zip(group, rows):
                forward_results[(p["part_id"], p["evidence_id"])] = row
        rows = []
        for p in planned:
            forward = forward_results[(p["part_id"], p["evidence_id"])]
            reverse = _model_rows(p["passage"], [p["claim"]])[0] if forward["prediction"] in DIRECTIONS else None
            markers = scope_markers(p["claim"], p["passage"])
            category, reciprocal = classify_review(p["rule"], forward, reverse, markers)
            rows.append({"part_id": p["part_id"], "evidence_id": p["evidence_id"], "rule_label": p["rule"]["label"],
                         "rule": p["rule"]["rule"], "forward": forward, "reverse": reverse,
                         "review_category": category, "reciprocal_direction": reciprocal, "scope_markers": markers})
    except (NliUnavailable, ValueError, TypeError, KeyError, OSError):
        # Fail atomically; don't let a partial model batch appear complete or change offline evidence.
        return {**base, "status": "unavailable", "completed_pairs": 0,
                "message": "Pinned local model unavailable, busy, invalid, or failed. Original investigation unchanged."}
    counts = Counter(r["review_category"] for r in rows)
    return {**base, "status": "completed", "completed_pairs": len(rows), "rows": rows, "counts": dict(counts),
            "directional_forward": sum(r["forward"]["prediction"] in DIRECTIONS for r in rows),
            "reciprocal_review_leads": sum(r["reciprocal_direction"] is not None for r in rows),
            "reverse_comparisons": sum(r["reverse"] is not None for r in rows)}
