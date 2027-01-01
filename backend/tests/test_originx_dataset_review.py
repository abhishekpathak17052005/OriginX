"""Workflow contracts only. All judgments here are synthetic test fixtures, never human labels."""
from copy import deepcopy
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import review_originx_dataset as review


@pytest.fixture
def setup():
    _, rows, sources = review.load_dataset()
    session = review.new_session({lang: [f"{lang}-a", f"{lang}-b", f"{lang}-c"] for lang in review.LANGS})
    packets, index = review.packets(session, rows, sources)
    return session, rows, sources, packets, index


def fixture_judgment(task, label, **updates):
    return {"relation": label, "source_fidelity": "verified",
            "translation_fidelity": "not_applicable" if task["language"] == "en" else "verified",
            "clarity": "clear", "rationale": "Synthetic workflow test only; not a human review.",
            "reviewed_date": "2027-01-01", "attested": True, **updates}


def fill_packets(rows, packets, index):
    for packet in packets.values():
        packet["responses"] = {task["task_id"]: fixture_judgment(task, rows[index[task["task_id"]][0]]["label"])
                               for task in packet["tasks"]}


def test_blinded_assignments_and_distinct_tokens(setup):
    session, rows, sources, packets, index = setup
    assert len(packets) == 6 and len(index) == 648
    assert all(len(packet["tasks"]) == 108 for packet in packets.values())
    assignments = {}
    for packet in packets.values():
        assert packet["responses"] == {}
        assert "secret" not in packet
        for task in packet["tasks"]:
            assert set(task) == {"task_id", "language", "premise", "hypothesis", "source_urls"} | (
                {"english_reference"} if task["language"] != "en" else set())
            row_id, reviewer = index[task["task_id"]]
            assert reviewer == packet["reviewer_id"] and task["task_id"] != row_id
            assignments.setdefault(row_id, set()).add(reviewer)
    assert set(assignments) == set(rows)
    assert all(len(owners) == 2 for owners in assignments.values())
    for row_id, owners in assignments.items():
        assert owners == set(session["assignments"][rows[row_id]["language"]][:2])
    other = review.new_session(session["assignments"])
    assert set(review.packets(other, rows, sources)[1]).isdisjoint(index)


def test_distinct_pseudonyms_required():
    bad = {lang: ["reviewer-a", "reviewer-b", "reviewer-c"] for lang in review.LANGS}
    bad["en"] = ["reviewer-a", "reviewer-a", "reviewer-c"]
    with pytest.raises(ValueError, match="distinct"):
        review.new_session(bad)


def test_empty_or_partial_not_exported(setup):
    session, rows, sources, packets, index = setup
    report, queue, candidates = review.compile_review(session, rows, sources, [])
    assert report["rows"] == 324 and report["received_first_pass_judgments"] == 0
    assert report["agreement"]["raw_agreement"] is None and report["agreement"]["cohen_kappa"] is None
    assert report["exported_rows"] == 0 and not queue and candidates is None
    one = packets["en-a"]
    task = one["tasks"][0]
    one["responses"][task["task_id"]] = fixture_judgment(task, "neutral")
    report, _, candidates = review.compile_review(session, rows, sources, [one])
    assert report["received_first_pass_judgments"] == 1 and report["paired_rows"] == 0
    assert candidates is None and report["status"] == "review_pending"


@pytest.mark.parametrize("field,value", [
    ("attested", False), ("reviewed_date", "2027-02-30"), ("relation", "fake"),
    ("translation_fidelity", "verified"), ("rationale", "short"), ("source_fidelity", "yes"),
])
def test_invalid_judgment_rejected(setup, field, value):
    session, rows, sources, packets, index = setup
    one = packets["en-a"]
    task = one["tasks"][0]
    one["responses"][task["task_id"]] = fixture_judgment(task, "neutral", **{field: value})
    with pytest.raises(ValueError):
        review.compile_review(session, rows, sources, [one])


@pytest.mark.parametrize("attack", ["edit-prompt", "wrong-session", "unassigned-task", "duplicate-packet", "label-leak"])
def test_reject_tampered_packet(setup, attack):
    session, rows, sources, packets, index = setup
    one = packets["en-a"]
    task = one["tasks"][0]
    one["responses"][task["task_id"]] = fixture_judgment(task, "neutral")
    submissions = [one]
    if attack == "edit-prompt":
        task["hypothesis"] += " changed"
    elif attack == "wrong-session":
        one["session_id"] = "0" * 32
    elif attack == "unassigned-task":
        one["responses"][packets["en-b"]["tasks"][0]["task_id"]] = fixture_judgment(task, "neutral")
    elif attack == "duplicate-packet":
        submissions.append(deepcopy(one))
    elif attack == "label-leak":
        task["label"] = "neutral"
    with pytest.raises(ValueError):
        review.compile_review(session, rows, sources, submissions)


