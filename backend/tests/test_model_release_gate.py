"""Synthetic unit fixtures only; none are independent evidence annotations."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit_release_corpus as intake
import benchmark_release_candidates as public
import release_gate_metrics as metrics
import release_nli_gate as gate


def opinion(who, relation="entailment"):
    return {"reviewer_id": who, "relation": relation, "source_fidelity": "verified",
            "language_fidelity": "verified", "independent": True,
            "reviewed_date": "2026-06-02", "rationale": "Synthetic test fixture only."}


def row(key="alpha", split="calibration", lang="en", relation="entailment"):
    return {"id": key, "event_id": "event-" + key, "family_id": "family-" + key,
            "language": lang, "split": split, "premise": "Fixture premise " + key,
            "hypothesis": "Fixture hypothesis " + key, "claim_url": "https://example.invalid/claim/" + key,
            "evidence_urls": ["https://example.invalid/evidence/" + key],
            "rights_reference": "Test only", "observed_date": "2026-06-01",
            "reviews": [opinion("test-reviewer-a", relation), opinion("test-reviewer-b", relation)],
            "adjudication": None}


def test_consensus_and_adjudication():
    r = row()
    assert intake.validate_row(r) == "entailment"
    r["reviews"][1]["relation"] = "contradiction"
    assert intake.validate_row(r) is None
    r["adjudication"] = opinion("test-reviewer-c", "neutral")
    assert intake.validate_row(r) == "neutral"
    r["adjudication"]["source_fidelity"] = "uncertain"
    assert intake.validate_row(r) is None


@pytest.mark.parametrize("mutate", [
    lambda r: r.update(label="entailment"),
    lambda r: r["reviews"][1].update(reviewer_id="test-reviewer-a"),
    lambda r: r["reviews"][1].update(independent=False),
    lambda r: r["reviews"][1].update(reviewed_date="2026-05-01"),
    lambda r: r.update(adjudication=opinion("test-reviewer-a")),
    lambda r: r.update(adjudication=opinion("test-reviewer-c")),
    lambda r: r.update(evidence_urls=["file:///tmp/a"]),
])
def test_invalid_review_contract(mutate):
    r = row()
    mutate(r)
    with pytest.raises(ValueError):
        intake.validate_row(r)


def test_empty_and_incomplete_are_blocked():
    report, labels = intake.audit([], [], include_v1=False)
    assert report["status"] == "blocked" and not labels
    assert "no_fresh_corpus_records" in report["blockers"]
    r = row()
    r["reviews"] = []
    report, labels = intake.audit([r], [], include_v1=False)
    assert labels[r["id"]] is None and report["unresolved_rows"] == 1


def test_event_family_url_exact_near_and_prior_overlap():
    a, b = row(), row("beta", "heldout")
    a["premise"] = "One two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen"
    b.update(event_id=a["event_id"], family_id=a["family_id"], language="hi",
             hypothesis=a["hypothesis"], evidence_urls=[a["evidence_urls"][0] + "?utm_source=other"])
    report, _ = intake.audit([a, b], [], include_v1=False)
    assert {"event","family","source_url","exact_text"} <= report["overlap_affected_records_by_reason"].keys()
    b = row("beta", "heldout")
    b["premise"] = a["premise"] + " nineteen"
    report, _ = intake.audit([a, b], [], include_v1=False)
    assert "near_duplicate_text" in report["overlap_affected_records_by_reason"]
    e = {k: a[k] for k in intake.EXPOSURE_FIELDS if k != "source_urls"}
    e["source_urls"] = [a["claim_url"]]
    report, _ = intake.audit([a], [e], include_v1=False)
    assert {"event","family","record_id","exact_text","source_url"} <= report["overlap_affected_records_by_reason"].keys()


def test_duplicate_pairs_and_fake_event_diversity():
    a, b = row(), row("beta")
    b["premise"], b["hypothesis"] = a["premise"], a["hypothesis"]
    with pytest.raises(ValueError, match="Duplicate normalized"):
        intake.audit([a,b], [], include_v1=False)
    b = row("beta")
    b["claim_url"] = a["claim_url"] + "?utm_campaign=test"
    with pytest.raises(ValueError, match="inflate"):
        intake.audit([a,b], [], include_v1=False)


def test_translated_label_conflict():
    a, b = row(), row("beta", lang="hi", relation="contradiction")
    b.update(event_id=a["event_id"],family_id=a["family_id"])
    report, _ = intake.audit([a,b], [], include_v1=False)
    assert report["conflicting_translation_families"] == 1
    assert "inconsistent_translation_family_labels" in report["blockers"]


def test_ready_only_after_all_review_and_coverage_checks(monkeypatch):
    # Artificially tiny minima for unit testing the ready branch.
    monkeypatch.setattr(intake, "MIN_CAL_PER_LABEL", 1)
    monkeypatch.setattr(intake, "MIN_TEST_PER_LABEL", 1)
    monkeypatch.setattr(intake, "MIN_EVENT_GROUPS_PER_LANGUAGE", 1)
    monkeypatch.setattr(intake, "MIN_EVENT_GROUPS_PER_LABEL", 1)
    monkeypatch.setattr(intake, "MINIMA", {**intake.MINIMA,
        "calibration_event_groups_per_language": 1, "calibration_event_groups_per_language_label": 1})
    rows = [row(f"{lang}-{split}-{label}",split,lang,label)
            for lang in metrics.LANGUAGES for split in intake.SPLITS for label in metrics.LABELS]
    report, labels = intake.audit(rows, [], include_v1=False)
    assert report["status"] == "ready_to_seal" and len(labels) == 18


def test_private_inputs_and_duplicate_keys(tmp_path):
    with pytest.raises(ValueError,match="Private corpus"):
        intake.private_path(intake.ROOT/"datasets"/"private.jsonl")
    source = tmp_path/"duplicate.jsonl"
    source.write_text('{"id":"a","id":"b"}\n')
    with pytest.raises(ValueError, match="Duplicate JSON key"):
        intake.load_jsonl(source, 10)
    out = tmp_path/"audit.json"
    intake.write_new(out, {"status":"blocked"})
    with pytest.raises(ValueError, match="overwrite"):
        intake.write_new(out, {})


def scored(label, high=.99):
    return {key: high if key == label else (1-high)/2 for key in metrics.LABELS}


def test_metrics_perfect_abstaining_and_false_support():
    rows = [{"label": label} for label in metrics.LABELS]
    good = [scored(r["label"]) for r in rows]
    perfect = metrics.evaluate_slice(rows, good, rows, good)
    assert perfect["passes_metrics"]
    abstain = [{key: 1/3 for key in metrics.LABELS}] * len(rows)
    bad = metrics.evaluate_slice(rows, good, rows, abstain)
    assert not bad["passes_metrics"] and bad["metrics"]["gated_directional_precision"] is None
    assert bad["metrics"]["gated_decision_coverage"] == 0
    wrong = [scored("entailment") if r["label"] == "contradiction" else s for r,s in zip(rows,good)]
    result = metrics.evaluate_slice(rows, good, rows, wrong)
    assert not result["checks"]["false_support_rate"]
    assert not metrics.no_regression(perfect,result)["false_supports_not_higher"]
    missing = metrics.evaluate_slice(rows, good, rows, [None]*3)
    assert not missing["checks"]["score_fraction"]
    assert not metrics.external_raw_screen(rows,good,abstain)["checks"]["precision_not_lower"]


def test_public_selector_excludes_old_and_preserves_families(monkeypatch):
    monkeypatch.setattr(public,"CAL_PER_LABEL",1)
    monkeypatch.setattr(public,"TEST_PER_LABEL",1)
    families = [[{"id":f"{label}-{i}", "group":f"{label}-{i}", "label":label,
                  "language":lang, "premise":f"{lang} premise {label} {i}", "hypothesis":f"{lang} hypothesis {label} {i}"}
                 for lang in ("en","hi")] for label in metrics.LABELS for i in range(40)]
    previous=families[0]
    chosen=public.choose_new(families,previous)
    assert all(len(v)==6 for v in chosen.values())
    assert not public.identities(chosen["calibration"]) & public.identities(chosen["heldout"])
    assert not public.identities(previous) & public.identities(chosen["calibration"]+chosen["heldout"])
    for partition in chosen.values():
        assert len({r["group"] for r in partition})==3


def test_seal_blocks_before_model_inspection(tmp_path, monkeypatch):
    corpus, exposure = tmp_path/"corpus.jsonl", tmp_path/"exposure.jsonl"
    corpus.write_text(""); exposure.write_text("")
    def forbidden(*args,**kwargs):
        pytest.fail("Model inspection before valid corpus")
    monkeypatch.setattr(gate,"model_identity",forbidden)
    with pytest.raises(ValueError,match="corpus is blocked"):
        gate.build_seal(corpus,exposure,tmp_path,tmp_path,{k:True for k in gate.ATTESTATIONS})


def test_seal_drift_refused_before_inference(tmp_path, monkeypatch):
    corpus,exposure,seal= [tmp_path/name for name in ("corpus","exposure","seal")]
    corpus.write_text("one"); exposure.write_text("")
    monkeypatch.setattr(gate,"get_corpus",lambda *args:([],{},{"status":"ready_to_seal"}))
    monkeypatch.setattr(gate,"model_identity",lambda *args,**kwargs:{"model":"fixture"})
    attested={k:True for k in gate.ATTESTATIONS}
    original=gate.build_seal(corpus,exposure,tmp_path,tmp_path,attested)
    seal.write_text(json.dumps(original))
    corpus.write_text("two")
    with pytest.raises(ValueError,match="Seal differs"):
        gate.evaluate(corpus,exposure,tmp_path,tmp_path,seal,tmp_path,tmp_path,tmp_path)


def test_recorded_aggregate_snapshots():
    data = intake.ROOT/"frontend/src/app/data"
    report = json.loads((data/"releasePublicDiagnosticReport.json").read_text())
    assert sum(report["rows"].values())==810
    assert not any(result["passes_metrics"] for model in report["models"].values() for result in model.values())
    assert report["models"]["adapted"]["mr"]["metrics"]["gated_directional_precision"] is None
    assert report["production_model_changed"] is False
    audit = json.loads((data/"releaseCorpusAuditReport.json").read_text())
    assert audit["status"]=="blocked" and audit["self_attested_reviewed_rows"]==0
    assert audit["known_v1_exposure_rows"]==324
