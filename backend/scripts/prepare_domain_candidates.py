"""Prepare noncommercial public-source annotation candidates and known exposure.

The pilot is deliberately NOT a release-corpus schema, and is never gold NLI.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path

import import_averitec as upstream
from audit_release_corpus import exposure_record, normalized, private_path, sha, write_new, MAX_EXPOSURE, public_exposure_complete


PROTOCOL = "originx-domain-source-pilot-v1"


def write_jsonl(path, rows):
    path = private_path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as file:
        for row in rows:
            file.write(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")


def urls(*values):
    distinct = {}
    for value in values:
        key = upstream.canonical_url(value)
        if key:
            distinct.setdefault(key, value)
    return list(distinct.values())[:6]


def exposure_inventory(cases):
    rows, skipped = [], Counter()
    for case in cases:
        claim = case["claim"]
        sources = urls(case["original_claim_url"], case["cached_original_claim_url"], case["fact_checking_article_url"])
        if not normalized(claim) or len(claim) > 2000:
            skipped["invalid_claim"] += 1
            continue
        common = {"event_id": case["case_group_id"], "language": "en", "hypothesis": claim}
        # Claim-only record ensures claims without a usable answer still block
        # known exact-text/URL reuse. This is an exposure marker, not an NLI pair.
        if sources:
            key = case["case_id"] + "-claim"
            rows.append(exposure_record({**common, "id": key, "family_id": key,
                                         "premise": claim, "source_urls": sources}))
        else:
            skipped["claim_without_url"] += 1
        # Include all upstream sourced answer types, including quarantined/dev.
        for i, (_, answer) in enumerate(upstream.usable_answers(case)):
            answer_text = answer["answer"]
            if not normalized(answer_text) or len(answer_text) > 2000:
                skipped["answer_outside_bounds"] += 1
                continue
            source_urls = urls(answer["source_url"], answer["cached_source_url"], *sources)
            if not source_urls:
                skipped["answer_without_url"] += 1
                continue
            key = case["case_id"] + f"-qa-{i}"
            rows.append(exposure_record({**common, "id": key, "family_id": key,
                                         "premise": answer_text, "source_urls": source_urls}))
    if len(rows) > MAX_EXPOSURE:
        raise ValueError("Exposure inventory exceeds release audit capacity.")
    return rows, dict(skipped)


def candidates(cases):
    """One bounded extractive QA observation per audited train identity group.

    Source URLs are recorded as supplied, not visited. No case verdict is copied.
    Aim for variety instead of treating case verdicts as relation quotas.
    """
    selected, used_groups, used_claims, used_pairs = [], set(), set(), set()
    seen_sources = set()
    ordered = sorted(cases, key=lambda r: (r["location_iso_as_supplied"] != "IN",
                                            upstream.digest(r["case_id"])))
    for case in ordered:
        claim = case["claim"]
        group = case["case_group_id"]
        claim_key = normalized(claim)
        claim_url = upstream.canonical_url(case["original_claim_url"])
        if (case["research_partition"] != "train_candidate" or group in used_groups or
                claim_key in used_claims or not claim_key or len(claim) > 2000 or not claim_url or
                not case["claim_date"]):
            continue
        # Use extractive upstream answers only. An extractive tag is not a
        # guarantee of faithful/full quotation or source-level reuse rights.
        for i, (question, answer) in enumerate(upstream.usable_answers(case)):
            premise = answer["answer"]
            pair = (claim_key, normalized(premise))
            source_key = upstream.canonical_url(answer["source_url"])
            keys = {claim_url, source_key}
            if (answer["answer_type"] != "Extractive" or not 80 <= len(premise) <= 1600 or
                    not normalized(premise) or pair in used_pairs or keys & seen_sources):
                continue
            record_id = case["case_id"] + f"-qa-{i}"
            selected.append({
                "id": record_id, "source_case_id": case["case_id"], "identity_group": group,
                "language": "en", "claim": claim, "candidate_passage": premise,
                "upstream_question": question["question"], "claim_date_as_supplied": case["claim_date"],
                "location_as_supplied": case["location_iso_as_supplied"],
                "original_claim_url": case["original_claim_url"], "evidence_url": answer["source_url"],
                "fact_check_article_url": case["fact_checking_article_url"],
                "source_revision": upstream.REVISION, "dataset_license": upstream.LICENSE,
                "source_rights_status": "not_independently_checked",
                "source_fidelity_status": "not_independently_checked",
                "pair_relation": None, "review_status": "unreviewed_public_research_only",
                "eligible_for_private_release": False,
            })
            used_pairs.add(pair); used_claims.add(claim_key); used_groups.add(group); seen_sources.update(keys)
            break
    return selected


def prepare(source, target):
    target = private_path(target)
    if target.exists():
        raise ValueError("New output directory required.")
    audited, _ = upstream.audit(upstream.load_upstream(source))
    upstream.ensure_isolated(audited)
    pilot = candidates(audited)
    exposure, skipped = exposure_inventory(audited)
    if not pilot or not public_exposure_complete(exposure):
        raise ValueError("Public exposure inventory differs from the pinned Phase 21 result.")
    target.mkdir(parents=True, mode=0o700)
    write_jsonl(target / "public_pilot.jsonl", pilot)
    write_jsonl(target / "averitec_known_exposure.jsonl", exposure)
    report = {
        "protocol": PROTOCOL, "status": "public_annotation_pilot_prepared_not_private_holdout",
        "upstream": {"dataset": "AVeriTeC", "repository": upstream.REPOSITORY,
                     "revision": upstream.REVISION, "license": upstream.LICENSE, "cases": len(audited)},
        "pilot": {"candidate_rows": len(pilot), "language_counts": {"en": len(pilot), "hi": 0, "mr": 0},
                  "identity_groups": len({r["identity_group"] for r in pilot}),
                  "india_location_as_supplied": sum(r["location_as_supplied"] == "IN" for r in pilot),
                  "upstream_extractive_answers": len(pilot), "human_reviewed": 0, "gold_pair_labels": 0,
                  "live_sources_verified": 0, "eligible_for_private_release": 0},
        "exposure": {"rows": len(exposure), "claim_markers": sum(r["id"].endswith("-claim") for r in exposure),
                     "qa_rows": sum(not r["id"].endswith("-claim") for r in exposure),
                     "skipped_by_reason": skipped},
        "private_release": {"reviewed_rows": 0, "minimum_rows": 1170, "status": "blocked_no_fresh_private_corpus"},
        "artifact_sha256": {name: sha(target / name) for name in ("public_pilot.jsonl", "averitec_known_exposure.jsonl")},
        "limitations": [
            "Public, previously imported noncommercial research data; not blind and never a private release holdout.",
            "Source URLs, dates and extractive tags are upstream metadata, not independent source verification or third-party rights clearance.",
            "English claim/passage candidates; India location metadata does not establish Hindi or Marathi language.",
            "No upstream case verdict copied into a pair label; no OriginX reviewer judgments fabricated.",
            "Exposure inventory is bounded to known upstream claims and usable sourced answers, not complete pretraining exposure.",
        ],
        "production_model_changed": False,
    }
    write_new(target / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--acknowledge-noncommercial", action="store_true", required=True)
    args = parser.parse_args()
    try:
        report = prepare(args.upstream, args.out)
        print(json.dumps({"status": report["status"], "pilot": report["pilot"], "exposure": report["exposure"]}))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(2, f"Preparation stopped: {type(exc).__name__}; {exc}\n")


if __name__ == "__main__":
    main()
