"""Offline contract checks; no AVeriTeC case records needed in CI."""
import asyncio
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import benchmark_investigation_agent as replay
from app.services import investigation_agent as agent


def row(case_id, claim, answer, *, verdict="Supported", question="Fictional question"):
    return {"case_id": case_id, "claim": claim, "case_verdict": verdict, "location_iso_as_supplied": "IN",
            "questions": [{"question": question, "answers": [
                {"answer": answer, "answer_type": "Abstractive", "source_url": "https://example.org/a", "boolean_explanation": ""}
            ]}]}


def test_pool_deduplicates_answers_and_excludes_case_metadata():
    rows = [row("a", "The training lasts 150 minutes.", "The training lasts 150 minutes."),
            row("b", "An unrelated claim.", " THE TRAINING LASTS 150 MINUTES. ", verdict="Refuted", question="SECRET QUESTION")]
    docs, gold, skipped = replay.build_pool(rows)
    assert len(docs) == 1 and gold["a"] == gold["b"] and skipped == 0
    assert list(docs.values()) == ["The training lasts 150 minutes."]


def test_replay_real_orchestration_without_label_access():
    rows = [row("a", "The road closes tomorrow.", "The fictional road notice mentions tomorrow."),
            row("b", "An unrelated claim.", "The road notice has an update tomorrow."),
            row("c", "Another claim.", "The road report mentions tomorrow."),
            row("d", "Different claim.", "The road notice was published tomorrow.")]
    docs, gold, _ = replay.build_pool(rows)
    index = replay.BM25({key: replay.tokens(text) for key, text in docs.items()})
    result = asyncio.run(replay.replay_case(rows[0], "coverage_aware_v2", index, docs))
    assert result["trace"][1]["strategy"] == "neutral_continuation"
    assert result["trace"][1]["new_passages"] == 2
    summary = replay.summarize_case(result, gold["a"])
    assert summary["final_hit"]
    assert summary["final_recall"] == 1
    assert summary["all_parts_insufficient"]
    assert summary["unique_passages"] == 4


def test_attached_diagnostic_is_not_case_verdict_accuracy():
    rows = [row("a", "The training lasts 150 minutes.", "The training lasts 150 minutes.", verdict="Refuted"),
            row("b", "A different claim.", "Unrelated passage.", verdict="Supported")]
    docs, gold, _ = replay.build_pool(rows)
    r = replay.attached_answer_diagnostic(rows, docs, gold)
    assert r["comparisons"] == 2
    assert r["candidate_counts"] == {"insufficient": 1, "support_candidate": 1}
    assert r["cases_all_insufficient"] == 1
    assert not any("accuracy" in key for key in r)


def test_soft_expansion_only_removes_generated_or_operator():
    assert replay.query_tokens("Training and work") == ["training", "and", "work"]
    assert replay.query_tokens('(Training and work) AND (notice OR records OR evidence)') == [
        "training", "and", "work", "notice", "records", "evidence"]


def test_committed_report_invariants():
    path = Path(__file__).resolve().parents[2] / "frontend/src/app/data/investigationReplayReport.json"
    report = json.loads(path.read_text())
    assert report["protocol"] == replay.PROTOCOL
    assert report["eligible_cases"] == 486
    assert report["method"]["policy_revised_after_dev_baseline"] is True
    assert report["method"]["network"] is False
    arms = report["metrics"]
    old = arms["adaptive_top_two"]["overall"]
    new = arms["coverage_aware_v2"]["overall"]
    neutral = arms["neutral_top_four"]["overall"]
    assert old["first_hit"] == new["first_hit"] == neutral["first_hit"]
    assert old["first_recall"] == new["first_recall"] == neutral["first_recall"]
    assert new["final_hit"] == neutral["final_hit"] > old["final_hit"]
    assert new["no_novel_followup"] == 0 < old["no_novel_followup"]
    assert new["all_parts_insufficient"] == 1
    attached = report["attached_answer_diagnostic"]
    assert attached["candidate_counts"]["insufficient"] == attached["comparisons"] == 1258
    assert attached["cases_all_insufficient"] == report["eligible_cases"]
    assert report["authored_excerpt_diagnostic"]["matches"] == 15
