"""Offline protocol/report contract checks; base weights and torch not required by CI."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import train_originx_nli as trainer

ARTIFACTS = trainer.ROOT / "backend/model_adapters/originx-nli-v1"


def test_fixed_gating_distinguishes_abstention_from_neutral():
    assert trainer.predict([.85, .09, .06]) == ("entailment", "entailment")
    assert trainer.predict([.84, .09, .07]) == ("entailment", "unresolved")
    assert trainer.predict([.05, .90, .05]) == ("neutral", "neutral")
    with pytest.raises(ValueError):
        trainer.predict([float("nan"), .5, .5])


def test_split_integrity_and_repeat_rejected():
    meta = trainer.manifest()
    groups, families = set(), set()
    assert len(trainer.read_split("train", meta, groups, families)) == 216
    assert len(trainer.read_split("validation", meta, groups, families)) == 54
    assert len(trainer.read_split("test", meta, groups, families)) == 54
    with pytest.raises(ValueError, match="overlap"):
        trainer.read_split("train", meta, groups, families)


def test_checkpoint_selected_only_from_validation_and_replayed():
    report = json.loads((ARTIFACTS / "training_report.json").read_text())
    assert report["protocol"] == trainer.PROTOCOL
    assert report["hyperparameters"] == trainer.HP
    assert report["dataset"]["manifest_sha256"] == trainer.DATA_MANIFEST_SHA
    assert report["dataset"]["split_sha256"] == {s: trainer.manifest()["file_sha256"][s + ".jsonl"]
                                                for s in ("train", "validation", "test")}
    assert len(report["epoch_history"]) == trainer.HP["epochs"]
    chosen = max(report["epoch_history"], key=trainer.selection_key)
    assert chosen["epoch"] == report["selected_epoch"]
    assert chosen["validation"] == trainer.compact(report["validation"]["adapted"])
    assert report["adapter"]["reloaded"]
    assert report["adapter"]["sha256"] == trainer.file_sha(ARTIFACTS / "adapter.safetensors")
    assert report["adapter"]["bytes"] == (ARTIFACTS / "adapter.safetensors").stat().st_size
    assert report["adapter"]["trainable_parameters"] == 13443
    assert report["base"]["weights_sha256"] == trainer.WEIGHTS_SHA
    assert not report["production_model_changed"]
    assert not report["dataset"]["independent_label_review"]
    assert report["external_regression"]["status"] == "not_run"
    assert report["promotion"]["decision"] == "keep_frozen_baseline"


def test_metric_counts_and_frontend_snapshot_match():
    report = json.loads((ARTIFACTS / "training_report.json").read_text())
    for split in ("validation", "test"):
        for model in ("frozen", "adapted"):
            for mode in ("top1", "runtime_gate"):
                result = report[split][model][mode]
                overall = result["overall"]
                assert overall["total"] == 54
                assert overall["decided"] + overall["unresolved"] == 54
                assert sum(m["total"] for m in result["by_language"].values()) == 54
                assert sum(m["total"] for m in result["by_group"].values()) == 54
                matrix = overall["confusion_matrix"]
                assert sum(sum(row.values()) for row in matrix.values()) == 54
                assert sum(matrix[l][l] for l in matrix) == overall["correct"]
    summary = json.loads((trainer.ROOT / "frontend/src/app/data/originxTrainingSummary.json").read_text())
    assert summary == trainer.frontend_summary(report)


def test_adapter_tensor_inventory_without_loading_weights():
    # Safetensors format: bounded little-endian header size then JSON, no pickle.
    artifact = (ARTIFACTS / "adapter.safetensors").read_bytes()
    header_size = int.from_bytes(artifact[:8], "little")
    assert 0 < header_size < len(artifact) - 8
    header = json.loads(artifact[8:8 + header_size])
    assert header.pop("__metadata__")["protocol"] == trainer.PROTOCOL
    assert set(header) == trainer.expected_names()
    assert all(t["dtype"] == "F32" for t in header.values())
    assert header["classifier.out_proj.weight"]["shape"] == [3, 384]
    assert header["classifier.out_proj.bias"]["shape"] == [3]
    for target in trainer.TARGETS:
        assert header[target + ".A"]["shape"] == [4, 384]
        assert header[target + ".B"]["shape"] == [384, 4]
