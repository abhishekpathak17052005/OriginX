"""Regression protocol and aggregate report tests; no weights or external files needed."""
import copy
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import benchmark_nli_regression as reg
import validate_nli as historical


def test_fixed_fictional_languages_and_relations():
    cases = reg.load_challenge()
    assert len(cases) == 72
    assert len({r["id"] for r in cases}) == 72
    assert len({r["group"] for r in cases}) == 8
    for group in {r["group"] for r in cases}:
        members = [r for r in cases if r["group"] == group]
        assert len(members) == 9
        assert {(r["language"], r["label"]) for r in members} == {
            (lang, label) for lang in reg.LANGUAGES for label in reg.LABELS}
    ideal = reg.contrast_summary(cases, [r["label"] for r in cases])
    assert ideal["language_triplets_all_correct"] == ideal["language_triplets"] == 24
    assert ideal["translation_families_all_correct"] == ideal["translation_families"] == 24
    wrong = reg.contrast_summary(cases, ["neutral"] * 72)
    assert wrong["language_triplets_all_correct"] == 0
    assert wrong["translation_families_all_same_decided_label"] == 24
    assert wrong["translation_families_all_correct"] == 8


def test_gate_and_paired_counts_distinguish_neutral_abstained():
    scores = {"entailment": .84, "neutral": .1, "contradiction": .06}
    assert reg.decide(scores) == "entailment"
    assert reg.decide(scores, .85) == "unresolved"
    assert reg.decide({"entailment": .85, "neutral": .1, "contradiction": .05}, .85) == "entailment"
    assert reg.decide(None) == "unresolved"
    cases = [{"label": "entailment"}, {"label": "neutral"}]
    neutral = {"entailment": .01, "neutral": .98, "contradiction": .01}
    result = reg.paired(cases, [scores, neutral], [neutral, neutral])
    assert result == {"both_correct": 1, "frozen_only": 1, "adapted_only": 0, "neither_correct": 0}
    with pytest.raises(ValueError, match="count"):
        reg.paired(cases, [], [])


def test_sweep_counts_abstention_and_errors():
    cases = [{"label": "contradiction"}, {"label": "entailment"}]
    scores = [{"entailment": .90, "neutral": .05, "contradiction": .05},
              {"entailment": .88, "neutral": .06, "contradiction": .06}]
    points = reg.risk_sweep(cases, scores)
    low = points[0]
    high = points[-1]
    assert low["decided"] == 2 and low["false_support"] == 1
    assert low["wrong_directional"] == 1
    assert high["decided"] == 0 and high["accuracy_when_decided"] is None


def read_report():
    return json.loads((reg.ROOT / "frontend/src/app/data/nliRegressionReport.json").read_text())


def test_report_matches_pinned_inputs_and_frozen_historical_results():
    report = read_report()
    previous = json.loads((reg.ROOT / "frontend/src/app/data/nliValidationReport.json").read_text())
    assert report["protocol"] == reg.PROTOCOL
    assert report["input_sha256"] == historical.DATASET_SHA256 | {"fictional_challenge": reg.CHALLENGE_SHA}
    assert report["selection_sha256"] == reg.SELECTION_SHA
    assert report["adapter"]["sha256"] == reg.ADAPTER_SHA
    assert reg.validate_artifact(reg.ADAPTER).is_file()
    assert report["rows"] == {"xnli_calibration": 120, "xnli_held_out": 300, "nan_nli": 258,
                              "indic_mr": 150, "fictional_contrast": 72}
    assert report["models"]["frozen"]["temperature"] == previous["temperature"]["value"]
    for dataset in reg.EXTERNAL:
        result = report["models"]["frozen"]["datasets"][dataset]
        assert result["top1"]["overall"]["confusion_matrix"] == previous[dataset]["neural_top1"]["overall"]["confusion_matrix"]
        assert result["runtime_gate"]["overall"]["confusion_matrix"] == previous[dataset]["neural_runtime_gate"]["overall"]["confusion_matrix"]
    assert not report["production_model_changed"] and not report["protocol_details"]["risk_sweep_used_to_select_policy"]
    encoded = json.dumps(report)
    assert '"premise":' not in encoded and '"hypothesis":' not in encoded


def test_metrics_paired_comparisons_and_sweep_consistency():
    report = read_report()
    for model in report["models"].values():
        assert model["temperature_fit_pairs"] == 120
        for name, d in model["datasets"].items():
            assert d["pairs"] == report["rows"][name]
            for key in ("top1", "runtime_gate", "experimental_calibrated_gate"):
                if d[key] is None:
                    assert name in ("indic_mr", "fictional_contrast") and key == "experimental_calibrated_gate"
                    continue
                m = d[key]["overall"]
                matrix = m["confusion_matrix"]
                assert sum(sum(row.values()) for row in matrix.values()) == m["total"] == d["pairs"]
                assert sum(matrix[label][label] for label in reg.LABELS) == m["correct"]
                assert m["decided"] + m["unresolved"] == m["total"]
                assert m["false_support"] == matrix["contradiction"]["entailment"]
            if name in ("indic_mr", "fictional_contrast"):
                assert d["temperature_calibration"] is None and d["calibrated_risk_sweep"] is None
            for key in ("raw_risk_sweep", "calibrated_risk_sweep"):
                points = d[key]
                if points is None:
                    continue
                assert [p["threshold"] for p in points] == list(reg.SWEEP)
                assert [p["decided"] for p in points] == sorted((p["decided"] for p in points), reverse=True)
                assert all(p["accuracy_when_decided"] is None if not p["decided"] else p["accuracy_when_decided"] == p["correct"] / p["decided"] for p in points)
                gate = d["runtime_gate" if key == "raw_risk_sweep" else "experimental_calibrated_gate"]["overall"]
                fixed = next(p for p in points if p["threshold"] == .85)
                assert fixed["decided"] == gate["decided"] and fixed["false_support"] == gate["false_support"]
    for name, modes in report["paired_comparison"].items():
        for mode, c in modes.items():
            assert sum(c.values()) == report["rows"][name]
            assert c["both_correct"] + c["frozen_only"] == report["models"]["frozen"]["datasets"][name][mode]["overall"]["correct"]
            assert c["both_correct"] + c["adapted_only"] == report["models"]["adapted"]["datasets"][name][mode]["overall"]["correct"]


def test_screen_cannot_be_passed_by_abstaining_and_matches_report():
    report = read_report()
    assert reg.screen(report["models"]["frozen"], report["models"]["adapted"]) == report["promotion_screen"]
    assert not report["promotion_screen"]["passed_research_screen"]
    assert report["promotion_screen"]["decision"] == "retain_frozen_runtime"
    fake = copy.deepcopy(report["models"]["frozen"])
    for d in fake["datasets"].values():
        m = d["runtime_gate"]["overall"]
        m.update(coverage=0, false_support=0)
        m["directional"]["precision"] = None
    assert not reg.screen(report["models"]["frozen"], fake)["passed_research_screen"]
