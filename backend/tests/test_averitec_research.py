"""Synthetic intake/retrieval contract fixtures and recorded aggregate checks.

No third-party case text or external dataset download is needed in CI.
"""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import import_averitec as intake
import benchmark_averitec_retrieval as retrieval


def case(split, index, claim, *, article=None, origin=None, evidence=None, answer="Fictional test evidence only."):
    return intake.materialize_case({
        "claim": claim, "label": "Supported", "fact_checking_article": article or f"https://example.org/{split}/{index}",
        "original_claim_url": origin, "location_ISO_code": "IN" if split == "dev" else None,
        "questions": [{"question": "What does the fictional example say?",
                       "answers": [{"answer": answer, "answer_type": "Abstractive",
                                    "source_url": evidence if evidence is not None else f"https://example.net/{split}/{index}"}]}],
    }, split, index)


def test_canonicalization_keeps_content_query_and_ignores_trackers():
    assert intake.canonical_url("https://www.example.org/Case/?b=2&utm_source=x&a=1#fragment") == "example.org/Case?a=1&b=2"
    assert intake.canonical_url("http://example.org/Case?a=2&b=2") != "example.org/Case?a=1&b=2"
    assert intake.canonical_url("https://user:pw@example.org/path") is None
    assert intake.canonical_url("file:///tmp/secret") is None
    assert intake.canonical_url("https://example.org:bad/path") is None
    assert intake.canonical_url("not available") is None


def test_claim_verdict_preserved_not_converted_to_nli_label():
    row = case("train", 1, "Fictional claim.")
    assert row["case_verdict"] == "Supported"
    assert row["label_scope"] == "whole_case_verdict_not_pairwise_nli"
    assert "label" not in row and "speaker" not in row and "justification" not in row
    assert all("label" not in a for q in row["questions"] for a in q["answers"])


def test_audit_quarantines_transitive_components_and_shared_evidence():
    rows = [
        case("train", 0, "A fictional ferry runs once every Monday morning.", origin="https://example.net/original/a"),
        case("train", 1, "Something entirely different occurs at a museum.", origin="http://www.example.net/original/a?utm_medium=x"),
        case("train", 2, "A different imaginary weather observation.", evidence="https://example.net/shared/source?utm_medium=x"),
        case("train", 3, "The orchard held a harvest event.", origin="https://example.net/source/b"),
        case("train", 4, "The classroom has a clock.", origin="https://example.net/source/b", evidence="http://example.net/shared/source"),
        case("train", 5, "Independent fictional tram schedule."),
        case("dev", 0, "A FICTIONAL ferry runs once every Monday morning!"),
        case("dev", 1, "Another invented statement.", evidence="https://example.net/shared/source"),
    ]
    results, details = intake.audit(rows)
    parts = {r["case_id"]: r["research_partition"] for r in results}
    assert [parts[f"averitec-train-{i:04d}"] for i in range(6)] == ["quarantine"] * 5 + ["train_candidate"]
    assert all(parts[f"averitec-dev-{i:04d}"] == "development_diagnostic" for i in range(2))
    assert details["cross_split_identity_components"] == 1
    assert details["train_cases_in_cross_split_components"] == 2
    assert details["train_cases_directly_sharing_dev_evidence_url"] == 2
    assert details["train_cases_held_for_component_shared_evidence"] == 3
    intake.ensure_isolated(results)
    results[0]["research_partition"] = "train_candidate"
    with pytest.raises(ValueError, match="Leakage"):
        intake.ensure_isolated(results)


def test_near_duplicate_and_quality_hold():
    # Nine common trigrams vs eleven total; final one-word edit is detected.
    a = case("train", 0, "one two three four five six seven eight nine ten eleven twelve")
    b = case("dev", 0, "one two three four five six seven eight nine ten eleven thirteen")
    c = case("train", 1, "", evidence="")
    d = case("dev", 1, "no reliable source available", evidence="unavailable")
    rows, details = intake.audit([a, b, c, d])
    assert rows[0]["research_partition"] == "quarantine" and rows[0]["case_group_id"] == rows[1]["case_group_id"]
    assert details["near_duplicate_edges"] == 1
    assert details["cases_missing_claim_or_factcheck_url"] == 1
    assert details["cases_without_usable_sourced_qa"] == 2
    assert rows[2]["research_partition"] == rows[3]["research_partition"] == "quarantine"


