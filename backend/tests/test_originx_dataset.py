"""Contracts for the original authored dataset. No network or model required."""
import csv
import hashlib
import json
from pathlib import Path
import shutil
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_originx_dataset as dataset


def read_rows(content):
    return [json.loads(line) for line in content.decode("utf-8").splitlines()]


def test_checked_in_dataset_reproduces_exactly():
    files, manifest = dataset.build()
    assert manifest["rows"] == 324
    assert manifest["claim_families"] == 108
    assert manifest["source_groups"] == 18
    assert not manifest["independent_label_review"]
    assert not manifest["independent_translation_review"]
    for name, content in files.items():
        assert (dataset.DATA / name).read_bytes() == content
    for name, digest in manifest["file_sha256"].items():
        assert hashlib.sha256((dataset.DATA / name).read_bytes()).hexdigest() == digest


def test_no_group_or_language_family_leak_and_balanced_cells():
    files, manifest = dataset.build()
    group_split = {}
    family_split = {}
    ids = set()
    for split, count in (("train", 216), ("validation", 54), ("test", 54)):
        rows = read_rows(files[f"{split}.jsonl"])
        assert len(rows) == count
        assert manifest["splits"][split]["language"] == {lang: count // 3 for lang in dataset.LANGS}
        assert manifest["splits"][split]["label"] == {label: count // 3 for label in dataset.LABELS}
        for row in rows:
            assert row["split"] == split and row["id"] not in ids
            assert group_split.setdefault(row["group_id"], split) == split
            assert family_split.setdefault(row["family_id"], split) == split
            assert row["claim_origin"] == "constructed_not_observed"
            assert row["annotation_status"] == "author_labeled_pending_independent_review"
            assert row["source"].startswith("https://")
            assert "rationale" not in row and "case_type" not in row
            ids.add(row["id"])


def test_each_family_has_three_aligned_labels_and_explicit_audit_rationale():
    files, _ = dataset.build()
    rows = [row for split in dataset.SPLITS for row in read_rows(files[f"{split}.jsonl"])]
    groups = {}
    for row in rows:
        groups.setdefault(row["family_id"], []).append(row)
    families = dataset.read_tsv(dataset.DATA / "claim_families.tsv", dataset.FAMILY_FIELDS)
    for family in families:
        group = groups[f"{family['group_id']}-{family['variant_id']}"]
        assert {row["language"] for row in group} == set(dataset.LANGS)
        assert {row["label"] for row in group} == {family["label"]}
        assert len(group) == 3 and family["rationale"].strip()


def test_real_validation_report_references_current_validation_only():
    _, manifest = dataset.build()
    report = json.loads((dataset.DATA / "validation_baseline.json").read_text(encoding="utf-8"))
    assert report["dataset_sha256"] == manifest["file_sha256"]["validation.jsonl"]
    assert report["dataset_version"] == dataset.VERSION and report["split"] == "validation"
    assert report["local_nli"]["status"] == "evaluated" and not report["model_policy_changed"]
    for method in ("baseline", "contextual", "local_nli"):
        aggregate = report[method]["overall"]
        assert aggregate["total"] == 54 and aggregate["decided"] + aggregate["unresolved"] == 54
        assert sum(sum(row.values()) for row in aggregate["confusion_matrix"].values()) == 54


@pytest.fixture
def copied(tmp_path):
    for file in ("sources.tsv", "claim_families.tsv"):
        shutil.copyfile(dataset.DATA / file, tmp_path / file)
    return tmp_path


def mutate(path, function):
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        fields = reader.fieldnames
        rows = list(reader)
    function(rows)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


@pytest.mark.parametrize("fault,match", [
    (lambda rows: rows[0].update(split="test"), "composition"),
    (lambda rows: rows[1].update(source_url=rows[0]["source_url"]), "reused"),
    (lambda rows: rows[0].update(source_url="http://example.com"), "HTTPS source"),
    (lambda rows: rows[0].update(evidence_mr="English only text"), "Devanagari"),
    (lambda rows: rows[1].update(evidence_en=rows[0]["evidence_en"]), "Evidence text repeated"),
])
def test_source_mutations_rejected(copied, fault, match):
    mutate(copied / "sources.tsv", fault)
    with pytest.raises(ValueError, match=match):
        dataset.build(copied)


@pytest.mark.parametrize("fault,match", [
    (lambda rows: rows[0].update(label="neutral"), "case type/label"),
    (lambda rows: rows.pop(0), "two variants"),
    (lambda rows: rows.append(rows[0].copy()), "duplicate/invalid variant"),
    (lambda rows: rows[1].update(claim_en=rows[0]["claim_en"]), "Duplicate claim"),
    (lambda rows: rows[1].update(claim_hi="English only claim"), "Devanagari"),
])
def test_family_mutations_rejected(copied, fault, match):
    mutate(copied / "claim_families.tsv", fault)
    with pytest.raises(ValueError, match=match):
        dataset.build(copied)
