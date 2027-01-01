# OriginX NLI v1 — experimental adapter

This is the first recorded supervised adaptation of the OriginX Claim–Evidence v1 dataset. It is **not deployed or approved for factual verdicts**. The original optional local NLI runtime and confidence gate are unchanged.

## What was trained

- Base: [MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli](https://huggingface.co/MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli/tree/0a71e92a985b6e1ad1828cf67ce9c459639c1dca), revision `0a71e92a985b6e1ad1828cf67ce9c459639c1dca`. The upstream model card lists the MIT license; base weights are not redistributed here.
- Dataset: [OriginX Claim–Evidence v1](../../../datasets/originx_claim_evidence_v1/README.md), 216 / 54 / 54 pairs, separated by event/source and translated claim family.
- Trainable low-rank matrices (rank 4, alpha 8) on query/value projections of the last two encoder layers, plus the classifier output layer: 13,443 parameters (about 0.013% of the resulting model).
- CPU, seed 42, AdamW, 8 epochs, batch size 12, learning rate 0.001. Epoch 7 was selected using **only validation ungated macro F1**, with predeclared tie-breaks. The script reads test rows after the checkpoint has been selected and reloaded.
- The 54 KB safetensors adapter contains only the trainable tensors; it needs the exact separately provisioned base. The [report](training_report.json) contains the SHA-256 fingerprints, complete metrics including language/group breakdowns, epoch history, environment and limitations.

## Recorded held-out results

| Metric | Frozen | Adapted |
|---|---:|---:|
| Ungated top-1 accuracy | 34/54 (63.0%) | 37/54 (68.5%) |
| Ungated macro F1 | 0.623 | 0.689 |
| Gated accuracy, all pairs | 23/54 (42.6%) | 27/54 (50.0%) |
| Gated coverage | 31/54 (57.4%) | 27/54 (50.0%) |
| Gated wrong directional predictions | 7/22 | 0/15 |
| Gated contradiction predicted as entailment | 6 | 0 |

The adapter improved test metrics under this particular split but reduced coverage. On validation, gated accuracy fell from 29/54 to 23/54 while ungated macro F1 rose from 0.700 to 0.771. The adapter did not eliminate ungated errors. Zero gated test errors on 27 decided examples is **not evidence of general reliability**.

## Reproduce or replay

Use the pinned original model in `backend/models/phase11-nli` (see the [backend instructions](../../README.md)). The run used Python 3.12.16, CPU PyTorch 2.6.0, transformers 4.51.3, safetensors 0.5.3 and the optional semantic dependencies. No GPU, credentials or network are used by these commands. From `backend/` in that environment:

```bash
# Verify the saved adapter by reloading it and replaying both evaluation splits.
python scripts/train_originx_nli.py --verify-adapter model_adapters/originx-nli-v1

# Independently repeat training to a NEW local directory (not production).
python scripts/train_originx_nli.py --output models/originx-nli-v1-reproduction
```

The trainer checks the dataset manifest, split hashes and pinned base loader files. It fails on group/family overlap, malformed tensor keys, nonfinite tensors, or overlength input rather than truncating. Existing output directories are never overwritten. Small numerical differences can occur across CPU architectures/library versions; the replay compares aggregate metrics. No API route loads this adapter automatically.

## Promotion decision

**Retain frozen base.** The labels and translations still need independent review, the held-out test is only three correlated event groups, and at the time of training the candidate had not been rerun on the previous public XNLI/NaN-NLI/Marathi diagnostics. The subsequent [Phase 16 evaluation](../../../docs/NLI_REGRESSION.md) completed those diagnostics and failed the promotion screen. These pairs were constructed from sources rather than collected from circulating misinformation. The test numbers are now known and must not be reused to tune later candidates and then marketed as independent validation. Collect a new reviewed, event-held-out set for subsequent selection and evaluate outside-domain regression and confidence calibration before any promotion.