def test_source_question_and_unanswerable_validation():
    row = case("dev", 1, "Fiction."
               )
    row["questions"][0]["answers"][0]["answer_type"] = "Unanswerable"
    assert list(intake.usable_answers(row)) == []
    row["questions"][0]["answers"][0]["answer_type"] = "Extractive"
    row["questions"][0]["question"] = ""
    assert list(intake.usable_answers(row)) == []
    with pytest.raises(ValueError):
        intake.materialize_case({"label": "Mostly True", "questions": []}, "train", 0)


def test_pinned_sources_required_and_private_path_guard(tmp_path):
    with pytest.raises(ValueError, match="pinned"):
        intake.load_upstream(tmp_path)
    with pytest.raises(ValueError, match="Git-ignored"):
        intake.import_corpus(tmp_path, intake.ROOT / "datasets" / "not-an-output")


def test_oracle_pool_deduplicates_and_ignores_whole_case_verdict():
    a = case("dev", 1, "ferry timetable", answer="ferry timetable")
    b = case("dev", 2, "orchard harvest", answer="orchard harvest")
    a["questions"][0]["question"] = "ferry timetable"
    b["questions"][0]["question"] = "orchard"
    a["case_verdict"] = "Refuted"
    a["questions"][0]["answers"].append(dict(a["questions"][0]["answers"][0]))
    docs, gold = retrieval.build_pool([a, b])
    assert len(docs) == 2
    assert len(gold[a["case_id"]]) == 1
    result = retrieval.evaluate([a, b])
    assert result["metrics"]["answer_only"]["overall"]["hit_at_k"]["1"] == 1
    assert result["metrics"]["answer_only"]["overall"]["macro_recall_at_k"]["1"] == 1
    a["case_verdict"] = "Not Enough Evidence"
    assert retrieval.evaluate([a, b]) == result


def test_bm25_empty_query_and_retrieval_metrics():
    index = retrieval.BM25({"a": ["apple"], "b": ["pear"]})
    assert index.rank(["unmatched"]) == []
    scores = retrieval.per_query(["bad", "a"], {"a", "b"})
    assert scores["hit"]["1"] == 0 and scores["hit"]["3"] == 1
    assert scores["recall"]["3"] == .5 and scores["rr_at_10"] == .5
    none = retrieval.per_query([], {"b"})
    assert none["no_lexical_match"] and none["rr_at_10"] == 0


def test_real_recorded_reports_are_consistent_and_noncommercial():
    data = intake.ROOT / "frontend/src/app/data"
    i = json.loads((data / "averitecImportReport.json").read_text())
    r = json.loads((data / "averitecRetrievalReport.json").read_text())
    assert i["protocol"] == intake.PROTOCOL and i["dataset"]["revision"] == intake.REVISION
    assert i["dataset"]["source_sha256"] == intake.FILES
    assert i["dataset"]["license"] == intake.LICENSE
    assert i["input"]["cases"] == 3568
    assert sum(p["cases"] for p in i["research_partitions"].values()) == i["input"]["cases"]
    assert sum(p["qa_answers"] for p in i["research_partitions"].values()) == i["input"]["qa_answers"]
    for part in (i["input"], *i["research_partitions"].values()):
        assert sum(part["case_verdict_counts"].values()) == part["cases"]
        assert 0 <= part["usable_sourced_qa_answers"] <= part["qa_answers_with_valid_source_url"] <= part["qa_answers"]
    assert {k:v["cases"] for k,v in i["upstream_splits"].items()} == intake.COUNTS
    assert i["raw_case_text_published"] is False and i["production_model_changed"] is False
    assert r["protocol"] == retrieval.PROTOCOL and r["dataset_revision"] == intake.REVISION
    assert r["development_sha256"] == i["local_artifact_sha256"]["development_diagnostic.jsonl"]
    assert r["queries"] == i["research_partitions"]["development_diagnostic"]["cases"]
    assert r["method"]["fitted_on_dev"] is False and r["production_model_changed"] is False
    assert r["unique_qa_documents"] <= r["total_annotated_case_document_links"] <= i["research_partitions"]["development_diagnostic"]["usable_sourced_qa_answers"]
    for variant in r["metrics"].values():
        for m in variant.values():
            assert all(0 <= value <= 1 for value in m["hit_at_k"].values())
            assert all(0 <= value <= 1 for value in m["macro_recall_at_k"].values())
            assert 0 <= m["mrr_at_10"] <= 1
            assert list(m["hit_at_k"].values()) == sorted(m["hit_at_k"].values())
            assert list(m["macro_recall_at_k"].values()) == sorted(m["macro_recall_at_k"].values())
