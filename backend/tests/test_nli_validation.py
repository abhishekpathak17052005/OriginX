"""Unit/contract tests for the Phase 11 evaluation protocol (no downloads in CI)."""
import csv
import json
import math
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import validate_nli as v


def pair(gold, lang="en", ident="1"):
    return v.make_pair(ident, ident, lang, gold, "Fictional premise.", "Fictional hypothesis.")


def write_xnli(path, *, missing=False, mismatch=False, duplicate=False):
    rows = []
    for i, label in enumerate(v.LABELS):
        for n in range(50):
            for lang in v.LANGUAGES:
                group = f"{i}-{n//2}"
                ident = f"{i}-{n}"
                if missing and ident == "0-0" and lang == "hi":
                    continue
                rows.append(dict(language=lang, gold_label="neutral" if mismatch and ident == "0-0" and lang == "hi" else label,
                    pairID=ident, promptID=group, sentence1=f"{lang} premise of {group}", sentence2=f"{lang} hypothesis {ident}"))
    if duplicate:
        rows.append(rows[0])
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def test_xnli_split_is_stratified_grouped_parallel_and_deterministic(tmp_path):
    path = tmp_path / "fixture.tsv"
    write_xnli(path)
    calibration, test, count = v.select_xnli(path, 3, 4)
    assert count == 150 and len(calibration) == 18 and len(test) == 24
    assert not {r["group"] for r in calibration} & {r["group"] for r in test}
    for split, per_label in ((calibration, 3), (test, 4)):
        for lang in v.LANGUAGES:
            for label in v.LABELS:
                assert sum(r["language"] == lang and r["label"] == label for r in split) == per_label
        assert {r["id"] for r in split if r["language"] == "en"} == {r["id"] for r in split if r["language"] == "hi"}
    assert v.select_xnli(path, 3, 4) == (calibration, test, count)


@pytest.mark.parametrize("fault", ["missing", "mismatch", "duplicate"])
def test_xnli_rejects_invalid_parallel_pairs(tmp_path, fault):
    path = tmp_path / "fixture.tsv"
    write_xnli(path, **{fault: True})
    with pytest.raises(ValueError, match="translation"):
        v.select_xnli(path, 3, 4)


def test_metrics_distinguish_neutral_from_abstention_and_directional_error():
    result = v.classification_metrics([("entailment", "entailment"), ("entailment", "unresolved"),
        ("neutral", "unresolved"), ("neutral", "contradiction"), ("contradiction", "contradiction"), ("neutral", "neutral")])
    assert result["correct"] == 3 and result["unresolved"] == 2
    assert result["per_label"]["entailment"]["precision"] == 1
    assert result["per_label"]["entailment"]["recall"] == .5
    assert result["per_label"]["entailment"]["f1"] == pytest.approx(2 / 3)
    assert result["directional"] == {"predictions": 3, "correct": 2, "incorrect": 1, "precision": pytest.approx(2/3)}
    assert result["confusion_matrix"]["neutral"]["unresolved"] == 1


@pytest.mark.parametrize("scores", [
    {"entailment": .6, "contradiction": .3, "neutral": .3},
    {"entailment": float("nan"), "contradiction": .1, "neutral": .9},
    {"entailment": .5, "neutral": .5},
    {"entailment": -.1, "contradiction": .5, "neutral": .6},
])
def test_bad_probability_vectors_fail_closed(scores):
    with pytest.raises(ValueError):
        v.probabilities(scores)


def test_temperature_reduces_overconfidence_without_changing_top_class():
    cases = [pair("entailment"), pair("contradiction"), pair("neutral")]
    raw = [{"entailment": .98, "contradiction": .01, "neutral": .01} for _ in cases]
    temp = v.fit_temperature(cases, raw)
    assert temp > 1
    adjusted = [v.probabilities(x, temp) for x in raw]
    assert all(sum(p.values()) == pytest.approx(1) for p in adjusted)
    assert [v.choose(x, False) for x in adjusted] == [v.choose(x, False) for x in raw]
    assert v.calibration_metrics(cases, adjusted)["nll"] < v.calibration_metrics(cases, raw)["nll"]


def test_calibration_bins_brier_and_accuracy():
    cases = [pair("entailment"), pair("neutral")]
    raw = [{"entailment": .8, "contradiction": .1, "neutral": .1}, None]
    result = v.calibration_metrics(cases, raw)
    assert result["scored_pairs"] == 1
    assert result["ece_10_equal_width_bins"] == pytest.approx(.2)
    assert result["brier_multiclass"] == pytest.approx(.06)
    assert result["nll"] == pytest.approx(-math.log(.8))
    assert sum(x["count"] for x in result["bins"]) == 1


def test_evaluate_neural_gates_and_agreement_are_separate(monkeypatch):
    cases = [pair("entailment"), pair("neutral", ident="2")]
    probs = [{"entailment": .99, "contradiction": .005, "neutral": .005},
             {"entailment": .05, "contradiction": .05, "neutral": .90}]
    monkeypatch.setattr(v, "reason_pair", lambda *_: {"label": "insufficient"})
    monkeypatch.setattr(v, "contextual_pair", lambda *_: {"label": "support_candidate"})
    result = v.evaluate_group(cases, probs, ["entailment", "neutral"], 2.0, {"calls": 2})
    assert result["contextual"]["overall"]["correct"] == 1
    assert result["neural_runtime_gate"]["overall"]["correct"] == 2
    assert result["experimental_directional_agreement"]["overall"]["unresolved"] == 1
    assert "Fictional premise." not in json.dumps(result)


