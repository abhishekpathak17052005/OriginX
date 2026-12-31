"""Phase 11: pinned public NLI datasets, real local inference, disjoint calibration.

Offline during evaluation; outputs only aggregate metrics and provenance, never pair
texts. The provisional temperature is an experiment, not a runtime policy change.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import statistics
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.contextual_reasoning import contextual_pair
from app.services.evidence_reasoning import reason_pair
from app.services.local_nli import NliUnavailable, score_pairs, verify_manifest_files
from evaluate_labeled_nli import LABELS, RULE_MAP, metrics

PROTOCOL = "originx-nli-validation-v1"
MODEL = "MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli"
REVISION = "0a71e92a985b6e1ad1828cf67ce9c459639c1dca"
LANGUAGES = ("en", "hi")
CAL_PER_LABEL = 20
TEST_PER_LABEL = 50
NAN_COMMIT = "1f84029a53940b675b62ab2b60980d4cae26eb78"
INDIC_REVISION = "7092c27872e919f31d0496fb8b9c47bd2cba3f6c"
INDIC_PER_LABEL = 50
DIRECTIONAL = {"entailment", "contradiction"}
THRESHOLDS = (0.85, 0.20)


def file_sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def stable_hash(value):
    return hashlib.sha256(f"{PROTOCOL}\0{value}".encode()).hexdigest()


def read_csv(path, delimiter):
    path = Path(path)
    if path.stat().st_size > 128 * 1024 * 1024:
        raise ValueError("Dataset larger than 128 MiB.")
    with path.open(encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.DictReader(f, delimiter=delimiter), 1):
            if i > 150_000 or None in row:
                raise ValueError("Malformed or oversized dataset.")
            yield i, row


def make_pair(row_id, group, language, label, premise, hypothesis):
    if not all(isinstance(x, str) and x.strip() for x in (row_id, group, premise, hypothesis)) or label not in LABELS:
        raise ValueError("Invalid labeled sentence pair.")
    return dict(id=row_id, group=group, language=language, label=label, premise=premise, hypothesis=hypothesis)


def select_xnli(path, cal_per_label=CAL_PER_LABEL, test_per_label=TEST_PER_LABEL):
    """Select matching en/hi translations, with entire prompt groups in one split."""
    if not 1 <= cal_per_label <= 100 or not 1 <= test_per_label <= 100:
        raise ValueError("Invalid per-label sample bound.")
    translations = defaultdict(dict)
    for _, row in read_csv(path, "\t"):
        lang = row.get("language")
        if lang not in LANGUAGES:
            continue
        pair = make_pair(row["pairID"], row["promptID"], lang, row["gold_label"], row["sentence1"], row["sentence2"])
        if lang in translations[pair["id"]]:
            raise ValueError("Duplicate XNLI translation identifier.")
        translations[pair["id"]][lang] = pair
    buckets = defaultdict(list)
    for pair_id, pair in translations.items():
        if set(pair) != set(LANGUAGES) or len({(r["group"], r["label"]) for r in pair.values()}) != 1:
            raise ValueError("Missing or mismatched XNLI translations.")
        ref = pair["en"]
        # Prompt group includes the shared premise across translations/hypotheses.
        split = "calibration" if int(stable_hash("group:" + ref["group"])[:8], 16) % 10 < 4 else "test"
        buckets[(split, ref["label"])].append((stable_hash("pair:" + pair_id), pair))
    groups = {}
    for split, count in (("calibration", cal_per_label), ("test", test_per_label)):
        selected = []
        for label in LABELS:
            candidates = sorted(buckets[(split, label)], key=lambda x: x[0])
            if len(candidates) < count:
                raise ValueError(f"Insufficient {split} pairs for {label}.")
            for _, pair in candidates[:count]:
                selected.extend(pair[lang] for lang in LANGUAGES)
        groups[split] = selected
    cal, test = groups["calibration"], groups["test"]
    if {r["group"] for r in cal} & {r["group"] for r in test}:
        raise ValueError("Overlapping prompt groups.")
    # Do not silently remove exact sentence duplicates across splits.
    for key in ("premise", "hypothesis"):
        if {(r["language"], r[key]) for r in cal} & {(r["language"], r[key]) for r in test}:
            raise ValueError("Overlapping sentences between splits.")
    return cal, test, len(translations)


def read_nan(path):
    result, seen = [], set()
    for index, row in read_csv(path, ","):
        pair = make_pair(str(index), str(index), "en", row["label"], row["premise"], row["hypothesis"])
        key = (pair["premise"], pair["hypothesis"])
        if key in seen:
            raise ValueError("Duplicate NaN-NLI sentence pair.")
        seen.add(key)
        result.append(pair)
    if not result or set(r["label"] for r in result) != set(LABELS):
        raise ValueError("NaN-NLI requires all three labels.")
    return result


def select_indic_mr(path, per_label=INDIC_PER_LABEL):
    """Machine-translated Marathi diagnostic; no held-out calibration claim."""
    if not 1 <= per_label <= 100 or Path(path).stat().st_size > 128 * 1024 * 1024:
        raise ValueError("Invalid IndicXNLI diagnostic size.")
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = data["test"]
    if not isinstance(rows, list) or len(rows) > 150_000:
        raise ValueError("Invalid IndicXNLI test rows.")
    names = ("entailment", "neutral", "contradiction")
    buckets = defaultdict(list)
    seen = set()
    duplicates = 0
    for index, row in enumerate(rows, 1):
        if type(row["label"]) is not int or not 0 <= row["label"] < 3:
            raise ValueError("Invalid IndicXNLI label.")
        pair = make_pair(str(index), str(index), "mr", names[row["label"]], row["premise"], row["hypothesis"])
        if not all(any("\u0900" <= c <= "\u097f" for c in pair[key]) for key in ("premise", "hypothesis")):
            raise ValueError("IndicXNLI pair lacks expected Devanagari text.")
        key = (pair["premise"], pair["hypothesis"])
        duplicates += key in seen
        seen.add(key)
        buckets[pair["label"]].append((stable_hash("indic-mr:" + str(index)), pair))
    if any(len(buckets[label]) < per_label for label in LABELS):
        raise ValueError("Insufficient IndicXNLI rows for stratified sample.")
    cases = [pair for label in LABELS for _, pair in sorted(buckets[label], key=lambda x:x[0])[:per_label]]
    return cases, len(rows), duplicates


def classification_metrics(gold_predictions):
    report = metrics(gold_predictions)
    for label, counts in report["per_label"].items():
        p, r = counts["precision"], counts["recall"]
        counts["f1"] = 2 * p * r / (p + r) if p is not None and r is not None and p + r else 0.0
    report["macro_f1"] = statistics.mean(x["f1"] for x in report["per_label"].values())
    directional = [(gold, pred) for gold, pred in gold_predictions if pred in DIRECTIONAL]
    correct = sum(gold == pred for gold, pred in directional)
    report["directional"] = {"predictions": len(directional), "correct": correct,
                             "incorrect": len(directional) - correct,
                             "precision": correct / len(directional) if directional else None}
    return report


def breakdown(cases, predictions):
    if len(cases) != len(predictions):
        raise ValueError("Prediction count differs from evaluated cases.")
    pairs = [(r["label"], pred) for r, pred in zip(cases, predictions)]
    return {"overall": classification_metrics(pairs),
            "by_language": {lang: classification_metrics([pair for r, pair in zip(cases, pairs) if r["language"] == lang])
                            for lang in sorted({r["language"] for r in cases})}}


def probabilities(scores, temperature=1.0):
    if not math.isfinite(temperature) or temperature <= 0 or set(scores) != set(LABELS):
        raise ValueError("Invalid temperature or score labels.")
    if not all(isinstance(v, (int, float)) and math.isfinite(v) and 0 <= v <= 1 for v in scores.values()) or not math.isclose(sum(scores.values()), 1, abs_tol=2e-5):
        raise ValueError("Invalid classifier probability vector.")
    # Reconstruct log probabilities from six-decimal public adapter output.
    logits = {k: math.log(max(scores[k], 1e-8)) / temperature for k in LABELS}
    high = max(logits.values())
    exp = {k: math.exp(v - high) for k, v in logits.items()}
    return {k: v / sum(exp.values()) for k, v in exp.items()}


def choose(scores, selective=True):
    if scores is None:
        return "unresolved"
    order = sorted(LABELS, key=lambda k: scores[k], reverse=True)
    if selective and (scores[order[0]] < THRESHOLDS[0] or scores[order[0]] - scores[order[1]] < THRESHOLDS[1]):
        return "unresolved"
    return order[0]


def calibration_metrics(cases, scores):
    observed = [(row["label"], probs) for row, probs in zip(cases, scores) if probs is not None]
    if not observed:
        raise ValueError("No scored pairs for calibration.")
    bins = [[] for _ in range(10)]
    nll, brier = [], []
    for gold, p in observed:
        nll.append(-math.log(max(p[gold], 1e-12)))
        brier.append(sum((p[label] - (label == gold)) ** 2 for label in LABELS))
        conf = max(p.values())
        bins[min(9, int(conf * 10))].append((conf, int(choose(p, False) == gold)))
    details = []
    for i, bucket in enumerate(bins):
        details.append({"lower": i / 10, "upper": (i + 1) / 10, "count": len(bucket),
                        "mean_confidence": statistics.mean(x[0] for x in bucket) if bucket else None,
                        "accuracy": statistics.mean(x[1] for x in bucket) if bucket else None})
    ece = sum(b["count"] * abs(b["mean_confidence"] - b["accuracy"]) for b in details if b["count"]) / len(observed)
    return {"scored_pairs": len(observed), "nll": statistics.mean(nll), "brier_multiclass": statistics.mean(brier),
            "ece_10_equal_width_bins": ece, "bins": details}


def fit_temperature(cases, scores):
    # Fixed grid, fitted only on the calibration subset and never on evaluation labels.
    values = [(row["label"], probs) for row, probs in zip(cases, scores) if probs is not None]
    if not values:
        raise ValueError("No pairs available to fit temperature.")
    grid = [i / 20 for i in range(10, 61)]
    return min(grid, key=lambda t: (statistics.mean(-math.log(max(probabilities(p, t)[gold], 1e-12)) for gold, p in values), abs(t - 1)))


def infer(cases, model_identity):
    raw, runtime_predictions, durations = [], [], []
    for i, row in enumerate(cases, 1):
        if max(len(row["premise"]), len(row["hypothesis"])) > 2000:
            raw.append(None)
            runtime_predictions.append("unresolved")
            continue
        start = perf_counter()
        report = score_pairs(row["hypothesis"], [row["premise"]])
        durations.append((perf_counter() - start) * 1000)
        if (report["model"], report["revision"]) != model_identity or len(report["rows"]) != 1:
            raise ValueError("Unexpected model identity or row count.")
        result = report["rows"][0]
        scores = result["scores"]
        raw.append(probabilities(scores) if scores is not None else None)
        runtime_predictions.append(result["prediction"] or "unresolved")
        if i % 100 == 0:
            print(f"Scored {i}/{len(cases)} pairs", file=sys.stderr, flush=True)
    if not durations:
        raise ValueError("No eligible inference calls.")
    durations.sort()
    return raw, runtime_predictions, {"calls": len(durations), "median_ms": statistics.median(durations),
        "p95_ms_nearest_rank": durations[math.ceil(len(durations) * 0.95) - 1],
        "mean_ms": statistics.mean(durations), "total_ms": sum(durations)}


def evaluate_group(cases, raw, runtime_predictions, temperature, latency):
    calibrated = [probabilities(p, temperature) if p is not None else None for p in raw] if temperature is not None else None
    baseline = [RULE_MAP[reason_pair(r["hypothesis"], r["premise"])["label"]] for r in cases]
    contextual = [RULE_MAP[contextual_pair(r["hypothesis"], r["premise"])["label"]] for r in cases]
    raw_top = [choose(p, False) for p in raw]
    calibrated_gate = [choose(p) for p in calibrated] if calibrated is not None else None
    agreement = [a if a in DIRECTIONAL and a == b else "unresolved" for a, b in zip(contextual, runtime_predictions)]
    return {"pairs": len(cases), "gold_counts": dict(Counter(r["label"] for r in cases)),
        "selection_sha256": stable_hash(json.dumps([(r["id"], r["group"], r["language"]) for r in cases])),
        "baseline": breakdown(cases, baseline), "contextual": breakdown(cases, contextual),
        "neural_top1": breakdown(cases, raw_top), "neural_runtime_gate": breakdown(cases, runtime_predictions),
        "experimental_calibrated_gate": breakdown(cases, calibrated_gate) if calibrated_gate is not None else None,
        "experimental_directional_agreement": breakdown(cases, agreement),
        "raw_calibration": calibration_metrics(cases, raw), "temperature_calibration": calibration_metrics(cases, calibrated) if calibrated is not None else None,
        "warm_latency": latency}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xnli-test", type=Path, required=True, help="Original XNLI 1.0 xnli.test.tsv, not its training/dev set.")
    parser.add_argument("--nan", type=Path, required=True, help="Original NaN-NLI data/nan.csv")
    parser.add_argument("--indic-mr", type=Path, required=True, help="Original IndicXNLI forward/test/xnli_mr.json")
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=2, choices=range(1, 9))
    args = parser.parse_args()
    try:
        # Require canonical local datasets and reviewed model; reject substitute files.
        input_fingerprints = {"xnli_test": file_sha(args.xnli_test), "nan": file_sha(args.nan), "indic_mr": file_sha(args.indic_mr)}
        if input_fingerprints != DATASET_SHA256:
            raise ValueError("Dataset fingerprint differs from the pinned public release.")
        cal_cases, test_cases, total = select_xnli(args.xnli_test)
        nan_cases = read_nan(args.nan)
        mr_cases, mr_total, mr_duplicates = select_indic_mr(args.indic_mr)
        if total != 5010 or len(nan_cases) != 258 or mr_total != 5010:
            raise ValueError("Unexpected public dataset row count.")
        if input_fingerprints != {"xnli_test": file_sha(args.xnli_test), "nan": file_sha(args.nan), "indic_mr": file_sha(args.indic_mr)}:
            raise ValueError("Dataset changed during loading.")
        directory = args.model_dir.expanduser().resolve()
        manifest = json.loads((directory / "originx-nli.json").read_text(encoding="utf-8"))
        if (manifest["model"], manifest["revision"]) != (MODEL, REVISION) or not manifest.get("files"):
            raise ValueError("Expected provisioned pinned model with file inventory.")
        verify_manifest_files(directory, manifest)
        operational_files = {k: v for k, v in manifest["files"].items() if k not in {"README.md", "LICENSE"}}
        if operational_files != MODEL_FILES_SHA256:
            raise ValueError("Model/tokenizer inputs differ from the pinned release fingerprints.")
        os.environ.update(EVIDENCE_NLI_MODEL_DIR=str(directory), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
        import torch
        import transformers
        torch.set_num_threads(args.threads)
        torch.set_num_interop_threads(1)
        cold_start = perf_counter()
        warmup = score_pairs("The fictional library opens on Monday.", ["The fictional library opens on Monday."])
        cold_ms = (perf_counter() - cold_start) * 1000
        identity = (warmup["model"], warmup["revision"])
        if identity != (MODEL, REVISION) or warmup["rows"][0]["scores"] is None:
            raise ValueError("Unexpected or unscored warmup.")
        cal_raw, cal_preds, cal_latency = infer(cal_cases, identity)
        temp = fit_temperature(cal_cases, cal_raw)
        test_raw, test_preds, test_latency = infer(test_cases, identity)
        nan_raw, nan_preds, nan_latency = infer(nan_cases, identity)
        mr_raw, mr_preds, mr_latency = infer(mr_cases, identity)
        runtime = {"torch": torch.__version__, "transformers": transformers.__version__, "python": platform.python_version(),
                   "platform": platform.system(), "machine": platform.machine(), "threads": args.threads,
                   "cold_start_and_first_pair_ms": cold_ms}
        try:
            import resource
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            runtime["peak_process_rss_mib"] = peak / (1024 ** 2 if sys.platform == "darwin" else 1024)
        except ImportError:
            runtime["peak_process_rss_mib"] = None
        report = {"protocol": PROTOCOL, "status": "real_local_inference_completed", "scope": "Public NLI sentence-pair benchmarks; not factual verification or misinformation accuracy.",
            "model": {"id": MODEL, "revision": REVISION, "weights_sha256": manifest["files"]["model.safetensors"], "inference_files_sha256": operational_files},
            "datasets": {"xnli_test": {"source": "https://github.com/facebookresearch/XNLI", "sha256": input_fingerprints["xnli_test"], "available_parallel_pairs": total},
                         "nan_nli": {"source": "https://github.com/joey234/nan-nli", "revision": NAN_COMMIT, "sha256": input_fingerprints["nan"], "all_pairs": len(nan_cases)},
                         "indic_mr": {"source": "https://huggingface.co/datasets/Divyanshu/indicxnli", "revision": INDIC_REVISION, "sha256": input_fingerprints["indic_mr"], "available_pairs": mr_total, "duplicate_text_pairs": mr_duplicates, "per_label": INDIC_PER_LABEL, "scope": "Machine-translated XNLI; underlying pair overlap with the English/Hindi calibration and test subsets is possible. No calibrated Marathi score is reported."}},
            "selection": {"languages": LANGUAGES, "calibration_per_label_per_language": CAL_PER_LABEL, "test_per_label_per_language": TEST_PER_LABEL,
                          "grouping": "promptID hash; matching en/hi translations kept together; 40% calibration candidate groups, 60% test candidate groups; hash-ranked stratified samples",
                          "training_overlap": "Model card reports XNLI dev and MNLI train training; original XNLI test is used here. NaN-NLI labels are externally authored; additional training overlap was not independently audited."},
            "temperature": {"value": temp, "grid": "0.50–3.00 by 0.05", "fitted_on": "XNLI test release calibration subset only", "deployed": False},
            "runtime_gate": {"top_score": THRESHOLDS[0], "margin": THRESHOLDS[1]}, "runtime": runtime,
            "xnli_calibration": evaluate_group(cal_cases, cal_raw, cal_preds, temp, cal_latency),
            "xnli_held_out": evaluate_group(test_cases, test_raw, test_preds, temp, test_latency),
            "nan_nli": evaluate_group(nan_cases, nan_raw, nan_preds, temp, nan_latency),
            "indic_mr": evaluate_group(mr_cases, mr_raw, mr_preds, None, mr_latency)}
        output = args.output.expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        tmp = output.with_suffix(output.suffix + ".tmp")
        tmp.write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
        os.replace(tmp, output)
        print(f"Completed real local inference on {len(cal_cases) + len(test_cases) + len(nan_cases) + len(mr_cases)} pairs. Aggregate report written.")
    except (NliUnavailable, OSError, ValueError, KeyError, ImportError, csv.Error) as exc:
        parser.exit(2, f"Validation incomplete ({type(exc).__name__}): {exc}\nNo new result published.\n")


# Original dataset/weight SHA-256 identities, recorded prior to evaluation.
DATASET_SHA256 = {"xnli_test": "22f944b571ebaa1762d962288f82b3415758ca0a5f67f5c9b5d85b724d9753ba",
                  "nan": "533cd0a169662834a5bcbb6c064472e52b549424f43164cd7eabc087bfd6e89c",
                  "indic_mr": "2994d1068fc0928af02bac765892793ab7e568b089670cee3ee71757742d7419"}
MODEL_FILES_SHA256 = {
    "model.safetensors": "91b323ccf247ec1e3b5925d566230bae7c52de8147e6062b42e250089a3fc80b",
    "config.json": "79862295be1538a947e0f56d495ef8d658c3eaebcfb42c7ad96229d195ca745d",
    "tokenizer.json": "098c131bb4423163db239755e309facaa6850059f850f9f3d88a78344a4b631c",
    "sentencepiece.bpe.model": "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
    "special_tokens_map.json": "06e405a36dfe4b9604f484f6a1e619af1a7f7d09e34a8555eb0b77b66318067f",
    "tokenizer_config.json": "86139ce1f39e814bcdb99a6fe30c0c4983911508aad07417e616d994fb74eb25",
}


if __name__ == "__main__":
    main()
