"""Offline, fixed-protocol OriginX v1 low-rank NLI adaptation. No production changes."""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import platform
import random
from time import perf_counter

from validate_nli import MODEL, REVISION, breakdown, classification_metrics, file_sha
from app.services.local_nli import verify_manifest_files

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "datasets/originx_claim_evidence_v1"
BASE = ROOT / "backend/models/phase11-nli"
DATA_MANIFEST_SHA = "29bce58d4da606f3388201d28b87c0bed052f83e7cfff1017e478b4e3f97b6ab"
WEIGHTS_SHA = "91b323ccf247ec1e3b5925d566230bae7c52de8147e6062b42e250089a3fc80b"
BASE_FILE_HASHES = {
    "model.safetensors": WEIGHTS_SHA,
    "config.json": "79862295be1538a947e0f56d495ef8d658c3eaebcfb42c7ad96229d195ca745d",
    "tokenizer.json": "098c131bb4423163db239755e309facaa6850059f850f9f3d88a78344a4b631c",
    "sentencepiece.bpe.model": "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
    "tokenizer_config.json": "86139ce1f39e814bcdb99a6fe30c0c4983911508aad07417e616d994fb74eb25",
    "special_tokens_map.json": "06e405a36dfe4b9604f484f6a1e619af1a7f7d09e34a8555eb0b77b66318067f",
}
LABELS = ("entailment", "neutral", "contradiction")
TARGETS = tuple(f"roberta.encoder.layer.{layer}.attention.self.{name}"
                for layer in (4, 5) for name in ("query", "value"))
HP = {"seed": 42, "epochs": 8, "batch_size": 12, "rank": 4,
      "alpha": 8, "learning_rate": 0.001, "weight_decay": 0.01, "cpu_threads": 2,
      "dropout": "disabled", "max_tokens": 512}
PROTOCOL = "originx-v1-lora-fixed-2027-01"
SELECT = "Highest validation ungated macro F1; ties: fewer gated contradiction-to-entailment errors, then earliest epoch."


def manifest():
    path = DATA / "manifest.json"
    if file_sha(path) != DATA_MANIFEST_SHA:
        raise ValueError("Dataset manifest differs from pinned v1.")
    return json.loads(path.read_text(encoding="utf-8"))


def read_split(split, meta, seen_groups, seen_families):
    path = DATA / f"{split}.jsonl"
    if file_sha(path) != meta["file_sha256"][path.name]:
        raise ValueError("Dataset split hash mismatch.")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    groups, families = {r["group_id"] for r in rows}, {r["family_id"] for r in rows}
    if groups & seen_groups or families & seen_families:
        raise ValueError("Cross-split source or claim family overlap.")
    if (len(rows) != meta["splits"][split]["rows"]
            or groups != set(meta["splits"][split]["groups"])
            or len({r["id"] for r in rows}) != len(rows)
            or any(r["split"] != split or r["label"] not in LABELS
                   or r["language"] not in ("en", "hi", "mr") for r in rows)):
        raise ValueError("Invalid split contents.")
    seen_groups.update(groups)
    seen_families.update(families)
    return rows


def verify_base(path):
    meta = json.loads((path / "originx-nli.json").read_text(encoding="utf-8"))
    if (meta["model"], meta["revision"], meta["id2label"]) != (
            MODEL, REVISION, {str(i): label for i, label in enumerate(LABELS)}):
        raise ValueError("Unexpected base model identity.")
    if any(meta.get("files", {}).get(name) != sha for name, sha in BASE_FILE_HASHES.items()):
        raise ValueError("Base model differs from pinned loader files.")
    if not set(meta["files"]) <= set(BASE_FILE_HASHES) | {"README.md", "LICENSE"}:
        raise ValueError("Unexpected base loader file.")
    verify_manifest_files(path, meta)


def attach(model, torch):
    class LowRankLinear(torch.nn.Module):
        def __init__(self, original):
            super().__init__()
            self.base = original
            self.A = torch.nn.Parameter(torch.empty(HP["rank"], original.in_features))
            self.B = torch.nn.Parameter(torch.zeros(original.out_features, HP["rank"]))
            torch.nn.init.normal_(self.A, std=0.02)

        def forward(self, x):
            linear = torch.nn.functional.linear
            return self.base(x) + linear(linear(x, self.A), self.B) * (HP["alpha"] / HP["rank"])

    model.requires_grad_(False)
    for target in TARGETS:
        parent, name = target.rsplit(".", 1)
        module = model.get_submodule(parent)
        original = getattr(module, name)
        if not isinstance(original, torch.nn.Linear):
            raise ValueError("Unexpected transformer architecture.")
        setattr(module, name, LowRankLinear(original))
    model.classifier.out_proj.requires_grad_(True)
    model.eval()  # No dropout; gradients remain enabled for adapter parameters only.
    return {name: p for name, p in model.named_parameters() if p.requires_grad}


def expected_names():
    return {f"{target}.{name}" for target in TARGETS for name in ("A", "B")} | {
        "classifier.out_proj.weight", "classifier.out_proj.bias"}