def test_read_nan_rejects_duplicate_pairs(tmp_path):
    path = tmp_path / "nan.csv"
    path.write_text("premise,hypothesis,label\nA,B,entailment\nA,B,neutral\nC,D,contradiction\n")
    with pytest.raises(ValueError, match="Duplicate"):
        v.read_nan(path)


def test_infer_uses_premise_direction_and_preserves_runtime_abstention(monkeypatch):
    case = pair("entailment")
    def model(claim, passages):
        assert claim == case["hypothesis"] and passages == [case["premise"]]
        return {"model": "fixture", "revision": "test", "rows": [{"scores": {"entailment": .8, "neutral": .1, "contradiction": .1}, "prediction": None}]}
    monkeypatch.setattr(v, "score_pairs", model)
    scores, predictions, latency = v.infer([case], ("fixture", "test"))
    assert v.choose(scores[0], False) == "entailment"
    assert predictions == ["unresolved"] and latency["calls"] == 1
    with pytest.raises(ValueError, match="identity"):
        v.infer([case], ("other", "test"))


def test_cli_refuses_substitute_dataset_before_model_loading(tmp_path, monkeypatch):
    wrong = tmp_path / "wrong"
    wrong.write_text("not the official dataset")
    output = tmp_path / "report.json"
    monkeypatch.setattr(sys, "argv", ["validate_nli.py", "--xnli-test", str(wrong), "--nan", str(wrong),
                                        "--indic-mr", str(wrong), "--model-dir", str(tmp_path), "--output", str(output)])
    with pytest.raises(SystemExit) as error:
        v.main()
    assert error.value.code == 2
    assert not output.exists()

def test_indic_mr_label_mapping_and_sampling(tmp_path):
    path = tmp_path / "indic.json"
    rows = [{"label": label, "premise": f"काल्पनिक वाक्य {i}", "hypothesis": f"वेगळे वाक्य {i}"} for i, label in enumerate([0, 1, 2, 0, 1, 2])]
    path.write_text(json.dumps({"test": rows}), encoding="utf-8")
    cases, total, dup = v.select_indic_mr(path, 1)
    assert total == 6 and dup == 0 and {r["label"] for r in cases} == set(v.LABELS)
    assert {r["language"] for r in cases} == {"mr"}
    assert v.select_indic_mr(path, 1) == (cases, total, dup)
    rows[0]["premise"] = "Not Marathi content"
    path.write_text(json.dumps({"test": rows}), encoding="utf-8")
    with pytest.raises(ValueError, match="Devanagari"):
        v.select_indic_mr(path, 1)


def test_mr_diagnostic_does_not_report_transferred_calibration():
    cases = [pair("entailment", lang="mr")]
    p = [{"entailment": .99, "contradiction": .005, "neutral": .005}]
    result = v.evaluate_group(cases, p, ["entailment"], None, {"calls": 1})
    assert result["experimental_calibrated_gate"] is None
    assert result["temperature_calibration"] is None


def test_versioned_public_model_report_has_consistent_aggregates():
    path = Path(__file__).resolve().parents[2] / "frontend/src/app/data/nliValidationReport.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["protocol"] == v.PROTOCOL and report["status"] == "real_local_inference_completed"
    assert report["model"]["revision"] == v.REVISION
    assert report["model"]["inference_files_sha256"] == v.MODEL_FILES_SHA256
    assert report["datasets"]["xnli_test"]["sha256"] == v.DATASET_SHA256["xnli_test"]
    assert report["datasets"]["nan_nli"]["sha256"] == v.DATASET_SHA256["nan"]
    assert report["datasets"]["indic_mr"]["sha256"] == v.DATASET_SHA256["indic_mr"]
    assert report["temperature"]["deployed"] is False
    assert report["indic_mr"]["temperature_calibration"] is None
    for name, count in (("xnli_calibration", 120), ("xnli_held_out", 300), ("nan_nli", 258), ("indic_mr", 150)):
        group = report[name]
        assert group["pairs"] == count and sum(group["gold_counts"].values()) == count
        for method in ("baseline", "contextual", "neural_top1", "neural_runtime_gate", "experimental_calibrated_gate", "experimental_directional_agreement"):
            if group[method] is None:
                assert name == "indic_mr" and method == "experimental_calibrated_gate"
                continue
            overall = group[method]["overall"]
            assert overall["total"] == count
            assert overall["decided"] + overall["unresolved"] == count
            assert overall["correct"] <= overall["decided"]
            assert sum(sum(row.values()) for row in overall["confusion_matrix"].values()) == count
            assert sum(overall["confusion_matrix"][label][label] for label in v.LABELS) == overall["correct"]
            directional = overall["directional"]
            assert directional["correct"] + directional["incorrect"] == directional["predictions"]
            assert sum(x["total"] for x in group[method]["by_language"].values()) == count
    def keys(value):
        if isinstance(value, dict):
            for k, val in value.items():
                yield k
                yield from keys(val)
        elif isinstance(value, list):
            for val in value:
                yield from keys(val)
    assert not {"premise", "hypothesis", "source_text", "passage"} & set(keys(report))
