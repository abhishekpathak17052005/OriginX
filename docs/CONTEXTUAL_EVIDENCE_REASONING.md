# Phase 10 — Contextual evidence reasoning and reproducible NLI evaluation

**Phase 11 update:** actual local model inference and public sentence-pair evaluation were subsequently completed. See [recorded results and remaining limitations](NLI_VALIDATION.md); the historical results below remain scoped to their own phase.

## Delivered

Phase 10 makes a bounded contextual engine the default in the Evidence Reasoning Lab, evidence graph, source provenance and newly analyzed private cases. The original Phase 7 baseline is retained as an explicit comparison. No credibility score, verdict, source reliability, or diffusion claim is promoted based on these text relations.

1. **Typed scope alignment:** subject, property, reference target, unit dimension, time, maintenance purpose and polarity. Compare complete grammar matches; don't replace a number based on token similarity alone.
2. **Measurements:** support exact decimal and standard grouped figures, day/hour/minute durations, compound durations with decreasing units and bounded subcomponents, additional distance units, mass and explicit parenthetical alternative units. Compare explicit alternate representations only when they are within 0.5% of the primary normalized measure. Approximate alternates do not establish exact equivalence; near-but-not-exact comparisons abstain.
3. **Limited paraphrase grammar:** duration, mass, specific measurement attributes (maximum/minimum/average depth/height/length/width), mean distance, day length and orbital period. Explicitly different reference, statistic, property or subject abstains. Not free-form semantic parsing.
4. **Controlled multilingual closure grammar:** English, Hindi and Marathi future closure with a finite alias dictionary (road, bridge, metro service, school, library and museum), matched relative days and optional maintenance purpose. Equivalent units and explicit polarity may align across these phrases only. Different entities, dates, purposes, uncertain wording or differing negated amounts need review. Relative dates still do not establish event identity. No general multilingual translation or Marathi NLI model quality is claimed.
5. **Explainability:** each contextual result includes the old baseline label and rule, both parsed frames (when available), normalized measure values, scope match and measurement match. Existing simple rules remain available when the typed grammar cannot parse both sentences.
6. **Optional neural comparison:** local model scores and disagreement/review flags remain separate. A model may predict entailment, contradiction, neutral or abstain. No automatic overturning of an offline relation, combining confidence, or truth score.

Open `/evidence-reasoning` with the normal backend/frontend, select the contextual engine, load a fictional multilingual or measurement example, and compare. The graph and provenance panels also display the parsed frames. New provenance reports include `reasoning_version`; previously stored case reports are not silently regenerated (rebuild explicitly to use Phase 10).

### API

`POST /analysis/evidence-reasoning` defaults to `contextual`; existing explicit `rules` and `rules_and_nli` are supported.

```json
{"claim":"The road will be closed for 2 hours.","passages":["सड़क १२० मिनट बंद रहेगी।","रस्ता ३ तास बंद राहणार आहे."],"comparison":"contextual"}
```

With `contextual_and_nli`, if model inference is unavailable/busy/failed, the response retains the offline candidates and explicitly reports `nli_status: unavailable`, `nli: null`. With successful inference, each pair has separate model scores and a review state (agreement, disagreement, model-only, rule-only, model-neutral or unresolved). The existing strict `rules_and_nli` mode still responds 503 when NLI is unavailable. Fictional mode is always offline.

## Measured regression and challenge results

Run the same versioned fixtures:

```bash
cd backend
python scripts/benchmark_evidence_reasoning.py --check
python scripts/benchmark_contextual_reasoning.py --check
python -m pytest -q
```

| Corpus | Phase 7 baseline | Phase 10 contextual |
| --- | ---: | ---: |
| Existing five-source public excerpt challenge, 17 developer-labeled claim variants | 8/17 (47.1%) | 15/17 (88.2%) |
| Directional predictions on that 17-pair challenge | 3/17 | 10/17 |
| New 42 developer-authored typed-frame contracts, including 29 abstention traps | 29/42 | 42/42 |
| Original 38 Phase 7 **baseline** contracts | 38/38 | Baseline preserved |

The 17-pair challenge was already known during development; it is **not** an independent or held-out evaluation. The 42-case suite was authored to test the stated grammar, not selected as a representative sample of misinformation. The original two translation-outside-scope contracts (hi10/mr10) remain abstentions in the baseline and are now typed closure support candidates in contextual mode. No independent real-world prediction accuracy is established. The two missed public-source pairs contain a complex leading participial depth statement; avoid extracting an unverified relation from a partial multi-clause parse. CI gates the authored contextual contracts, not an accuracy claim.

## Optional actual local neural NLI provisioning