def restore_adapter(params, tensors, torch):
    if set(params) != expected_names() or set(tensors) != set(params):
        raise ValueError("Unexpected adapter tensor keys.")
    with torch.no_grad():
        for name, p in params.items():
            value = tensors[name]
            if value.shape != p.shape or value.dtype != p.dtype or not torch.isfinite(value).all():
                raise ValueError("Invalid adapter tensor.")
            p.copy_(value)


def encode(tokenizer, rows, torch):
    if any(max(len(r["premise"]), len(r["hypothesis"])) > 2000 for r in rows):
        raise ValueError("Input above runtime character limit.")
    batch = tokenizer([r["premise"] for r in rows], [r["hypothesis"] for r in rows],
                      padding=True, truncation=False, return_tensors="pt")
    if batch["input_ids"].shape[1] > HP["max_tokens"]:
        raise ValueError("Input above runtime token limit; no truncation.")
    target = torch.tensor([LABELS.index(r["label"]) for r in rows])
    return batch, target


def predict(scores):
    if len(scores) != 3 or not all(math.isfinite(v) and 0 <= v <= 1 for v in scores):
        raise ValueError("Invalid classifier output.")
    scores = [round(v, 6) for v in scores]
    order = sorted(range(3), key=lambda i: scores[i], reverse=True)
    top, runner = order[:2]
    return LABELS[top], LABELS[top] if scores[top] >= .85 and scores[top] - scores[runner] >= .20 else "unresolved"


def evaluate(model, tokenizer, rows, torch):
    top1, gated = [], []
    with torch.inference_mode():
        # Single-pair inference matches the existing runtime, independent of training padding.
        for row in rows:
            batch, _ = encode(tokenizer, [row], torch)
            raw, gate = predict(torch.softmax(model(**batch).logits, dim=-1)[0].tolist())
            top1.append(raw)
            gated.append(gate)

    def summarize(preds):
        out = breakdown(rows, preds)
        out["by_group"] = {group: classification_metrics(
            [(row["label"], p) for row, p in zip(rows, preds) if row["group_id"] == group])
            for group in sorted({r["group_id"] for r in rows})}
        return out

    return {"top1": summarize(top1), "runtime_gate": summarize(gated)}


def compact(result):
    return {mode: {key: value["overall"][key] for key in
                   ("correct", "total", "decided", "macro_f1", "directional")}
            | {"contradiction_as_entailment": value["overall"]["confusion_matrix"]["contradiction"]["entailment"]}
            for mode, value in result.items()}


def selection_key(epoch):
    return (epoch["validation"]["top1"]["macro_f1"],
            -epoch["validation"]["runtime_gate"]["contradiction_as_entailment"],
            -epoch["epoch"])


