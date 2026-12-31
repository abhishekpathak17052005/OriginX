# Phase 7 — Evidence reasoning (baseline)

**Phase 11 update:** actual local model inference and public sentence-pair evaluation were subsequently completed. See [recorded results and remaining limitations](NLI_VALIDATION.md); the historical results below remain scoped to their own phase.

Phase 10 now uses contextual reasoning by default; explicit `rules` and `rules_and_nli` preserve this baseline contract. See [Phase 10 contextual methods and evaluation](CONTEXTUAL_EVIDENCE_REASONING.md).

## Why this matters

Keyword cues and embeddings measure wording or topical similarity. They do not establish support, contradiction, source reliability or truth. OriginX now returns a **separate** statement-level relation candidate on each retained graph passage and in a dedicated lab. Existing graph cues, verification scoring, and provenance grouping remain unchanged. No truth verdict is inferred from the new labels.

## Try it

Open `/evidence-reasoning` after starting the backend and frontend. Select English, Hindi or Marathi and run a fictional example. Try the 24-hour notice, 2-hour variant, equivalent 1,440 minutes and negation. Inspect the comparison values, rule explanation and the abstentions for different entities, times or uncertainty. No API credentials, downloaded model or database is needed. The same panels are available in the evidence graph, Verify Claim's evidence graph and guided demo. Export JSON for an audit trail.

## API

`POST /analysis/evidence-reasoning`

Fictional data:
```json
{"mode":"synthetic","language":"hi"}
```

Submitted text:
```json
{"mode":"submitted","claim":"The tunnel is closed for 2 hours.","passages":["The tunnel is closed for 120 minutes.","The tunnel is closed for 24 hours.","The tunnel may be closed for 2 hours."],"comparison":"rules"}
```

1–12 nonblank passages, max 2,000 characters each; fixed fictional mode rejects user text or NLI requests. No retrieval, external calls, or persistence from this endpoint. Request-size, per-process rate and concurrency limits from Phase 6 apply. Server errors and unavailable models must not be treated as factual results.

## Rule contract

- Unicode normalization includes decimal-digit normalization (e.g. २४ and 24).
- Exact remaining statement frame: compare exactly one measurement using exact Decimal arithmetic and explicit supported units in duration (seconds/minutes/hours), distance (meters/kilometers), mass (grams/kilograms), percent or percentage points. Different dimensions cannot be compared; dates, counts, ranges, currencies, multi-value statements and other units are outside this numerical rule.
- One supported auxiliary negation or standalone Hindi negation / Marathi terminal copula substitution can generate a polarity-flip candidate if the remaining wording exactly matches.
- Limited explicit confirmation/denial wrappers identify a *reported* stance only. Other attribution, conditional and approximate wording, compounds, questions and truncated source text abstain.
- Same-statement candidates reflect wording alignment, not independent confirmation. Relative dates in different records may refer to different calendar dates. No event identity or temporal resolution is attempted. Cross-language translations and paraphrases are outside the rules' alignment scope.
- The graph counts returned passages and deduplicated possible-provenance groups separately from legacy cues. A group may contain both directions. Counts do not verify independence. Only returned passages (at most 12 per article) enter the summary.

## Reproducible evaluation (not independent validation)

```bash
cd backend
python scripts/benchmark_evidence_reasoning.py --check
python -m pytest -q
python scripts/verify_demo.py --iterations 10
```

The 38 developer-authored fictional cases in `benchmarks/evidence_reasoning_cases.json` define the intended conservative rule contract, not real-world NLI labels or a held-out independent dataset. The script prints per-class precision/recall, directional coverage, a confusion matrix, language breakdown, and any mismatches. CI fails if a documented case regresses.

| Fixture result | Correct / expected |
|---|---:|
| English | 18/18 |
| Hindi | 10/10 |
| Marathi | 10/10 |
| Support candidates | 7/7 |
| Contradiction candidates | 11/11 |
| Insufficient alignment | 20/20 |

18/38 (47.4%) produced directional candidates; the 20 remaining cases intentionally abstained. All 38 matched their authored expectations. This does not establish accuracy on paraphrases, cross-language NLI, actual misinformation, or independently labeled events. Independently sourced/labeled realistic examples and error analysis remain required.

## Optional local NLI (adapter, not a provisioned model)

For a separate natural-language-inference comparison, an operator must obtain a trusted multilingual three-class NLI sequence classifier, review its license and model card (including supported languages and the label-index mapping), pin its exact 40-character revision, and provision its safetensors plus tokenizer/config files locally. Install compatible CPU PyTorch and `requirements-semantic.txt`. Set `EVIDENCE_NLI_MODEL_DIR` to that local directory. In it, create `originx-nli.json` containing:

- `model`: reviewed model identifier;
- `revision`: exact lowercase 40-character Git revision;
- `id2label`: keys "0", "1", "2", each mapped to exactly one of "entailment", "contradiction", "neutral", in the model's **documented** order. Do not guess the mapping.

The manifest is an operator attestation; the adapter does not independently authenticate model hashes or provenance. The configured directory is server-side only. Restart the backend after changing the model. `GET /health/capabilities` reports configuration presence only, not whether weights load successfully.

Choose "Rules + optional local NLI" for submitted passages or set `comparison` to `rules_and_nli`. The model receives the evidence passage as **premise**, claim as **hypothesis**. Loading is local-only with remote code disabled and safetensors required. The adapter serializes local NLI work, checks bounded inputs (512 tokens maximum or the model's lower limit), skips overlong pairs rather than truncating, and displays separate class scores with an uncalibrated top-score ≥0.85 and margin ≥0.20 gate. It never changes rule candidates, source weights, or truth scores. A missing/busy/failed model returns 503; rules-only requests remain independent. A model can be slow or resource intensive; isolate and benchmark it before public exposure.

No real NLI weights were installed or evaluated in this milestone. The integration's direction, abstention, long-input handling, error path and separation from rules were tested using mocked inference. Do not present it as a functioning multilingual semantic NLI model until an actual model is provisioned, tested and independently evaluated.
