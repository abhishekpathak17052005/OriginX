"""Materialize and validate the OriginX source-grounded claim/evidence dataset.

No external downloads, translation services or inference are used. All claims,
translations, evidence paraphrases and rationales are explicitly authored in
the two TSV files. JSONL is model-ready; only premise/hypothesis are features.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "datasets" / "originx_claim_evidence_v1"
VERSION = "originx-claim-evidence-v1.0.0"
LANGS = ("en", "hi", "mr")
LABELS = ("entailment", "contradiction", "neutral")
SPLITS = ("train", "validation", "test")
DOMAINS = ("space", "heritage_civic", "environment")
SOURCE_FIELDS = ("group_id", "domain", "split", "publisher", "title", "source_url", "secondary_url",
                 "evidence_en", "evidence_hi", "evidence_mr")
FAMILY_FIELDS = ("group_id", "variant_id", "label", "case_type", "claim_en", "claim_hi", "claim_mr", "rationale")
TYPE_LABELS = {
    "direct_support": "entailment", "paraphrase": "entailment", "event_order": None,
    "compare_values": "entailment", "entity_match": "entailment", "unit_conversion": "entailment",
    "date_conflation": "contradiction", "date_swap": "contradiction", "number_change": "contradiction",
    "scope_shift": "contradiction", "negation": "contradiction", "unit_scope": "contradiction",
    "entity_swap": "contradiction", "location_swap": "contradiction", "quantity_conflation": "contradiction",
    "frequency_change": "contradiction", "unsupported_duration": "neutral", "unsupported_quantity": "neutral",
    "unsupported_outcome": "neutral", "unsupported_detail": "neutral",
}


def read_tsv(path: Path, fields: tuple[str, ...], optional: tuple[str, ...] = ()) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file, delimiter="\t")
        if tuple(reader.fieldnames or ()) != fields:
            raise ValueError(f"Unexpected header: {path.name}")
        rows = []
        for index, row in enumerate(reader, start=2):
            if None in row or any(v is None or (not v.strip() and k not in optional) for k, v in row.items()):
                raise ValueError(f"Missing or extra field: {path.name}:{index}")
            if any(v != v.strip() or any(unicodedata.category(c) == "Cc" for c in v) for v in row.values()):
                raise ValueError(f"Unexpected whitespace/control character: {path.name}:{index}")
            rows.append(row)
        return rows


def normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def validate_text(value: str, lang: str) -> None:
    if not 10 <= len(value) <= 2000:
        raise ValueError(f"Invalid {lang} text length.")
    if lang in {"hi", "mr"} and not any("\u0904" <= ch <= "\u0939" for ch in value):
        raise ValueError(f"Expected Devanagari text in {lang}.")
    if lang == "en" and not re.search(r"[A-Za-z]", value):
        raise ValueError("Expected English text.")
    # Script checks only; this is not a translation or linguistic quality assessment.


def valid_source_url(value: str) -> None:
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or not parts.path:
        raise ValueError(f"Invalid HTTPS source citation: {value}")


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build(directory: Path = DATA) -> tuple[dict[str, bytes], dict]:
    sources = read_tsv(directory / "sources.tsv", SOURCE_FIELDS, optional=("secondary_url",))
    families = read_tsv(directory / "claim_families.tsv", FAMILY_FIELDS)
    by_group: dict[str, dict] = {}
    urls: set[str] = set()
    source_distribution = Counter()
    split_texts: dict[str, dict[tuple[str, str], str]] = {"premise": {}, "hypothesis": {}}
    for row in sources:
        group, domain, split = row["group_id"], row["domain"], row["split"]
        if not re.fullmatch(r"[a-z][a-z0-9_]{2,40}", group) or group in by_group:
            raise ValueError(f"Invalid/duplicate source group {group}")
        if domain not in DOMAINS or split not in SPLITS:
            raise ValueError(f"Unexpected domain/split: {group}")
        by_group[group] = row
        source_distribution[domain, split] += 1
        for url in (row["source_url"], row["secondary_url"]):
            if url:
                valid_source_url(url)
                if url in urls:
                    raise ValueError("Source URL reused across groups.")
                urls.add(url)
        for lang in LANGS:
            value = row[f"evidence_{lang}"]
            validate_text(value, lang)
            key = (lang, normalized(value))
            if key in split_texts["premise"]:
                raise ValueError("Evidence text repeated across source groups.")
            split_texts["premise"][key] = split
    if len(by_group) != 18 or any(source_distribution[domain, split] != (4 if split == "train" else 1) for domain in DOMAINS for split in SPLITS):
        raise ValueError("Required release composition: 18 groups, four train and one validation/test group per domain.")

    source_families = defaultdict(list)
    seen_families = set()
    for row in families:
        group, variant, label, case_type = (row[k] for k in ("group_id", "variant_id", "label", "case_type"))
        if group not in by_group or not re.fullmatch(r"0[1-6]", variant) or (group, variant) in seen_families:
            raise ValueError("Unknown source or duplicate/invalid variant ID.")
        seen_families.add((group, variant))
        if label not in LABELS or case_type not in TYPE_LABELS or (
            TYPE_LABELS[case_type] is not None and TYPE_LABELS[case_type] != label
        ) or (case_type == "event_order" and label == "neutral"):
            raise ValueError(f"Inconsistent case type/label: {group}/{variant}.")
        if not 10 <= len(row["rationale"]) <= 500:
            raise ValueError("Invalid author rationale.")
        source_families[group].append(row)

    split_rows: dict[str, list[dict]] = {k: [] for k in SPLITS}
    seen_claim: set[tuple[str, str]] = set()
    seen_pair: set[tuple[str, str, str]] = set()
    for group, source in by_group.items():
        split = source["split"]
        group_families = sorted(source_families[group], key=lambda row: row["variant_id"])
        if len(group_families) != 6 or Counter(row["label"] for row in group_families) != {label: 2 for label in LABELS}:
            raise ValueError(f"Expected two variants of each label in {group}.")
        for row in group_families:
            family_id = f"{group}-{row['variant_id']}"
            for lang in LANGS:
                premise, hypothesis = source[f"evidence_{lang}"], row[f"claim_{lang}"]
                validate_text(hypothesis, lang)
                claim_key = (lang, normalized(hypothesis))
                pair_key = (lang, normalized(premise), normalized(hypothesis))
                if claim_key in seen_claim or pair_key in seen_pair:
                    raise ValueError(f"Duplicate claim or pair: {family_id}-{lang}")
                seen_claim.add(claim_key)
                seen_pair.add(pair_key)
                split_texts["hypothesis"][claim_key] = split
                # Rationale and case type remain in the authoring catalog, not input text.
                split_rows[split].append({
                    "id": f"{family_id}-{lang}", "group_id": group, "family_id": family_id,
                    "language": lang, "premise": premise, "hypothesis": hypothesis, "label": row["label"],
                    "source": source["source_url"], "split": split,
                    "claim_origin": "constructed_not_observed", "annotation_status": "author_labeled_pending_independent_review",
                })

    # Check exact text overlap across premise/hypothesis roles as well as grouping.
    for key in split_texts["premise"].keys() & split_texts["hypothesis"].keys():
        if split_texts["premise"][key] != split_texts["hypothesis"][key]:
            raise ValueError("Exact text overlaps across train/validation/test roles.")
    files = {f"{split}.jsonl": ("".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
                                      for row in rows)).encode("utf-8")
             for split, rows in split_rows.items()}
    stats = {}
    for split, rows in split_rows.items():
        groups = {row["group_id"] for row in rows}
        stats[split] = {
            "rows": len(rows), "source_groups": len(groups),
            "claim_families": len({row["family_id"] for row in rows}),
            "language": dict(sorted(Counter(row["language"] for row in rows).items())),
            "label": dict(sorted(Counter(row["label"] for row in rows).items())),
            "domain": dict(sorted(Counter(by_group[row["group_id"]]["domain"] for row in rows).items())),
            "groups": sorted(groups),
        }
        cell_counts = Counter((row["language"], row["label"]) for row in rows)
        if any(cell_counts[lang, label] != len(groups) * 2 for lang in LANGS for label in LABELS):
            raise ValueError(f"Unbalanced language/label cells in {split}.")
    groups_all = [set(stats[split]["groups"]) for split in SPLITS]
    if any(groups_all[i] & groups_all[j] for i in range(3) for j in range(i + 1, 3)):
        raise ValueError("Source group leakage across splits.")
    manifest = {
        "version": VERSION, "release_date": "2027-01-01",
        "scope": "Source-grounded, authored claim/evidence pairs; not a corpus of circulating misinformation or independently annotated fact checks.",
        "annotation_status": "author_labeled_pending_independent_review",
        "evidence": "Author-written fact summaries of attributed public sources, not verbatim excerpts.",
        "source_groups": len(sources), "claim_families": len(families),
        "rows": sum(len(rows) for rows in split_rows.values()),
        "languages": list(LANGS), "labels": list(LABELS), "splits": stats,
        "split_policy": "Preassigned by source/event group; every claim family and its translations stay together. Per domain: 4 train, 1 validation, 1 test group.",
        "exact_text_check": "Normalized same-language claims unique; premises unique across source groups; no cross-split premise/hypothesis exact-text overlap. Semantic leakage not independently audited.",
        "file_sha256": {name: sha_bytes(content) for name, content in files.items()} |
            {name: sha_bytes((directory / name).read_bytes()) for name in ("sources.tsv", "claim_families.tsv")},
        "independent_label_review": False, "independent_translation_review": False,
    }
    files["manifest.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return files, manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify checked-in output and manifest exactly match authored tables.")
    args = parser.parse_args()
    files, manifest = build()
    for name, content in files.items():
        path = DATA / name
        if args.check:
            if not path.is_file() or path.read_bytes() != content:
                parser.exit(1, f"Dataset artifact mismatch: {name}. Rebuild and review.\n")
        else:
            path.write_bytes(content)
    print(f"{'Validated' if args.check else 'Built'} {manifest['rows']} pairs, {manifest['claim_families']} families, {manifest['source_groups']} source groups.")
    for split, details in manifest["splits"].items():
        print(f"{split}: {details['rows']} pairs; {details['source_groups']} grouped sources; {details['label']}")
    print("Author-labeled, source-grounded constructed examples; independent review pending.")


if __name__ == "__main__":
    main()
