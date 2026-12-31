"""Opt-in local pairwise NLI; no network, persistence or remote inference."""
from __future__ import annotations
import hashlib
import re
import json
import math
import os
from pathlib import Path
from threading import Lock
from typing import Any

LABELS = ("entailment", "contradiction", "neutral")
MAX_TOKENS = 512
_LOCK = Lock()
_MODEL = None
_PATH = None


class NliUnavailable(RuntimeError):
    pass


def model_configured() -> bool:
    return bool(os.environ.get("EVIDENCE_NLI_MODEL_DIR", "").strip())


def verify_manifest_files(directory: Path, manifest: dict) -> None:
    """Optional integrity inventory (required for the new provisioner, old manifests supported)."""
    if "files" not in manifest:
        return
    files = manifest["files"]
    if not isinstance(files, dict) or not files or len(files) > 64:
        raise ValueError("Invalid local file inventory")
    # Only top-level files; no traversal, symlinks or unlisted loader inputs.
    for name, expected in files.items():
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,150}", name):
            raise ValueError("Invalid file name")
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise ValueError("Invalid file fingerprint")
        file = directory / name
        if not file.is_file() or file.is_symlink():
            raise ValueError("Missing or unsafe local model file")
        with file.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError("Local model file fingerprint mismatch")
    actual = {p.name for p in directory.iterdir() if p.name not in {"originx-nli.json", ".cache"}}
    if actual != set(files) or "config.json" not in files or not any(n.endswith(".safetensors") for n in files):
        raise ValueError("Unlisted loader inputs or incomplete model inventory")


def _load_model():
    global _MODEL, _PATH
    path = os.environ.get("EVIDENCE_NLI_MODEL_DIR", "").strip()
    if not path:
        raise NliUnavailable("Local NLI model not configured.")
    directory = Path(path).expanduser().resolve()
    if _MODEL is not None and _PATH == directory:
        return _MODEL
    try:
        manifest = json.loads((directory / "originx-nli.json").read_text(encoding="utf-8"))
        model_id, revision = manifest["model"], manifest["revision"]
        ids = manifest["id2label"]
        if not isinstance(model_id, str) or not model_id or len(model_id) > 200 or not isinstance(revision, str) or len(revision) != 40 or any(c not in "0123456789abcdef" for c in revision):
            raise ValueError("Invalid model manifest")
        if set(ids) != {"0", "1", "2"} or set(ids.values()) != set(LABELS):
            raise ValueError("Invalid NLI class mapping")
        if not (directory / "model.safetensors").is_file() and not (directory / "model.safetensors.index.json").is_file():
            raise ValueError("Missing local safetensors")
        verify_manifest_files(directory, manifest)
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        tokenizer = AutoTokenizer.from_pretrained(str(directory), local_files_only=True, trust_remote_code=False)
        model = AutoModelForSequenceClassification.from_pretrained(
            str(directory), local_files_only=True, trust_remote_code=False, use_safetensors=True,
        ).to("cpu").eval()
        if model.config.num_labels != 3:
            raise ValueError("Not a three-label sequence classifier")
        for index, label in model.config.id2label.items():
            declared = str(label).casefold()
            if declared in LABELS and ids[str(index)] != declared:
                raise ValueError("Manifest and model label mapping conflict")
        _MODEL, _PATH = (tokenizer, model, ids, model_id, revision), directory
        return _MODEL
    except Exception as exc:
        raise NliUnavailable("Local NLI model could not be loaded. Check the reviewed manifest, dependencies and weights.") from exc


def score_pairs(claim: str, passages: list[str]) -> dict[str, Any]:
    if not passages or len(passages) > 12 or max([len(claim), *map(len, passages)]) > 2000:
        raise NliUnavailable("NLI input exceeds the bounded batch.")
    if not _LOCK.acquire(blocking=False):
        raise NliUnavailable("Local NLI engine busy. Retry shortly.")
    try:
        tokenizer, model, ids, model_id, revision = _load_model()
        import torch
        max_tokens = min(MAX_TOKENS, int(getattr(tokenizer, "model_max_length", MAX_TOKENS)),
                         int(getattr(model.config, "max_position_embeddings", MAX_TOKENS)))
        rows = []
        with torch.inference_mode():
            for passage in passages:
                # Direction: evidence = premise, claim = hypothesis.
                encoded = tokenizer(passage, claim, truncation=False, return_tensors="pt")
                if encoded["input_ids"].shape[-1] > max_tokens:
                    rows.append({"status": "input_too_long", "prediction": None, "scores": None})
                    continue
                logits = model(**encoded).logits
                if tuple(logits.shape) != (1, 3):
                    raise ValueError("Invalid NLI shape")
                values = torch.softmax(logits, dim=-1)[0].tolist()
                if not all(math.isfinite(v) and 0 <= v <= 1 for v in values):
                    raise ValueError("Invalid NLI scores")
                scores = {ids[str(i)]: round(v, 6) for i, v in enumerate(values)}
                order = sorted(scores, key=scores.get, reverse=True)
                candidate = order[0] if scores[order[0]] >= .85 and scores[order[0]] - scores[order[1]] >= .20 else None
                rows.append({"status": "scored" if candidate else "abstained", "prediction": candidate, "scores": scores})
        return {"status": "scored", "model": model_id, "revision": revision, "rows": rows,
                "thresholds": {"minimum_top_score": .85, "minimum_margin": .20},
                "limitations": "Model predictions are uncalibrated, direction-specific text-relation hypotheses; multilingual performance and factual accuracy are not established."}
    except NliUnavailable:
        raise
    except Exception as exc:
        raise NliUnavailable("Local NLI inference failed. No model predictions returned.") from exc
    finally:
        _LOCK.release()