def frontend_summary(report):
    return {"protocol": report["protocol"], "rows": report["dataset"]["rows"],
            "trainable_parameters": report["adapter"]["trainable_parameters"],
            "selected_epoch": report["selected_epoch"],
            "test": {name: compact(result) for name, result in report["test"].items()},
            "production_model_changed": report["production_model_changed"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=BASE)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path, help="New directory for adapter and report.")
    mode.add_argument("--verify-adapter", type=Path, help="Replay an existing experimental adapter and report without training.")
    args = parser.parse_args()
    if args.output is not None and args.output.exists():
        parser.error("Output must be a new directory.")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import torch
    import transformers
    import safetensors
    from safetensors.torch import save_file, load_file
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    torch.manual_seed(HP["seed"])
    torch.set_num_threads(HP["cpu_threads"])
    torch.use_deterministic_algorithms(True)
    verify_base(args.base)
    meta = manifest()
    groups, families = set(), set()
    train = read_split("train", meta, groups, families)
    val = read_split("validation", meta, groups, families)

    def load_base():
        return AutoModelForSequenceClassification.from_pretrained(
            str(args.base), local_files_only=True, trust_remote_code=False,
            use_safetensors=True).to("cpu").eval()

    tokenizer = AutoTokenizer.from_pretrained(str(args.base), local_files_only=True, trust_remote_code=False)
    model = load_base()
    if args.verify_adapter:
        report = json.loads((args.verify_adapter / "training_report.json").read_text(encoding="utf-8"))
        artifact = args.verify_adapter / "adapter.safetensors"
        if (report["protocol"] != PROTOCOL or report["hyperparameters"] != HP
                or report["dataset"]["manifest_sha256"] != DATA_MANIFEST_SHA
                or report["base"]["weights_sha256"] != WEIGHTS_SHA
                or file_sha(artifact) != report["adapter"]["sha256"]
                or artifact.stat().st_size != report["adapter"]["bytes"]):
            raise ValueError("Adapter provenance or integrity check failed.")
        params = attach(model, torch)
        restore_adapter(params, load_file(str(artifact)), torch)
        validation = evaluate(model, tokenizer, val, torch)
        test = read_split("test", meta, groups, families)
        measured = evaluate(model, tokenizer, test, torch)
        if validation != report["validation"]["adapted"] or measured != report["test"]["adapted"]:
            raise ValueError("Adapter replay differs from the recorded metrics.")
        print("Adapter replay verified: validation and test metrics match.", flush=True)
        return
    baseline_val = evaluate(model, tokenizer, val, torch)
    print("Frozen validation:", json.dumps(compact(baseline_val)), flush=True)
    params = attach(model, torch)
    if set(params) != expected_names():
        raise ValueError("Unexpected trainable parameter set.")
    n_trainable = sum(p.numel() for p in params.values())
    n_total = sum(p.numel() for p in model.parameters())
    optimizer = torch.optim.AdamW(list(params.values()), lr=HP["learning_rate"], weight_decay=HP["weight_decay"])
    start = perf_counter()
    history, best, weights = [], None, None
    for epoch in range(1, HP["epochs"] + 1):
        shuffled = list(train)
        random.Random(HP["seed"] + epoch).shuffle(shuffled)
        cumulative = 0.0
        for idx in range(0, len(shuffled), HP["batch_size"]):
            batch, labels = encode(tokenizer, shuffled[idx:idx + HP["batch_size"]], torch)
            optimizer.zero_grad(set_to_none=True)
            loss = torch.nn.functional.cross_entropy(model(**batch).logits, labels)
            if not torch.isfinite(loss):
                raise ValueError("Non-finite training loss.")
            loss.backward()
            optimizer.step()
            cumulative += loss.item() * len(labels)
        validation = evaluate(model, tokenizer, val, torch)
        row = {"epoch": epoch, "train_loss": cumulative / len(train), "validation": compact(validation)}
        history.append(row)
        if best is None or selection_key(row) > selection_key(best):
            best = row
            weights = {name: p.detach().cpu().clone() for name, p in params.items()}
        print(json.dumps(row), flush=True)

    # Validation selection is final BEFORE opening the test rows.
    args.output.mkdir(parents=True)
    artifact = args.output / "adapter.safetensors"
    save_file(weights, str(artifact), metadata={"protocol": PROTOCOL, "status": "experimental", "base_revision": REVISION})
    digest = file_sha(artifact)
    restore_adapter(params, load_file(str(artifact)), torch)
    candidate_val = evaluate(model, tokenizer, val, torch)
    if compact(candidate_val) != best["validation"]:
        raise ValueError("Reloaded adapter does not reproduce validation selection.")
    print(f"Selected epoch {best['epoch']}; persisted and reloaded adapter {digest}. Opening test split.", flush=True)
    test = read_split("test", meta, groups, families)
    candidate_test = evaluate(model, tokenizer, test, torch)
    del optimizer, model, params
    frozen = load_base()
    baseline_test = evaluate(frozen, tokenizer, test, torch)
    report = {
        "protocol": PROTOCOL, "scope": "Experimental sentence-pair relation classification; not misinformation detection.",
        "status": "experimental_only", "production_model_changed": False,
        "dataset": {"version": meta["version"], "manifest_sha256": DATA_MANIFEST_SHA,
                    "rows": {s: meta["splits"][s]["rows"] for s in ("train", "validation", "test")},
                    "groups": {s: meta["splits"][s]["groups"] for s in ("train", "validation", "test")},
                    "split_sha256": {s: meta["file_sha256"][s + ".jsonl"] for s in ("train", "validation", "test")},
                    "independent_label_review": False, "independent_translation_review": False},
        "base": {"id": MODEL, "revision": REVISION, "weights_sha256": WEIGHTS_SHA},
        "adapter": {"filename": artifact.name, "sha256": digest, "bytes": artifact.stat().st_size,
                    "trainable_parameters": n_trainable, "total_parameters_including_adapter": n_total,
                    "targets": list(TARGETS), "classifier": "classifier.out_proj", "reloaded": True},
        "hyperparameters": HP, "selection": SELECT, "selected_epoch": best["epoch"],
        "epoch_history": history, "validation": {"frozen": baseline_val, "adapted": candidate_val},
        "test": {"frozen": baseline_test, "adapted": candidate_test},
        "runtime_gate": {"top_score": .85, "margin": .20, "unchanged": True},
        "external_regression": {"status": "not_run", "reason": "Public benchmark input files not locally available; prior frozen-model results do not establish candidate generalization."},
        "limitations": ["Author-labeled constructed pairs, not independently reviewed.",
                        "Only three source/event groups and 18 claim families in test; translated pairs are correlated.",
                        "No outside-domain candidate regression testing or independent blind test.",
                        "A high-confidence NLI label is not evidence of real-world truth."],
        "promotion": {"decision": "keep_frozen_baseline", "reason": "Independent labels and external regression evaluation are required before deployment."},
        "environment": {"python": platform.python_version(), "torch": str(torch.__version__),
                        "transformers": transformers.__version__, "safetensors": safetensors.__version__,
                        "machine": platform.machine(), "train_and_evaluation_seconds": round(perf_counter() - start, 2)},
    }
    (args.output / "training_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("Held-out TEST frozen:", json.dumps(compact(baseline_test)), flush=True)
    print("Held-out TEST adapted:", json.dumps(compact(candidate_test)), flush=True)


if __name__ == "__main__":
    main()
