# Phase 19 — Guarded semantic second opinion

**Decision: provide model hypotheses for human review only; do not promote a decision-grade NLI model or alter the investigator's rule findings.** Phase 18 found zero directional rule results across 1,258 AVeriTeC case-attached comparisons. Actual frozen-model inference adds review signals, but the measured negation and coverage limits rule out automatic decisions.

## Runtime

1. Open `/investigation-agent` and run a submitted, live, or fictional investigation normally. It still uses the existing contextual rules and retrieval policy.
2. In the resulting report, click **Run local semantic review**. This explicitly sends the claim and exact retained passages to the OriginX backend for local inference, without running retrieval again or persistently saving text. The fictional demo remains model-free unless this extra action is taken.
3. The second-opinion panel shows the original contextual rule, the directional model prediction (evidence premise → claim hypothesis), the reciprocal diagnostic (claim premise → evidence hypothesis) for forward directional candidates, explicit scope cautions, and a review category. Follow evidence IDs to source observations. Export both reports together if desired.

The new `POST /analysis/investigation-semantic-review` accepts:
```json
{"claim":"The museum opens.","passages":["Visitors enter the museum."],"allow_local_model":true}
```

It re-derives the claim parts and contextual comparisons rather than trusting client-provided labels or IDs. Exact normalized duplicate passages are rejected so evidence IDs match the original ordered register. At most 4 parts and 28 passages are accepted, each within the existing 2,000-character limit. At most 12 pair comparisons are selected by round-robin across parts: directional contextual rows first, then descending shared Unicode terms and evidence order. This deterministic prioritization may miss low-overlap or multilingual relations. Unselected pairs are explicitly counted as unreviewed. Each eligible forward directional prediction receives one reverse comparison, for at most 24 model calls; inputs over 512 tokens are not truncated. The endpoint uses a worker-local semaphore, the existing rate limiter and the model lock. Model unavailability/busy/failure is atomic: no partial predictions returned, and original investigation remains unchanged. No URLs or external models are called.

### Policy

- Use the **same frozen** MiniLM revision and raw gate from [Phase 11](NLI_VALIDATION.md): minimum top score 0.85 and margin 0.20. The experimental Phase 13 adapter [failed external regression](NLI_REGRESSION.md) and is not loaded.
- Reciprocal agreement is a review heuristic, not a necessary condition for valid entailment or a guarantee of correctness. True entailment may be asymmetric.
- Explicit typed scope mismatch and disagreement with a directional contextual rule are routed to manual review. After the initial benchmark showed reciprocal negation mistakes, add a finite English/Hindi/Marathi marker hold for explicit negation, numeric characters, or qualifier/time terms **without directional rule alignment**. Markers are lexical cautions, not full scope parsing; no marker does not establish correctness. Raw forward and reverse predictions still remain visible for all held pairs.
- Only an unheld, same-direction reciprocal prediction is counted as a guarded reciprocal review lead. Even those leads require manual fact checking. Raw model probabilities are uncalibrated; no credibility score, source trust, fact verdict, or search planning is changed.

### Configure reviewed model

Follow [Phase 11 provisioner instructions](NLI_VALIDATION.md) with pinned revision `0a71e92a985b6e1ad1828cf67ce9c459639c1dca` for `MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli`. Set `EVIDENCE_NLI_MODEL_DIR` to the resulting local directory. The new route requires the exact known frozen inventory (including weights SHA-256 `91b323ccf247ec1e3b5925d566230bae7c52de8147e6062b42e250089a3fc80b`), revision, and class mapping. Existing integrity verification checks every inventoried file before load; local-files-only safe tensors, no remote code. Cached models are checked against the verified identity recorded on load. Other operator-selected NLI models remain available only in the existing Evidence Reasoning Lab; they are not accepted by this route. Keep the model directory read-only for the server. Weights and datasets are not included in Git.

## Recorded actual CPU results

