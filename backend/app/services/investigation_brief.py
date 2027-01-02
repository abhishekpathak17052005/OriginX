"""One bounded, offline investigation over the same evidence collection.

Discovery prioritizes; it never suppresses the full-collection scope audit.
Canonical E IDs are assigned by the input-order quality registry.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from app.services.adaptive_discovery import discover
from app.services.evidence_context import review_context
from app.services.evidence_quality import review_quality
from app.services.investigation_agent import clean_url, valid_text

VERSION = "investigation-brief-v1"
LIMITATIONS = [
    "No external retrieval, AI model, authentication of sources, database storage or factual verdict.",
    "Discovery ranks only the supplied local collection; unprioritized records still enter the full scope audit.",
    "Normalized copies are grouped by text, not by proven common origin. Only the first exact wording in each group is audited; all original observations are retained.",
    "Passage relations are bounded wording rules. Even reciprocal conflicts need full context, original records and independent human verification.",
    "Lexical coverage describes matched claim terms, not accuracy or trust. Publication dates and publisher labels are supplied metadata.",
    "The report SHA-256 checks canonical JSON content, not authorship, trusted timestamps or source authenticity.",
]
DEMO_CLAIM = (
    "The road will be closed for 2 hours tomorrow for maintenance.; "
    "The duration of the training is 150 minutes.; "
    "Library doors will be closed for 24 hours tomorrow for maintenance."
)


def fictional_fixture() -> tuple[str, list[dict], list[str]]:
    rows = [
        ("seed", "Fictional city bulletin", "The road will be closed for 2 hours tomorrow for maintenance."),
        ("candidate", "Fictional repost", "The road will be closed for 2 hours tomorrow for maintenance."),
        ("candidate", "Fictional revised transit notice", "The road will be closed for 3 hours tomorrow for maintenance."),
        ("candidate", "Fictional training schedule", "The training lasts 2 hours and 30 minutes."),
        ("candidate", "Fictional library newsletter", "Library doors were painted blue."),
        ("candidate", "Fictional gardening club", "Orchids bloom in spring."),
    ]
    return DEMO_CLAIM, [
        {"role": role, "publisher": publisher, "passage": passage,
         "url": "", "published_on": ""} for role, publisher, passage in rows
    ], ["road", "training", "Library doors"]


def report_digest(report: dict) -> str:
    # Defined wire format: sorted keys, compact JSON, UTF-8, unescaped Unicode.
    payload = {k: v for k, v in report.items() if k != "report_sha256"}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


async def build_brief(mode: str, claim: str = "", records: list[dict] | None = None,
                      anchors: list[str] | None = None) -> dict[str, Any]:
    if mode == "demo":
        if claim or records or anchors:
            raise ValueError("The fictional brief accepts only its fixed fixture.")
        claim, records, anchors = fictional_fixture()
    elif mode != "submitted":
        raise ValueError("Only fictional or submitted offline investigations are supported.")
    records, anchors = records or [], anchors or []
    if not 1 <= len(records) <= 12:
        raise ValueError("Supply 1–12 source records.")
    if any(r.get("role") not in {"seed", "candidate"} for r in records):
        raise ValueError("Every record must be a seed or a candidate.")
    # Reject invalid metadata rather than silently changing the original snapshot.
    if any(r.get("url") and clean_url(r["url"]) is None for r in records):
        raise ValueError("Source URLs must be valid HTTP(S) metadata, without credentials or unusual ports.")
    if not valid_text(claim):
        raise ValueError("Invalid claim text.")
    quality = review_quality(claim, records, anchors)
    registry = quality["records"]
    by_digest = {r["normalized_sha256"]: r["id"] for r in registry}
    for r in registry:
        for obs in r["observations"]:
            original = records[obs["record_number"] - 1]
            obs["role"] = original["role"]
            obs["submitted_url"] = original.get("url", "") or None
            obs["exact_sha256"] = hashlib.sha256(obs["exact_text"].encode("utf-8")).hexdigest()
    seeds = [r["passage"] for r in records if r["role"] == "seed"]
    pool = [r["passage"] for r in records if r["role"] == "candidate"]
    discovery = await discover("local" if pool else "plan", claim, seeds, pool)
    remap = {r["id"]: by_digest[r["normalized_sha256"]] for r in discovery["evidence"]}
    prioritized = {remap[r["id"]]: r for r in discovery["evidence"]}
    for record in registry:
        selected = prioritized.get(record["id"])
        record["priority"] = ("seed" if selected and selected["origin"] == "submitted_seed"
                              else "discovered" if selected else "not_prioritized")
        record["discovery_step"] = selected["query_id"] if selected else None
    trace = [{**step, "evidence_ids": [remap[e] for e in step["evidence_ids"]]}
             for step in discovery["trace"]]
    # Rank the exact same representative texts as the full scope audit.
    context = review_context(claim, [{"passage": r["passage"]} for r in registry])
    findings = []
    for audit, ranked, search in zip(quality["parts"], context["parts"], discovery["parts"], strict=True):
        ranked_by_id = {row["evidence_id"]: row for row in ranked["rows"]}
        rows = [{**row, "relevance_rank": ranked_by_id[row["evidence_id"]]["answer_rank"],
                 "matched_spans": ranked_by_id[row["evidence_id"]]["answer_spans"]}
                for row in audit["rows"]]
        support = [r["evidence_id"] for r in rows if r["relation"]["label"] == "support_candidate"]
        challenge = [r["evidence_id"] for r in rows if r["relation"]["label"] == "contradiction_candidate"]
        state = ("conflicting_candidates" if support and challenge
                 else "support_candidates_only" if support else "contradiction_candidates_only" if challenge
                 else "insufficient")
        action = {
            "conflicting_candidates": "Compare the original dated records and resolve the conflicting scope.",
            "support_candidates_only": "Seek independent original evidence and possible corrections.",
            "contradiction_candidates_only": "Seek the original claim and check whether the records describe the same event.",
            "insufficient": "Find a complete source passage that addresses this claim in the same context.",
        }[state]
        findings.append({
            "id": audit["id"], "claim": audit["claim"], "state": state,
            "support_ids": support, "challenge_ids": challenge,
            "insufficient_count": len(rows) - len(support) - len(challenge),
            "discovery_initial": search["initial"], "discovery_final": search["final"],
            "discovery_question": search["next_question"], "next_action": action,
            "rows": rows, "opposing_candidates": audit["opposing_candidates"],
        })
    report = {
        "version": VERSION, "mode": mode, "claim": claim, "anchors": anchors,
        "method_versions": {"discovery": discovery["version"], "context": context["version"], "quality": quality["version"]},
        "coverage": {"input_records": len(records), "unique_passages": len(registry),
                     "normalized_copies": len(records) - len(registry),
                     "prioritized_passages": len(prioritized),
                     "audited_pairs": len(registry) * len(findings),
                     "conflicting_parts": sum(p["state"] == "conflicting_candidates" for p in findings),
                     "insufficient_parts": sum(p["state"] == "insufficient" for p in findings)},
        "records": registry, "parts": findings, "discovery_trace": trace,
        "discovery_stop_reason": discovery["stop_reason"],
        "limitations": LIMITATIONS,
    }
    return {**report, "report_sha256": report_digest(report)}