The recommended lightweight candidate is [MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli](https://huggingface.co/MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli) (model card identifies MIT license). The published [configuration](https://huggingface.co/MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli/blob/main/config.json) identifies class index 0 entailment, 1 neutral, 2 contradiction. Review the model card, license, actual revision and file list yourself; supported scripts do not establish accuracy, especially for Marathi. The operator explicitly provisions a reviewed full commit SHA, not an unpinned moving `main` reference. This model is **not** included in Git or auto-downloaded by the backend.

Install compatible CPU PyTorch and the existing optional semantic requirements using your local machine's network:

```bash
# From backend, in the project virtual environment.
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-semantic.txt

# Discover the candidate revision, then review that exact revision on Hugging Face.
python -c "from huggingface_hub import HfApi; print(HfApi().model_info('MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli').sha)"
# Replace REVIEWED_FULL_SHA with the reviewed 40-character hash:
python scripts/provision_nli_model.py --revision REVIEWED_FULL_SHA --output models/local-nli
```

Set the backend-only `EVIDENCE_NLI_MODEL_DIR` to the resulting **local directory**, restart FastAPI, and choose **Contextual + local NLI comparison**. The provisioner checks the resolved revision, obtains only allowlisted config/tokenizer/safetensors files, checks architecture and label order, and stores a SHA-256 inventory of the downloaded files. The runtime verifies that inventory once before loading, refuses unexpected loader inputs, uses local files only, disables remote code, and requires safetensors. The previous operator-attested manifest format remains supported for backward compatibility; it does not provide the new inventory verification. A local manifest is not a digital signature and does not authenticate model authorship or protect against malicious operators with write access. Secure the model directory.

The NLI adapter retains strict bounded inputs and serialized inference, with uncalibrated top-score ≥0.85 and margin ≥0.20 gate. Premise is the evidence, hypothesis is the claim. CPU model loading and inference may be slow/large; benchmark real memory and latency before deployment. Model weights and optional ML dependencies were unavailable in the development environment; the provisioner/inventory and inference paths were tested using controlled fixtures, not real weights.

## Independent evaluation workflow

Use the official [XNLI corpus](https://github.com/facebookresearch/XNLI) test TSV or an operator-supplied reviewed JSONL of sentence pairs. Check licenses and use an appropriate held-out split. XNLI is a sentence-relation corpus, not a dataset of real-world misinformation. It has English and Hindi but does not provide Marathi in the original 15 languages. The selected model was trained on NLI data including XNLI; review evaluation split overlap before claiming independent results. Real misinformation verification should additionally use independently labeled **claim-evidence pairs**, event/claim-level context and a held-out domain test (e.g. [FEVER](https://fever.ai/dataset/fever.html) with reviewed evidence pairing and splits; do not treat claim-level NotEnoughInfo as a neutral sentence-pair label automatically).

```bash
python scripts/evaluate_labeled_nli.py --input /path/to/xnli.test.tsv --format xnli --languages en hi --per-label 20
# Explicit opt-in: run actual local neural inference and report metrics separately.
python scripts/evaluate_labeled_nli.py --input /path/to/xnli.test.tsv --format xnli --languages en hi --per-label 20 --with-nli
```

For own labeled data, select `--format jsonl` and supply rows with unique `id` per language, `language`, `premise`, `hypothesis`, `label` (entailment/contradiction/neutral) and non-empty `source` provenance. Example **fictional contract row**, not independent evidence:

```jsonl
{"id":"demo-1","language":"en","premise":"The fictional road closes for 2 hours.","hypothesis":"The fictional road closes for 2 hours.","label":"entailment","source":"authored demonstration"}
```

Select 1–4 distinct languages and 1–100 cases per gold label; deterministic hash-ranked stratified sampling (same file/seed/selection), dataset SHA-256 and per-label counts, not a cherry-picked subset. Fails if any selected stratum lacks enough labels; no invented rows or dropped long pairs. The report includes confusion matrix, coverage, accuracy counting unresolved as incorrect, selective accuracy and per-language/label metrics. Offline rule `insufficient` maps to **unresolved**, not neutral. A real NLI neutral prediction is separate from model abstention. No source text, passwords or secrets are printed as metrics. When `--with-nli` cannot complete, no neural accuracy is returned and the CLI exits nonzero.

No independent external dataset or actual neural weights were downloaded or run during this phase. The importer and metrics are verified with explicitly authored fixtures; the user/operator must run a reviewed dataset and actual model before making accuracy claims.

## Remaining limitations and next work

- No model-based factual verification, deepfake detection, source authentication, full semantic event grounding, arbitrary translation, or independently demonstrated accuracy.
- Real held-out misinformation/NLI evaluation and calibration (including adversarial paraphrases and independent Marathi data), actual model latency/memory testing, and deployment/browser testing are outstanding.
- Phase 9 storage is still a single-instance private pilot, not production-grade identity or persistence. Phase 10 does not change authentication, sharing, provider cost budgets or scheduled monitoring.
