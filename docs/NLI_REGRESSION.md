# Phase 16 — External NLI regression and confidence diagnostics

**Decision: retain the frozen runtime; the experimental adapter failed the research screen.** This is an actual local CPU experiment. It does not prove factual accuracy, and no production model, threshold, API or verdict policy changed.

## Reproducibility and protocol

Both the pinned frozen multilingual MiniLM and Phase 13's fixed epoch-7 adapter were applied to the identical inputs. The benchmark verifies the base weights and loader files, adapter SHA-256, original dataset file hashes and the Phase 11 selection fingerprints before inference. There are 900 pairs per model (1,800 total classifier calls): 120 calibration, 708 external diagnostic, and 72 authored fictional contrast pairs. The three external diagnostic sets are the [previously evaluated public selections](NLI_VALIDATION.md), not a new blind holdout.

| Dataset | Pairs | Scope |
|---|---:|---|
| XNLI calibration | 120 | English/Hindi grouped selection, temperature only |
| XNLI held-out | 300 | Same Phase 11 English/Hindi grouped test |
| NaN-NLI | 258 | Complete English sub-clausal negation suite |
| IndicXNLI | 150 | Marathi machine-translated stratified diagnostic; overlap with XNLI possible |
| OriginX fictional contrast v1 | 72 | 8 fictional scenario groups × 3 relations × 3 languages |

The [authored contrast fixture](../datasets/originx_nli_challenge_v1/challenge.json) was fixed and fingerprinted before model inference. It covers negation, quantity, unit conversion, temporal binding, quantifier scope, entity/location, event order, and proposal versus decision. These examples are deliberately fictional and their labels/translations have **not** been independently reviewed.

Inference uses only premise and hypothesis, one pair at a time, no truncation, safe local weights and the existing six-decimal probability gate (top score ≥0.85 and margin ≥0.20). No training occurs. Fit temperature independently for each model on only the predetermined 120 XNLI calibration pairs, minimizing NLL on the fixed 0.50–3.00 grid (step 0.05). No temperature result for Marathi or the multilingual fictional contrasts. The risk/coverage sweep uses predeclared top-score cutoffs 0.50, 0.60, 0.70, 0.80, 0.85, 0.90, 0.95, 0.99 and the same 0.20 margin. It is a diagnostic, **not a threshold search on evaluation labels**.

## Observed regression

| Evaluation | Frozen top-1 | Adapted top-1 | Frozen gated coverage | Adapted gated coverage | Wrong directional frozen → adapted | Contradiction-as-entailment frozen → adapted |
|---|---:|---:|---:|---:|---:|---:|
| XNLI test | 201/300 (67.0%) | 187/300 (62.3%) | 178/300 (59.3%) | 155/300 (51.7%) | 13 → 21 | 2 → 1 |
| NaN-NLI | 150/258 (58.1%) | 153/258 (59.3%) | 176/258 (68.2%) | 110/258 (42.6%) | 69 → 33 | 39 → 0 |
| IndicXNLI translated Marathi | 90/150 (60.0%) | 87/150 (58.0%) | 96/150 (64.0%) | 88/150 (58.7%) | 18 → 14 | 3 → 0 |
| Fictional contrasts | 45/72 (62.5%) | 40/72 (55.6%) | 42/72 (58.3%) | 41/72 (56.9%) | 8 → 13 | 4 → 0 |

False support is a gold contradiction predicted as entailment; wrong directional also counts incorrect contradiction/entailment on any other gold relation. The adapter eliminated one class of negation errors at the unchanged gate, but not every directional error; it issued many fewer decisions. The external XNLI and Marathi top-1 counts fell, and XNLI wrong directional increased. The fictional suite also regressed in accuracy. Only 4/24 language-specific three-way contrast triplets are wholly correct for either model. For translation-family correctness, both models get 11/24 correct in all three languages. Agreement alone is not correctness.

The frozen metrics exactly match the prior Phase 11 raw confusion matrices. The report also gives paired transitions, per-language metrics, confusion matrices, macro F1 and comparisons by fictional category. Correlated translations and source groups mean simple row-count comparisons are descriptive rather than statistical significance evidence.

### Temperature calibration

| Model/dataset | Fitted temperature | Raw ECE → calibrated ECE | Calibrated decisions (correct / decided) | Calibrated wrong directional |
|---|---:|---:|---:|---:|
| Frozen XNLI test | 1.85 | 0.169 → 0.069 | 85 / 95 | 5 |
| Adapted XNLI test | 2.35 | 0.183 → 0.067 | 7 / 14 | 0 |
| Frozen NaN-NLI | 1.85 | 0.307 → 0.182 | 50 / 79 | 29 |
| Adapted NaN-NLI | 2.35 | 0.209 → 0.037 | 0 / 0 | 0 |

ECE is computed over ten equal-width confidence bins, not just issued predictions. Temperature scaling reduces confidence; the adapted model's calibrated NaN-NLI gate **abstains on all 258 examples**. The zero error count there is zero coverage, not perfect accuracy. Lower ECE does not establish reliability or adequate selective coverage. Do not deploy the calibration automatically.

### Promotion screen

For each of the three external sets, require no drop in ungated correct count, no increase in gated contradiction-as-entailment errors, no more than five percentage-point loss in fixed-gate coverage, and no reduction in gated directional precision. Undefined directional precision fails the check. These rules were set before inference.

The adapted model failed on every external diagnostic (at least the coverage check) and is not promoted. Even a research-screen pass would require independent labels, fresh event-held-out data, operational approval and runtime privacy/security checks. AVeriTeC whole-case verdicts are not NLI labels; the noncommercial AVeriTeC research corpus was not used for model training.

## Run locally

See [Phase 11 setup](NLI_VALIDATION.md) for obtaining the exact three public datasets and the reviewed model. Respect source/model terms. The benchmark runs entirely offline with already downloaded files and the pinned Phase 13 safetensors adapter. Keep raw input corpora under Git-ignored `research_work/`. From the repository root, in the provisioned CPU ML environment:

```bash
python backend/scripts/benchmark_nli_regression.py \
  --xnli-test research_work/nli-external/xnli.test.tsv \
  --nan research_work/nli-external/nan-nli/data/nan.csv \
  --indic-mr research_work/nli-external/xnli_mr.json \
  --base backend/models/phase11-nli \
  --adapter backend/model_adapters/originx-nli-v1 \
  --out research_work/nli-external/regression_report.json
```

Use a new output path. See the [aggregate recorded report](../frontend/src/app/data/nliRegressionReport.json) and **Evidence Reasoning Lab → External model regression & calibration** for per-dataset comparison, calibration, risk sweep, paired transitions, fictional consistency and downloadable aggregate JSON. No external example text or row-level output is published.

The tests validate the pinned data, snapshot consistency, exact historical frozen confusion matrices, gate behavior, risk sweep and the research-screen rule. CI does not redownload the original corpora or train/infer models.

## What to do next

Collect fresh, independently reviewed claim/evidence pairs that stress relation coverage, numeric reasoning, negation and cross-lingual generalization before considering a new adapter. Keep this public evaluation fixed as a regression check rather than training or choosing thresholds on it. Do not market a safer abstention rate or a small authored dataset as misinformation accuracy.
