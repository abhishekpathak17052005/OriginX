"""Fixed research-release screen; selection/calibration only on designated data."""
from __future__ import annotations

from validate_nli import LABELS, calibration_metrics, classification_metrics, choose, fit_temperature, probabilities

LANGUAGES = ("en", "hi", "mr")
# Conservative project engineering gates, not empirically certified standards.
THRESHOLDS = {
    "minimum_top1_macro_f1": .80,
    "minimum_directional_precision": .95,
    "minimum_correct_directional_recall": .50,
    "maximum_contradiction_as_entailment_rate": .02,
    "minimum_decision_coverage": .50,
    "maximum_ece": .10,
    "minimum_scored_fraction": .95,
}
MIN_CAL_PER_LABEL = 30
MIN_TEST_PER_LABEL = 100
MIN_EVENT_GROUPS_PER_LANGUAGE = 30
MIN_EVENT_GROUPS_PER_LABEL = 20


def evaluate_slice(calibration, cal_scores, heldout, test_scores):
    if not calibration or not heldout or len(calibration) != len(cal_scores) or len(heldout) != len(test_scores):
        raise ValueError("Missing or mismatched calibration/heldout results.")
    cal_scored = sum(p is not None for p in cal_scores)
    temperature = fit_temperature(calibration, cal_scores) if cal_scored else None
    raw = classification_metrics([(r["label"], choose(s, False)) for r, s in zip(heldout, test_scores)])
    raw_gate = classification_metrics([(r["label"], choose(s)) for r, s in zip(heldout, test_scores)])
    calibrated = [probabilities(p, temperature) if p is not None and temperature is not None else None for p in test_scores]
    gated = classification_metrics([(r["label"], choose(s)) for r, s in zip(heldout, calibrated)])
    cal_metrics = calibration_metrics(heldout, calibrated) if any(p is not None for p in calibrated) else None
    matrix = gated["confusion_matrix"]
    gold_directional = sum(sum(matrix[label].values()) for label in ("entailment", "contradiction"))
    gold_contradictions = sum(matrix["contradiction"].values())
    correct = gated["directional"]["correct"]
    precision = gated["directional"]["precision"]
    recall = correct / gold_directional if gold_directional else None
    false_supports = matrix["contradiction"]["entailment"]
    false_support_rate = false_supports / gold_contradictions if gold_contradictions else None
    scored_fraction = sum(p is not None for p in calibrated) / len(heldout)
    cal_scored_fraction = cal_scored / len(calibration)
    ece = cal_metrics["ece_10_equal_width_bins"] if cal_metrics else None
    values = {
        "top1_macro_f1": raw["macro_f1"], "top1_correct": raw["correct"], "gated_directional_precision": precision,
        "gated_correct_directional_recall": recall, "gated_false_support_rate": false_support_rate,
        "gated_false_support_count": false_supports, "gated_decision_coverage": gated["coverage"],
        "gated_directional_leads": gated["directional"]["predictions"], "gated_wrong_directional": gated["directional"]["incorrect"],
        "heldout_calibrated_ece": ece, "score_fraction": scored_fraction, "calibration_score_fraction": cal_scored_fraction,
    }
    checks = {
        "top1_macro_f1": values["top1_macro_f1"] >= THRESHOLDS["minimum_top1_macro_f1"],
        "directional_precision": precision is not None and precision >= THRESHOLDS["minimum_directional_precision"],
        "correct_directional_recall": recall is not None and recall >= THRESHOLDS["minimum_correct_directional_recall"],
        "false_support_rate": false_support_rate is not None and false_support_rate <= THRESHOLDS["maximum_contradiction_as_entailment_rate"],
        "decision_coverage": values["gated_decision_coverage"] >= THRESHOLDS["minimum_decision_coverage"],
        "calibration_ece": ece is not None and ece <= THRESHOLDS["maximum_ece"],
        "score_fraction": min(scored_fraction, cal_scored_fraction) >= THRESHOLDS["minimum_scored_fraction"],
    }
    return {
        "calibration_pairs": len(calibration), "heldout_pairs": len(heldout), "temperature": temperature,
        "metrics": values, "checks": checks, "passes_metrics": all(checks.values()),
        "raw_gate": {"correct": raw_gate["correct"], "coverage": raw_gate["coverage"], "directional": raw_gate["directional"],
                     "false_support": raw_gate["confusion_matrix"]["contradiction"]["entailment"]},
        "calibrated_confusion": matrix,
    }


def no_regression(frozen, candidate):
    f, c = frozen["metrics"], candidate["metrics"]
    fp, cp = f["gated_directional_precision"], c["gated_directional_precision"]
    return {
        "top1_not_lower": c["top1_correct"] >= f["top1_correct"],
        "precision_not_lower": fp is not None and cp is not None and cp >= fp,
        "false_supports_not_higher": c["gated_false_support_count"] <= f["gated_false_support_count"],
        "coverage_drop_at_most_5pp": c["gated_decision_coverage"] + .05 >= f["gated_decision_coverage"] - 1e-12,
    }


def external_raw_screen(rows, frozen_scores, candidate_scores):
    if not rows or len(rows) != len(frozen_scores) or len(rows) != len(candidate_scores):
        raise ValueError("Invalid external comparison.")
    def summary(scores):
        top = classification_metrics([(r["label"], choose(p, False)) for r,p in zip(rows,scores)])
        gate = classification_metrics([(r["label"], choose(p)) for r,p in zip(rows,scores)])
        return {"top1_correct": top["correct"], "coverage": gate["coverage"],
                "directional_precision": gate["directional"]["precision"], "false_support": gate["confusion_matrix"]["contradiction"]["entailment"]}
    f,c = summary(frozen_scores),summary(candidate_scores)
    return {"pairs":len(rows),"frozen":f,"candidate":c,"checks":{
        "top1_not_lower": c["top1_correct"] >= f["top1_correct"],
        "precision_not_lower": f["directional_precision"] is not None and c["directional_precision"] is not None and c["directional_precision"] >= f["directional_precision"],
        "false_supports_not_higher": c["false_support"] <= f["false_support"],
        "coverage_drop_at_most_5pp": c["coverage"] + .05 >= f["coverage"] - 1e-12,
    }}