def test_full_synthetic_consensus_candidates_keep_nonblind_scope(setup):
    session, rows, sources, packets, index = setup
    fill_packets(rows, packets, index)
    report, queue, candidates = review.compile_review(session, rows, sources, list(packets.values()))
    assert report["status"] == "resolved_attested_batch"
    assert report["received_first_pass_judgments"] == 648 and report["paired_rows"] == 324
    assert report["agreement"]["cohen_kappa"] == 1.0
    assert report["exported_rows"] == 324 and report["candidate_label_changes_from_author"] == 0
    assert report["new_blind_test"] is False and report["production_model_changed"] is False
    assert not queue and len(candidates) == 324
    assert {r["annotation_status"] for r in candidates} == {"dual_review_attested_consensus"}
    assert all(r["split"] == rows[r["id"]]["split"] and r["evaluation_role"] == "previously_public_not_new_blind_test" for r in candidates)
    assert all(r["annotation_status"] == "author_labeled_pending_independent_review" for r in rows.values())


def test_disagreement_and_fidelity_escalate_and_excluded_family_withheld(setup):
    session, rows, sources, packets, index = setup
    fill_packets(rows, packets, index)
    one = packets["en-a"]
    task = one["tasks"][0]
    row = rows[index[task["task_id"]][0]]
    issue_task = next(t for t in one["tasks"] if rows[index[t["task_id"]][0]]["family_id"] != row["family_id"])
    issue_row = rows[index[issue_task["task_id"]][0]]
    one["responses"][task["task_id"]]["relation"] = next(v for v in review.LABELS if v != row["label"])
    one["responses"][issue_task["task_id"]]["source_fidelity"] = "uncertain"
    submissions = list(packets.values())
    report, queue, candidates = review.compile_review(session, rows, sources, submissions)
    assert report["escalated_rows"] == 2 and report["awaiting_adjudication"] == 2
    assert candidates is None
    assert set(queue) == {"en-c"}
    adjudication = queue["en-c"]
    assert all(len(t["first_pass"]) == 2 for t in adjudication["tasks"])
    for t in adjudication["tasks"]:
        if t["hypothesis"] == row["hypothesis"]:
            value = fixture_judgment(t, row["label"], decision="retain")
        else:
            value = fixture_judgment(t, "cannot_determine", source_fidelity="uncertain", decision="exclude")
        adjudication["responses"][t["task_id"]] = value
    report, _, candidates = review.compile_review(session, rows, sources, submissions + [adjudication])
    assert report["status"] == "resolved_attested_batch" and report["adjudicated_rows"] == 2
    assert report["adjudicator_excluded_rows"] == 1 and report["exported_rows"] == 321
    assert all(r["family_id"] != issue_row["family_id"] for r in candidates)
    retained = next(r for r in candidates if r["id"] == row["id"])
    assert retained["annotation_status"] == "dual_review_attested_adjudicated"
    # Editing first-pass reasoning invalidates the prior adjudication token/prompt.
    one["responses"][task["task_id"]]["rationale"] += " Updated."
    with pytest.raises(ValueError, match="differs"):
        review.compile_review(session, rows, sources, submissions + [adjudication])


def test_unaligned_family_is_withheld_even_if_each_language_agrees(setup):
    session, rows, sources, packets, index = setup
    fill_packets(rows, packets, index)
    target = packets["hi-a"]["tasks"][0]
    row = rows[index[target["task_id"]][0]]
    changed_label = next(v for v in review.LABELS if v != row["label"])
    for packet in (packets["hi-a"], packets["hi-b"]):
        task = next(t for t in packet["tasks"] if index[t["task_id"]][0] == row["id"])
        packet["responses"][task["task_id"]]["relation"] = changed_label
    report, queue, candidates = review.compile_review(session, rows, sources, list(packets.values()))
    assert not queue and report["held_families"] == 1 and report["exported_rows"] == 321
    assert all(r["family_id"] != row["family_id"] for r in candidates)


def test_undefined_kappa_when_no_label_variation():
    result = review.agreement([("neutral", "neutral")] * 2)
    assert result["raw_agreement"] == 1 and result["cohen_kappa"] is None


def test_cli_files_stay_separate_and_empty_review_has_no_candidates(tmp_path):
    path = tmp_path / "private"
    report = review.prepare(path, {lang: [f"{lang}-a", f"{lang}-b", f"{lang}-c"] for lang in review.LANGS})
    assert report == {"rows": 324, "assignments": 648, "packets": 6}
    out = tmp_path / "empty"
    review.collect(path / "private_session.json", [], out)
    assert not (out / "reviewed_candidates.jsonl").exists() and not (out / "candidate_manifest.json").exists()
    assert json.loads((out / "review_report.json").read_text())["received_first_pass_judgments"] == 0
    with pytest.raises(ValueError, match="already exists"):
        review.prepare(path, {lang: [f"{lang}-a", f"{lang}-b", f"{lang}-c"] for lang in review.LANGS})
