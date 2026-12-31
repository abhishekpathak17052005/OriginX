# Phase 11 — Actual local neural NLI evaluation

## What changed

Phase 11 ran the provisioned multilingual MiniLM classification model on 828 externally labeled benchmark pairs: 120 for temperature fitting, 300 for held-out English/Hindi evaluation, 258 for the full English negation stress test, and 150 from a machine-translated Marathi test release. No weights were trained or modified. The runtime gate stays at top score ≥0.85 and margin ≥0.20; neural predictions remain optional, hypothesis-level review cues. Temperature calibration is an **experiment**, not a deployed policy.

Open `/evidence-reasoning` → **Recorded model evaluation** for a dataset selector, method-by-method accuracy/coverage, directional errors, confusion matrix, language results, calibration diagnostics, measured latency and an aggregate JSON download. The [recorded result](../frontend/src/app/data/nliValidationReport.json) is an actual completed local run, not a simulated fixture or a statement that the deployed backend has a model. The downloadable report contains no input texts or private data.

## Sources and evaluation boundaries

| Source | Evaluation protocol |
| --- | --- |
| [XNLI 1.0](https://github.com/facebookresearch/XNLI) (Conneau et al., EMNLP 2018) | Original test TSV, 5,010 parallel pair IDs per language. The MiniLM model card declares training on XNLI **development** and MNLI **train**, so development data is excluded. Hash-ranked, label-stratified English/Hindi pairs are grouped by prompt ID across translations and hypotheses. 120 calibration pairs (20/label/language), 300 held-out pairs (50/label/language); no prompt ID or exact same-language premise/hypothesis crosses the partitions. |
| [NaN-NLI](https://github.com/joey234/nan-nli) (AACL-IJCNLP 2022) | Complete 258-row author-released English sub-clausal negation test set, commit `1f84029a53940b675b62ab2b60980d4cae26eb78`; class counts 97 entailment, 117 contradiction, 44 neutral. No parameters fitted on it. |
| [IndicXNLI](https://aclanthology.org/2022.emnlp-main.755/) (Aggarwal, Gupta & Kunchukuttan, EMNLP 2022) | Original [author-published forward Marathi test file](https://huggingface.co/datasets/Divyanshu/indicxnli), revision `7092c27872e919f31d0496fb8b9c47bd2cba3f6c`. 50 per label selected by row-ID hash from 5,010 machine-translated pairs. One duplicate text pair in source, recorded rather than silently removed. All text pairs contain Devanagari; this checks script, not translation quality. No transferred-temperature results because underlying XNLI examples may overlap calibration or test groups; Marathi is a separate translated diagnostic, **not independent Marathi annotation**. |

Source SHA-256 values and the pinned [model revision](https://huggingface.co/MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli/tree/0a71e92a985b6e1ad1828cf67ce9c459639c1dca) plus all operational model/tokenizer fingerprints are recorded in code and the report. The weights' SHA-256 matches the published LFS object. Dataset texts and model weights are not checked into OriginX. Additional training overlap beyond the model card was not audited. These are **sentence relationship** benchmarks, not live misinformation, source trust, claim truth or cross-lingual evidence-pair accuracy.

## Measured results

All-pair accuracy counts abstentions as incorrect. Selective accuracy counts only issued 3-way predictions. A wrong directional prediction is any entailment/contradiction prediction that does not match gold, including when the gold label is neutral. Neither abstention nor neutral means that a claim is true.

| Dataset | Neural top-1 accuracy | Macro F1 (top-1) | Runtime gate coverage | Accuracy when gate decides | Wrong directional at runtime gate |
| --- | ---: | ---: | ---: | ---: | ---: |
| XNLI held-out English/Hindi (300) | 201/300 (67.0%) | 0.672 | 178/300 (59.3%) | 147/178 (82.6%) | 13/114 |
| NaN-NLI negation (258) | 150/258 (58.1%) | 0.480 | 176/258 (68.2%) | 106/176 (60.2%) | 69/172 |
| IndicXNLI Marathi translated (150) | 90/150 (60.0%) | 0.602 | 96/150 (64.0%) | 61/96 (63.5%) | 18/57 |

English XNLI top-1 110/150 (73.3%); Hindi XNLI top-1 91/150 (60.7%). Both conservative rule engines abstained on every pair of all three evaluation sets, which is **zero coverage**, not 100% correctness. This is a substantial domain/grammar limitation compared with Phase 10's narrow authored fixtures. A policy requiring directional rule/model agreement also had zero coverage. No claim that those rules generalize to open-domain NLI is warranted.

The negation errors are particularly concerning: the uncalibrated runtime gate still emitted 69 wrong directional predictions. **Do not automatically accept high-confidence support or contradiction.** The model remains separate from offline graph/provenance/verdicts, and experimental calibration is not activated.

### Confidence experiment

Temperature 1.85 minimizes negative log likelihood on the predetermined 120-pair calibration selection, using a 0.50–3.00 grid in 0.05 increments on the adapter's six-decimal probabilities. Neither held-out labels nor NaN-NLI labels choose the temperature. ECE uses 10 equal-width bins on scored rows; Brier is the unnormalized multiclass sum of squared errors.

| Evaluation | Raw ECE | Temperature ECE | Gated coverage raw → calibrated | Wrong directional raw → calibrated |
| --- | ---: | ---: | ---: | ---: |
| XNLI held-out | 0.169 | 0.069 | 59.3% → 31.7% | 13 → 5 |
| NaN-NLI | 0.307 | 0.182 | 68.2% → 30.6% | 69 → 29 |

Calibration helps in this run, at a major coverage cost, and 29 negation errors remain. It does not prove future-domain calibration. The Marathi report intentionally omits a temperature result. Top-1 classes do not change with temperature. The full JSON contains per-language/per-label precision, recall, F1, confusion matrices, coverage, calibration bins, sample fingerprints and timing. Balanced stratified samples are not estimates of naturally occurring class prevalence.

### Local CPU performance

Recorded Linux x86-64, Python 3.12.16, PyTorch 2.6.0+cpu, Transformers 4.51.3, two CPU threads, warm serial single-pair adapter calls. XNLI median 14.1 ms, nearest-rank p95 20.7 ms; NaN-NLI median 9.2 ms/p95 15.0 ms; Marathi median 14.1 ms/p95 19.8 ms. Cold load plus first pair 2.33 s (dependencies already imported; local files available), process peak RSS ~895 MiB. The downloaded weight file is 427,997,022 bytes; no model files in the Git commit. Results vary by CPU, input length, model/library versions and load; not web/deployment SLA or concurrent throughput.

## Reproduce the benchmark

Use a Python 3.12 virtual environment with normal backend requirements, plus the optional CPU ML stack. To reproduce the tested local versions (not a production dependency/security approval), install from the official PyTorch CPU wheel index and PyPI:

```bash
cd backend
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.6.0
python -m pip install transformers==4.51.3 huggingface-hub==0.30.2 safetensors==0.5.3 sentencepiece==0.2.0
python scripts/provision_nli_model.py --revision 0a71e92a985b6e1ad1828cf67ce9c459639c1dca --output models/local-nli
```

These are opt-in large downloads; do not install in the standard web deployment automatically. Use the security-reviewed dependency versions appropriate to deployment; exact results may differ. Check package and dataset terms. Download the [original XNLI ZIP](https://dl.fbaipublicfiles.com/XNLI/XNLI-1.0.zip), extract only `XNLI-1.0/xnli.test.tsv`; clone the NaN-NLI author's repo and check out the recorded revision, then use `data/nan.csv`. Download the original IndicXNLI Marathi file from [this pinned release URL](https://huggingface.co/datasets/Divyanshu/indicxnli/resolve/7092c27872e919f31d0496fb8b9c47bd2cba3f6c/forward/test/xnli_mr.json). Do not substitute other translated dataset variants or the dev sets.

```bash
python scripts/validate_nli.py --xnli-test /path/to/xnli.test.tsv --nan /path/to/nan.csv --indic-mr /path/to/xnli_mr.json --model-dir models/local-nli --output benchmarks/local_result.json --threads 2
```

The script requires all three exact dataset identities and the reviewed model files; it uses local-only inference, checks aligned translation labels and groups, refuses altered files, and only publishes the aggregate result after the complete run. Runtime is model- and CPU-dependent. The CI unit tests exercise the protocol and consistency of the versioned report, not live model inference or external downloads. To regenerate the versioned presentation snapshot on purpose, use `--output ../frontend/src/app/data/nliValidationReport.json` and review the actual result before committing.

To enable **real local model comparison** in OriginX, set the backend-only environment variable `EVIDENCE_NLI_MODEL_DIR` to the absolute provisioned model directory; start the backend with `OMP_NUM_THREADS=2` and `MKL_NUM_THREADS=2` if appropriate for the machine (these are process-wide CPU library settings), restart frontend, select **Contextual + local NLI comparison**. The model is not included with Git or automatically downloaded by the service. Without configuration the offline engine still runs and reports model unavailability.

## Browser verification

An actual Chromium smoke run against the local production frontend preview and the FastAPI service with provisioned weights passed all three dataset selectors, matrix switching, explicit Marathi calibration limitation, JSON export, and the fictional real-model comparison without page errors. This is a local test, not remote deployment verification. The optional browser check can be repeated after starting both services on their default local URLs:

```bash
python -m pip install playwright
python -m playwright install chromium
python scripts/verify_nli_browser.py --with-live-nli
```

Omit `--with-live-nli` to test the recorded dashboard alone; use `--chromium /path/to/chromium` for an existing local executable. The browser regression specifically covers Marathi's absent calibrated results.

## Next work

- Obtain independently annotated Indian-news claim/evidence pairs (English, Hindi, Marathi; include cross-language comparisons), with source/event context and a domain holdout. Preserve negative results and assess inter-reviewer agreement.
- Evaluate stronger reviewed models and a domain-specific negation/quantifier challenge, compare cost, coverage, false directional rate and calibration before changing runtime behavior.
- Validate latency, memory, concurrency and privacy on the actual deployment with real providers and production-grade identity/storage. Do not represent this experiment as real-world fact-checking accuracy.
