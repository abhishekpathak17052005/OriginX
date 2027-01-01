"""Pinned AVeriTeC noncommercial research import and conservative leakage audit.

Local-only raw/derived case data. The checked-in report contains aggregates, not
case texts, URLs, verdicts by case, or individual model predictions.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[2]
REPOSITORY = "https://github.com/MichSchli/AVeriTeC"
REVISION = "7c62d1ec8df3fb560d6efe2b85fa191135636f81"
LICENSE = "CC-BY-NC-4.0"
FILES = {
    "data/train.json": "ae5eda7c42ddf1695ef185a7ba1bc716928f5adf57103e4f78aae5f9afe00f9c",
    "data/dev.json": "499793726b4a5406780928a3d9dedc48d6dd53de778f22437d129cacdb08e300",
    "README.md": "8e1f5bff76c14672de04987fcaa6a0fcecfbb493f4c2b6c8f1c3443d91989fe5",
}
COUNTS = {"train": 3068, "dev": 500}
LABELS = ("Supported", "Refuted", "Not Enough Evidence", "Conflicting Evidence/Cherrypicking")
ANSWER_TYPES = ("Extractive", "Abstractive", "Boolean", "Unanswerable")
PROTOCOL = "originx-averitec-intake-v1"
MIN_SHINGLES = 3
NEAR_THRESHOLD = .8
MAX_BYTES = 20 * 1024 * 1024


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def canonical_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def tokens(text):
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold(), flags=re.UNICODE)


def claim_key(text):
    return " ".join(tokens(text))


def shingles(text):
    words = tokens(text)
    if len(words) < 5:
        return frozenset()
    return frozenset(tuple(words[i:i+3]) for i in range(len(words)-2))


def canonical_url(value):
    """Conservative identity only; never fetches, resolves, or follows the URL."""
    if not isinstance(value, str) or not value.strip() or len(value) > 8192:
        return None
    value = value.strip()
    if any(ch.isspace() or ord(ch) < 32 for ch in value):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme.lower() not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            return None
        host = parts.hostname.lower().rstrip(".")
        if host.startswith("www."):
            host = host[4:]
        if not host:
            return None
        port = parts.port
        if port and port not in (80, 443):
            host = f"{host}:{port}"
        query = sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                       if not k.casefold().startswith("utm_") and k.casefold() not in {"fbclid", "gclid"})
        path = parts.path.rstrip("/") or "/"
        return host + path + ("?" + urlencode(query) if query else "")
    except (ValueError, UnicodeError):
        return None


def checked_url(value):
    return value.strip() if canonical_url(value) else None


def nullable_text(value, maxlen=10000):
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > maxlen:
        raise ValueError("Invalid or oversized text field.")
    return value.strip() or None


def materialize_case(row, split, index):
    if not isinstance(row, dict) or row.get("label") not in LABELS or not isinstance(row.get("questions"), list):
        raise ValueError("Malformed upstream case or unknown verdict.")
    if not isinstance(row.get("claim"), str) or not isinstance(row.get("fact_checking_article"), str):
        raise ValueError("Missing claim/article field.")
    claim = nullable_text(row["claim"], 2000)
    source = checked_url(row["fact_checking_article"])
    questions = []
    for question in row["questions"]:
        if not isinstance(question, dict) or not isinstance(question.get("question"), str) or not isinstance(question.get("answers"), list):
            raise ValueError("Malformed question.")
        answers = []
        for answer in question["answers"]:
            if not isinstance(answer, dict) or answer.get("answer_type") not in ANSWER_TYPES or not isinstance(answer.get("answer"), str):
                raise ValueError("Malformed answer or unknown answer type.")
            answers.append({"answer": nullable_text(answer["answer"]) or "",
                            "answer_type": answer["answer_type"], "source_url": checked_url(answer.get("source_url")),
                            "cached_source_url": checked_url(answer.get("cached_source_url")),
                            "boolean_explanation": nullable_text(answer.get("boolean_explanation"))})
        questions.append({"question": nullable_text(question["question"]) or "", "answers": answers})
    return {"case_id": f"averitec-{split}-{index:04d}", "upstream_split": split,
            "upstream_row_index": index, "upstream_revision": REVISION, "license": LICENSE,
            "claim": claim or "", "claim_date": nullable_text(row.get("claim_date"), 100),
            "location_iso_as_supplied": nullable_text(row.get("location_ISO_code"), 100),
            "original_claim_url": checked_url(row.get("original_claim_url")),
            "cached_original_claim_url": checked_url(row.get("cached_original_claim_url")),
            "fact_checking_article_url": source, "case_verdict": row["label"],
            "questions": questions, "claim_origin": "externally_collected_averitec",
            "label_scope": "whole_case_verdict_not_pairwise_nli"}


def load_upstream(directory):
    for name, expected in FILES.items():
        path = directory / name
        if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_BYTES or sha(path) != expected:
            raise ValueError(f"Missing or different pinned upstream file: {name}")
    if "Creative Commons Attribution-NonCommercial 4.0 International License" not in (directory / "README.md").read_text(encoding="utf-8"):
        raise ValueError("Pinned upstream license notice unavailable.")
    cases = []
    for split, count in COUNTS.items():
        data = json.loads((directory / "data" / (split + ".json")).read_text(encoding="utf-8"))
        if not isinstance(data, list) or len(data) != count:
            raise ValueError("Unexpected upstream split size.")
        cases.extend(materialize_case(row, split, i) for i, row in enumerate(data))
    return cases


def usable_answers(case):
    """Sourced QA observations, not labeled entailment/contradiction passages."""
    for question in case["questions"]:
        if not question["question"]:
            continue
        for answer in question["answers"]:
            if answer["answer"] and answer["answer_type"] != "Unanswerable" and answer["source_url"]:
                yield question, answer


def evidence_keys(case):
    keys = set()
    for _, answer in usable_answers(case):
        for url in (answer["source_url"], answer["cached_source_url"]):
            key = canonical_url(url)
            if key:
                keys.add(key)
    return keys


def audit(cases):
    """Group transitive claim/URL/near-text identity; quarantine train crossing dev."""
    if len({r["case_id"] for r in cases}) != len(cases):
        raise ValueError("Duplicate case IDs.")
    if any(r["upstream_split"] not in COUNTS for r in cases):
        raise ValueError("Unexpected source split.")
    n = len(cases)
    parent = list(range(n))
    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        a, b = root(a), root(b)
        if a != b:
            parent[max(a, b)] = min(a, b)

    identities, identity_hits = {}, Counter()
    trigram_index = defaultdict(list)
    grams = []
    near_edges = 0
    for i, row in enumerate(cases):
        claim = claim_key(row["claim"])
        keys = {("claim", claim)} if claim else set()
        for field in ("original_claim_url", "cached_original_claim_url", "fact_checking_article_url"):
            value = canonical_url(row[field])
            if value:
                keys.add(("source_identity", value))
        for key in sorted(keys):
            if key in identities:
                union(i, identities[key])
                identity_hits[key[0]] += 1
            else:
                identities[key] = i
        current = shingles(row["claim"])
        if len(current) >= MIN_SHINGLES:
            possible = Counter(j for gram in current for j in trigram_index[gram])
            for j, overlap in possible.items():
                if len(grams[j]) >= MIN_SHINGLES and overlap / (len(current) + len(grams[j]) - overlap) >= NEAR_THRESHOLD:
                    union(i, j)
                    near_edges += 1
            for gram in current:
                trigram_index[gram].append(i)
        grams.append(current)

    groups = defaultdict(list)
    for i in range(n):
        groups[root(i)].append(i)
    ev_keys = [evidence_keys(row) for row in cases]
    dev_evidence = set().union(*(ev_keys[i] for i, row in enumerate(cases) if row["upstream_split"] == "dev"))
    grouped_cross = 0
    train_cross_component, train_shared_evidence = set(), set()
    for members in groups.values():
        train = {i for i in members if cases[i]["upstream_split"] == "train"}
        dev = {i for i in members if cases[i]["upstream_split"] == "dev"}
        if train and dev:
            grouped_cross += 1
            train_cross_component.update(train)
        if train and any(ev_keys[i] & dev_evidence for i in train):
            train_shared_evidence.update(train)
    direct_shared_evidence = {i for i, row in enumerate(cases) if row["upstream_split"] == "train" and ev_keys[i] & dev_evidence}
    malformed = {i for i, row in enumerate(cases) if not claim_key(row["claim"]) or not row["fact_checking_article_url"]}
    no_usable = {i for i, keys in enumerate(ev_keys) if not keys}
    # A training component is held if any member lacks usable/source-grounded inputs.
    quality_hold = set()
    for members in groups.values():
        if any(i in malformed or i in no_usable for i in members):
            quality_hold.update(i for i in members if cases[i]["upstream_split"] == "train")
    out = []
    for i, row in enumerate(cases):
        reasons = []
        if i in malformed:
            reasons.append("missing_claim_or_factcheck_url")
        if i in no_usable:
            reasons.append("no_usable_sourced_qa")
        if row["upstream_split"] == "train":
            if i in train_cross_component:
                reasons.append("claim_or_source_component_overlaps_dev")
            if i in train_shared_evidence:
                reasons.append("component_shares_evidence_url_with_dev")
            if i in quality_hold:
                reasons.append("component_contains_unusable_case")
            target = "quarantine" if reasons else "train_candidate"
        else:
            target = "quarantine" if reasons else "development_diagnostic"
        member_ids = sorted(cases[j]["case_id"] for j in groups[root(i)])
        out.append({**row, "case_group_id": "group-" + digest(member_ids)[:16],
                    "research_partition": target, "quarantine_reasons": reasons})
    return out, {"identity_reuse_links": dict(identity_hits), "near_duplicate_edges": near_edges,
                 "identity_components": len(groups), "cross_split_identity_components": grouped_cross,
                 "train_cases_in_cross_split_components": len(train_cross_component),
                 "train_cases_directly_sharing_dev_evidence_url": len(direct_shared_evidence),
                 "train_cases_held_for_component_shared_evidence": len(train_shared_evidence),
                 "cases_missing_claim_or_factcheck_url": len(malformed),
                 "cases_without_usable_sourced_qa": len(no_usable),
                 "near_duplicate_method": "NFKC casefold word trigrams, Jaccard >= 0.8, minimum 3 distinct trigrams",
                 "url_method": "HTTP(S) URL identity, strip fragments/tracking, unify www/scheme, preserve path and remaining query"}


def stats(rows):
    answers = [a for r in rows for q in r["questions"] for a in q["answers"]]
    return {"cases": len(rows), "questions": sum(len(r["questions"]) for r in rows),
            "qa_answers": len(answers), "usable_sourced_qa_answers": sum(sum(1 for _ in usable_answers(r)) for r in rows),
            "qa_answers_with_valid_source_url": sum(bool(a["source_url"]) for a in answers),
            "case_verdict_counts": {label: sum(r["case_verdict"] == label for r in rows) for label in LABELS},
            "original_claim_url_count": sum(bool(r["original_claim_url"]) for r in rows),
            "fact_check_article_url_count": sum(bool(r["fact_checking_article_url"]) for r in rows),
            "location_IN_as_supplied": sum(r["location_iso_as_supplied"] == "IN" for r in rows),
            "groups": len({r["case_group_id"] for r in rows})}


def build_report(cases, audit_report, artifact_hashes):
    return {
        "protocol": PROTOCOL, "status": "real_upstream_train_and_dev_import_completed",
        "dataset": {"id": "AVeriTeC", "repository": REPOSITORY, "revision": REVISION,
                    "license": LICENSE, "license_url": "https://creativecommons.org/licenses/by-nc/4.0/",
                    "source_paper": "https://openreview.net/forum?id=fKzSz0oyaI",
                    "source_sha256": FILES, "use_scope": "noncommercial research only; no runtime promotion or raw republication"},
        "input": stats(cases),
        "upstream_splits": {split: stats([r for r in cases if r["upstream_split"] == split]) for split in COUNTS},
        "research_partitions": {split: stats([r for r in cases if r["research_partition"] == split])
                                for split in ("train_candidate", "development_diagnostic", "quarantine")},
        "quarantine_by_reason": dict(sorted(Counter(reason for r in cases for reason in r["quarantine_reasons"]).items())),
        "leakage_audit": audit_report, "local_artifact_sha256": artifact_hashes,
        "limitations": ["Public upstream development is a diagnostic, not a fresh blind test.",
                        "Case verdicts cannot be used as gold NLI labels for individual QA answers.",
                        "Heuristic identity clustering misses paraphrases, translations, shared events and URL aliases.",
                        "External source URLs are syntax-checked, not fetched or verified live.",
                        "No independent OriginX human labels added; no model trained or evaluated by this importer.",
                        "India is publisher-supplied location metadata, not an Indian-language dataset."],
        "raw_case_text_published": False, "production_model_changed": False,
    }


def ensure_isolated(cases):
    train = [r for r in cases if r["research_partition"] == "train_candidate"]
    dev = [r for r in cases if r["upstream_split"] == "dev"]
    train_groups = {r["case_group_id"] for r in train}
    dev_groups = {r["case_group_id"] for r in dev}
    train_evidence = set().union(*(evidence_keys(r) for r in train))
    dev_evidence = set().union(*(evidence_keys(r) for r in dev))
    if train_groups & dev_groups or train_evidence & dev_evidence:
        raise ValueError("Leakage audit failed closed.")


def import_corpus(source, output):
    target = output.resolve()
    if target == ROOT or (target.is_relative_to(ROOT) and not target.is_relative_to(ROOT / "research_work")):
        raise ValueError("In-repository raw output must be under Git-ignored research_work/.")
    if output.exists():
        raise ValueError("Use a new output directory; never overwrite research files.")
    cases, details = audit(load_upstream(source))
    ensure_isolated(cases)
    output.mkdir(parents=True, mode=0o700)
    hashes = {}
    for part in ("train_candidate", "development_diagnostic", "quarantine"):
        file = output / (part + ".jsonl")
        file.write_bytes(b"".join(canonical_bytes(r) + b"\n" for r in cases if r["research_partition"] == part))
        hashes[file.name] = sha(file)
    report = build_report(cases, details, hashes)
    (output / "import_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--upstream", type=Path, required=True, help="Checkout at the pinned AVeriTeC revision.")
    p.add_argument("--out", type=Path, required=True, help="New private research directory (use research_work/).")
    p.add_argument("--acknowledge-noncommercial", action="store_true", required=True,
                   help="Confirm noncommercial research use; do not publish raw files or promote the data into a live product.")
    args = p.parse_args()
    try:
        report = import_corpus(args.upstream, args.out)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        p.exit(2, f"Import stopped: {exc}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
