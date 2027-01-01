"""Phase 16: pinned frozen vs v1 adapter external regression, offline inference.

Public held-out-by-protocol samples previously evaluated with the frozen model,
separate temperature fitting, and a fixed authored fictional contrast suite.
Outputs aggregate metrics only; never trains or promotes an adapter.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import math
import os
from pathlib import Path
import platform

import train_originx_nli as training
import validate_nli as benchmark

ROOT = training.ROOT
BASE = training.BASE
ADAPTER = ROOT / "backend/model_adapters/originx-nli-v1"
CHALLENGE = ROOT / "datasets/originx_nli_challenge_v1/challenge.json"
CHALLENGE_SHA = "580be3b46f9960e7ba4150221923e77f304fb588841ebde75baed9777427c45a"
ADAPTER_SHA = "9fdb6d3868f32ed3cdff247ff067ee8a23fa1e7449d33fde3f963da21dca20bd"
PROTOCOL = "originx-nli-external-regression-v1"
LABELS = training.LABELS
LANGUAGES = ("en", "hi", "mr")
SWEEP = (.50, .60, .70, .80, .85, .90, .95, .99)
MARGIN = .20
EXTERNAL = ("xnli_held_out", "nan_nli", "indic_mr")
# Predeclared conservative research screen; even a pass is NOT deployment approval.
MAX_COVERAGE_DROP = .05
SELECTION_SHA = {
    "xnli_calibration": "255e2e79546e846372d85df00343e64b76c18231e768b2ae9ff7cf8da8f34089",
    "xnli_held_out": "08d7878bc665283c33dedc0d68d6a60a6266781de88222d87a2360284395370f",
    "nan_nli": "1f9018b522231abe6dd78ccdc1c894864b38c5eb97b16c89c4a32df12f7a29e7",
    "indic_mr": "055078ba6c2e4b3b3b5344739ac95cc1976daaa3792a66187c30a878f16c0dec",
}


def selection_sha(cases):
    return benchmark.stable_hash(json.dumps([(r["id"], r["group"], r["language"]) for r in cases]))


def load_challenge(path=CHALLENGE):
    if benchmark.file_sha(path) != CHALLENGE_SHA:
        raise ValueError("Fictional challenge differs from predeclared fixture.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["version"] != "originx-fictional-contrast-v1" or len(data["groups"]) != 8:
        raise ValueError("Unexpected fictional challenge structure.")
    rows, groups = [], set()
    for g in data["groups"]:
        if g["id"] in groups or set(g["premise"]) != set(LANGUAGES) or set(g["claims"]) != set(LABELS):
            raise ValueError("Malformed challenge group.")
        groups.add(g["id"])
        for label in LABELS:
            if set(g["claims"][label]) != set(LANGUAGES):
                raise ValueError("Missing challenge translation.")
            for lang in LANGUAGES:
                row = benchmark.make_pair(f'{g["id"]}-{label}-{lang}', g["id"], lang,
                                          label, g["premise"][lang], g["claims"][label][lang])
                if lang != "en" and not all(any("\u0900" <= ch <= "\u097f" for ch in row[key]) for key in ("premise", "hypothesis")):
                    raise ValueError("Missing expected Devanagari text.")
                row["category"] = g["category"]
                rows.append(row)
    if len(rows) != 72:
        raise ValueError("Unexpected challenge pair count.")
    return rows


def external_cases(xnli, nan, mr):
    paths = {"xnli_test": xnli, "nan": nan, "indic_mr": mr}
    if {k: benchmark.file_sha(v) for k, v in paths.items()} != benchmark.DATASET_SHA256:
        raise ValueError("External input differs from Phase 11 pinned datasets.")
    cal, test, total = benchmark.select_xnli(xnli)
    n = benchmark.read_nan(nan)
    m, mr_total, dup = benchmark.select_indic_mr(mr)
    if (total, mr_total, dup, len(cal), len(test), len(n), len(m)) != (5010, 5010, 1, 120, 300, 258, 150):
        raise ValueError("Unexpected external protocol row counts.")
    groups = {"xnli_calibration": cal, "xnli_held_out": test, "nan_nli": n, "indic_mr": m}
    if {k: selection_sha(v) for k, v in groups.items()} != SELECTION_SHA:
        raise ValueError("External selection differs from Phase 11.")
    groups["fictional_contrast"] = load_challenge()
    return groups


def validate_artifact(path):
    report = json.loads((path / "training_report.json").read_text(encoding="utf-8"))
    file = path / "adapter.safetensors"
    if (report["protocol"] != training.PROTOCOL or report["hyperparameters"] != training.HP
            or report["dataset"]["manifest_sha256"] != training.DATA_MANIFEST_SHA
            or report["base"]["revision"] != benchmark.REVISION
            or report["base"]["weights_sha256"] != training.WEIGHTS_SHA
            or report["adapter"]["sha256"] != ADAPTER_SHA or benchmark.file_sha(file) != ADAPTER_SHA
            or file.stat().st_size != report["adapter"]["bytes"] or report["selected_epoch"] != 7):
        raise ValueError("Experimental checkpoint provenance does not match Phase 13.")
    return file


def infer(model, tokenizer, cases, torch):
    scores = []
    limit = min(512, int(tokenizer.model_max_length), int(model.config.max_position_embeddings))
    with torch.inference_mode():
        for row in cases:
            if max(len(row["premise"]), len(row["hypothesis"])) > 2000:
                scores.append(None)
                continue
            encoded = tokenizer(row["premise"], row["hypothesis"], truncation=False, return_tensors="pt")
            if encoded["input_ids"].shape[-1] > limit:
                scores.append(None)
                continue
            logits = model(**encoded).logits
            if tuple(logits.shape) != (1, 3):
                raise ValueError("Unexpected NLI logits.")
            values = torch.softmax(logits, dim=-1)[0].tolist()
            if not all(math.isfinite(v) and 0 <= v <= 1 for v in values):
                raise ValueError("Non-finite or invalid classifier scores.")
            scores.append({label: round(value, 6) for label, value in zip(LABELS, values)})
    if any(p is None for p in scores):
        # Fixed evaluation here requires all cases, never silently remove hard inputs.
        raise ValueError("An evaluation input exceeded runtime bounds.")
    return scores


def decide(probabilities, threshold=None):
    if probabilities is None:
        return "unresolved"
    # Sorting same label insertion order as existing runtime (model id2label).
    order = sorted(LABELS, key=lambda x: probabilities[x], reverse=True)
    if threshold is not None and (probabilities[order[0]] < threshold or probabilities[order[0]] - probabilities[order[1]] < MARGIN):
        return "unresolved"
    return order[0]


def compact(metrics):
    return {key: metrics[key] for key in (
        "total", "correct", "decided", "unresolved", "accuracy_counting_unresolved_as_incorrect",
        "coverage", "accuracy_when_decided", "macro_f1", "directional", "confusion_matrix")} | {
        "false_support": metrics["confusion_matrix"]["contradiction"]["entailment"]}


def summarize(cases, predictions):
    result = benchmark.breakdown(cases, predictions)
    return {"overall": compact(result["overall"]),
            "by_language": {lang: compact(m) for lang, m in result["by_language"].items()}}


def risk_sweep(cases, probs):
    result = []
    for threshold in SWEEP:
        decisions = [decide(p, threshold) for p in probs]
        stats = compact(benchmark.classification_metrics(list(zip([r["label"] for r in cases], decisions))))
        result.append({"threshold": threshold, "decided": stats["decided"], "correct": stats["correct"],
                       "coverage": stats["coverage"], "accuracy_when_decided": stats["accuracy_when_decided"],
                       "wrong_directional": stats["directional"]["incorrect"], "false_support": stats["false_support"]})
    return result


def contrast_summary(cases, predictions):
    grouped = defaultdict(list)
    translations = defaultdict(list)
    for row, label in zip(cases, predictions):
        grouped[(row["group"], row["language"])].append((row["label"], label))
        translations[(row["group"], row["label"])].append(label)
    return {"language_triplets_all_correct": sum(all(gold == pred for gold, pred in pairs) for pairs in grouped.values()),
            "language_triplets": len(grouped),
            "translation_families_all_correct": sum(all(pred == gold for pred in preds) for (_, gold), preds in translations.items()),
            "translation_families": len(translations),
            "translation_families_all_same_decided_label": sum(len(set(preds)) == 1 and preds[0] != "unresolved" for preds in translations.values())}


def evaluate_model(groups, scores):
    temperature = benchmark.fit_temperature(groups["xnli_calibration"], scores["xnli_calibration"])
    result = {}
    for name, cases in groups.items():
        raw = scores[name]
        top = [decide(p) for p in raw]
        gate = [decide(p, .85) for p in raw]
        # Transfer only to English negation; Marathi overlaps XNLI and fictional set mixes languages.
        calibrated = ([benchmark.probabilities(p, temperature) for p in raw]
                      if name in ("xnli_calibration", "xnli_held_out", "nan_nli") else None)
        report = {"pairs": len(cases), "top1": summarize(cases, top), "runtime_gate": summarize(cases, gate),
                  "raw_calibration": benchmark.calibration_metrics(cases, raw), "raw_risk_sweep": risk_sweep(cases, raw),
                  "experimental_calibrated_gate": (summarize(cases, [decide(p, .85) for p in calibrated])
                                                    if calibrated is not None else None),
                  "temperature_calibration": benchmark.calibration_metrics(cases, calibrated) if calibrated is not None else None,
                  "calibrated_risk_sweep": risk_sweep(cases, calibrated) if calibrated is not None else None}
        if name == "fictional_contrast":
            report["fictional_contrasts"] = {"top1": contrast_summary(cases, top), "runtime_gate": contrast_summary(cases, gate),
                "by_category": {category: summarize([r for r in cases if r["category"] == category],
                                                  [p for r, p in zip(cases, top) if r["category"] == category])["overall"]
                                for category in sorted({r["category"] for r in cases})}}
        result[name] = report
    return {"temperature": temperature, "temperature_fit_pairs": len(groups["xnli_calibration"]), "datasets": result}


def paired(cases, frozen, adapted, threshold=None):
    if len(cases) != len(frozen) or len(cases) != len(adapted):
        raise ValueError("Paired prediction count mismatch.")
    counts = Counter()
    for r, a, b in zip(cases, frozen, adapted):
        a_correct = decide(a, threshold) == r["label"]
        b_correct = decide(b, threshold) == r["label"]
        counts[("both_correct" if a_correct and b_correct else "frozen_only" if a_correct
                else "adapted_only" if b_correct else "neither_correct")] += 1
    return {k: counts[k] for k in ("both_correct", "frozen_only", "adapted_only", "neither_correct")}


def screen(frozen, adapted):
    checks = {}
    for name in EXTERNAL:
        a, b = frozen["datasets"][name], adapted["datasets"][name]
        ag, bg = a["runtime_gate"]["overall"], b["runtime_gate"]["overall"]
        ap, bp = ag["directional"]["precision"], bg["directional"]["precision"]
        checks[name] = {
            "top1_correct_not_lower": b["top1"]["overall"]["correct"] >= a["top1"]["overall"]["correct"],
            "gated_false_support_not_higher": bg["false_support"] <= ag["false_support"],
            "gated_coverage_drop_at_most_5pp": bg["coverage"] + MAX_COVERAGE_DROP >= ag["coverage"] - 1e-12,
            "gated_directional_precision_not_lower": ap is not None and bp is not None and bp >= ap,
        }
    passed = all(all(x.values()) for x in checks.values())
    return {"passed_research_screen": passed, "checks": checks,
            "decision": "retain_frozen_runtime", "reason": "No promotion without independently reviewed new domain holdout and operational approval; failing any screen check additionally blocks the adapter.",
            "criteria": "On each external diagnostic, no ungated correct-count decrease, no increase in gated contradiction-as-entailment, no >5 percentage-point gated coverage decrease, and no gated directional precision decrease."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--xnli-test", type=Path, required=True)
    p.add_argument("--nan", type=Path, required=True)
    p.add_argument("--indic-mr", type=Path, required=True)
    p.add_argument("--base", type=Path, default=BASE)
    p.add_argument("--adapter", type=Path, default=ADAPTER)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        p.error("New output path required.")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import torch
    import transformers
    import safetensors
    from transformers import AutoTokenizer, AutoModelForSequenceClassification
    from safetensors.torch import load_file
    torch.manual_seed(42)
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    training.verify_base(args.base)
    artifact = validate_artifact(args.adapter)
    groups = external_cases(args.xnli_test, args.nan, args.indic_mr)
    tokenizer = AutoTokenizer.from_pretrained(str(args.base), local_files_only=True, trust_remote_code=False)
    model = AutoModelForSequenceClassification.from_pretrained(
        str(args.base), local_files_only=True, trust_remote_code=False, use_safetensors=True).to("cpu").eval()
    all_scores = {}
    for model_name in ("frozen", "adapted"):
        if model_name == "adapted":
            params = training.attach(model, torch)
            training.restore_adapter(params, load_file(str(artifact)), torch)
        all_scores[model_name] = {}
        for key, cases in groups.items():
            all_scores[model_name][key] = infer(model, tokenizer, cases, torch)
            print(f"{model_name}: scored {key} ({len(cases)} pairs)", flush=True)
    frozen = evaluate_model(groups, all_scores["frozen"])
    adapted = evaluate_model(groups, all_scores["adapted"])
    report = {"protocol": PROTOCOL, "status": "real_local_cpu_regression_completed",
              "scope": "Public sentence-relation diagnostics and fictional authored contrast suite; not misinformation accuracy.",
              "base": {"id": benchmark.MODEL, "revision": benchmark.REVISION, "weights_sha256": training.WEIGHTS_SHA},
              "adapter": {"sha256": ADAPTER_SHA, "selected_epoch": 7, "training_manifest_sha256": training.DATA_MANIFEST_SHA},
              "input_sha256": benchmark.DATASET_SHA256 | {"fictional_challenge": CHALLENGE_SHA},
              "selection_sha256": SELECTION_SHA, "rows": {k: len(v) for k, v in groups.items()},
              "protocol_details": {"runtime_gate_top_score": .85, "runtime_gate_margin": MARGIN,
                                   "temperature_grid": "0.50 to 3.00, step 0.05",
                                   "temperature_fit": "separate predetermined 120 XNLI pairs per model; only NLL selection",
                                   "calibration_transfer": "XNLI held-out and English NaN-NLI only; none for Marathi or fictional multilingual challenge",
                                   "risk_sweep_thresholds": list(SWEEP), "risk_sweep_used_to_select_policy": False},
              "models": {"frozen": frozen, "adapted": adapted},
              "paired_comparison": {key: {"top1": paired(cases, all_scores["frozen"][key], all_scores["adapted"][key]),
                                           "runtime_gate": paired(cases, all_scores["frozen"][key], all_scores["adapted"][key], .85)}
                                    for key, cases in groups.items() if key != "xnli_calibration"},
              "promotion_screen": screen(frozen, adapted), "production_model_changed": False,
              "environment": {"python": platform.python_version(), "torch": str(torch.__version__),
                              "transformers": transformers.__version__, "safetensors": safetensors.__version__, "cpu_threads": 2},
              "limitations": ["Public phase-11 selections are already known; not a fresh blind test.",
                              "Model pretraining overlap not independently audited; XNLI translated Marathi may overlap other XNLI groups.",
                              "Fictional authored challenge and translations have no independent annotation.",
                              "Accuracy and confidence concern NLI relations only, not truth, attribution or live misinformation.",
                              "No training, test-driven threshold selection, external AVeriTeC verdict conversion or deployment changes."]}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    # Compact aggregate: reproducible structure without raw predictions, input text or URLs.
    args.out.write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    for name in EXTERNAL + ("fictional_contrast",):
        print(name, [(m, report["models"][m]["datasets"][name]["top1"]["overall"]["correct"],
                      report["models"][m]["datasets"][name]["runtime_gate"]["overall"]["false_support"])
                     for m in ("frozen", "adapted")], flush=True)
    print("Screen:", report["promotion_screen"], flush=True)


if __name__ == "__main__":
    main()