Use the same known, pinned labeled selections from Phase 16 (no calibration selection or adapter training): XNLI 300 English/Hindi pairs, NaN-NLI 258 English negation pairs, IndicXNLI 150 translated Marathi pairs, and 72 authored fictional contrasts. Compare the unchanged one-way gate, reciprocal-only (same directional gate in both directions plus rule scope/disagreement hold), and reciprocal + the explicit scope marker hold. Scope-marker policy was revised on these diagnostics after the first evaluation; this is **not a fresh blind test**. No evaluation labels tune a model or gate.

| Diagnostic | One-way: leads / wrong | Reciprocal-only: leads / wrong | Scope hold: leads / wrong |
| --- | ---: | ---: | ---: |
| XNLI | 114 / 13 | 18 / 2 | 6 / 2 |
| NaN-NLI | 172 / 69 | 129 / 53 | 1 / 0 |
| IndicXNLI (translated Marathi) | 57 / 18 | 19 / 7 | 7 / 3 |
| Fictional contrast | 32 / 8 | 5 / 1 | 0 / 0 |

The NaN-NLI false-support count (gold contradiction predicted as entailment) falls from 39 to 30 to zero, **but the final variant permits only 1/258 directional review leads**. This is extremely low coverage, not perfect accuracy. XNLI and IndicXNLI retain errors and have worse directional precision after scope holds (2 of 6 and 3 of 7 leads wrong). Fictional contrast has no surviving lead. Do not deploy this heuristic as a decision or confidence gate.

Separately, run every eligible attached-answer comparison from the pinned [AVeriTeC Phase 15 intake](AVERITEC_RESEARCH.md) (CC BY-NC 4.0, local noncommercial research and permission requirements; raw case text remains ignored). AVeriTeC whole-case verdicts are not pairwise NLI labels.

| Descriptive signal | Pairs | Cases with ≥1 signal |
| --- | ---: | ---: |
| Contextual directional rules | 0 | 0/486 |
| One-way model directional hypothesis | 94 | 67/486 |
| Reciprocal-only review lead | 30 | 25/486 |
| Reciprocal + scope hold review lead | 6 | 6/486 |

78 of the 94 directional hypotheses were scope-sensitive and held for explicit human review; ten other one-way leads lack reciprocity. Of all 1,258 pairs, 2 exceeded the token limit, 751 abstained at the model gate, and 411 were model-neutral. These are coverage counts, **not accuracy**; the attached answers have no pair relation gold labels. This research runs all pairs, not the UI's 12-pair budget.

The [recorded aggregate JSON](../frontend/src/app/data/investigationSemanticReport.json) includes per-language diagnostics and wrong-directional counts. Use the investigation workspace's recorded validation panel. No individual scores, raw dataset examples, case IDs or URLs are published. No independent event-held-out OriginX labels were collected in this phase, and no automatic model promotion occurred.

## Reproduce locally

After provisioning the frozen weights and pinned research corpora using [Phase 16](NLI_REGRESSION.md) and [Phase 15](AVERITEC_RESEARCH.md), run in the existing Python ML environment from repository root (new out filename):

```bash
python backend/scripts/benchmark_investigation_semantic_review.py \
  --xnli-test research_work/nli-external/xnli.test.tsv \
  --nan research_work/nli-external/nan-nli/data/nan.csv \
  --indic-mr research_work/nli-external/xnli_mr.json \
  --research-dir research_work/averitec-v1 \
  --base backend/models/phase11-nli \
  --out research_work/nli-external/semantic_review_new.json \
  --acknowledge-noncommercial
```

Fixed data fingerprints and model inventory are verified before use. CPU thread count is set to two for the research run. Backend tests use fixtures to examine direction, selection, bounds, markers, consent, failure, and frozen-identity checks without model or dataset downloads in CI. Next promotion gate: independently annotated, permissioned event-held-out pairs with semantic, negation, quantifier, numeric, and Marathi scope checks, and a candidate whose directional precision **and coverage** pass predeclared held-out thresholds. The current model is not decision-grade.
