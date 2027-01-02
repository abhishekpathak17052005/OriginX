# Phase 23 — Question-aware evidence triage

The new panel in the Investigation Agent (`/investigation-agent#evidence-context`) accepts a claim, up to four explicitly separated claim parts, and 1–12 exact passages. An optional research question accompanies each passage. Load a clearly fictional example or import up to the first 12 captured passages from the current investigation. No question is generated automatically. Live source authenticity remains outside this workflow.

## Method and safeguards

- Two independent field-level BM25 indexes cover answer and question text. Fixed k1 = 1.2, b = 0.75, positive IDF. Answer-only baseline is BM25(answer); contextual score is BM25(answer) + 0.75 × BM25(question). Weights are fixed rather than tuned against the pilot. Zero matches are unranked, ties use input order.
- Match status distinguishes answer/question overlap, answer only, question only, and neither. Missing claim terms are review prompts, not a contradiction. Exact character spans preserve the original passage, including Unicode combining marks; the client indexes Unicode code points. Each field returns at most 12 spans.
- Question metadata can never become the premise of the existing contextual reasoning engine. The existing candidate label and explanation are computed from the original passage alone, independently of rank. No new NLI model, threshold, or factual outcome is introduced.
- Fingerprints group normalized passage copies for the unique count (the records remain separately reviewable). Nothing establishes publisher independence. Ordinary lexical retrieval does not resolve synonyms, negation or multilingual equivalence.
- `POST /analysis/evidence-context` is stateless and rate/body limited. It accepts a strict JSON object with `claim` and `records` (each with `passage` and optional `question`). Bounds: claim/passage 2,000 characters, question 500, max four parts, 12 records, 512 KiB request. No search consent is needed because there is no external call, model or storage. Standard no-cache, CORS and response headers apply.

## Measured public development diagnostic

The exact pinned Phase 21 AVeriTeC-derived pilot (591 English cases, 591 distinct identity groups, CC BY-NC 4.0 research use) was queried using whole original claims. Target is the known upstream attached QA record, **not a gold relevance judgment or an NLI label**. All 591 claims were evaluated twice: a full pool of 591 records and a 12-record pool with 11 deterministic hash-selected distractors. Candidate order and distractors are fixed by the script seed; tie order does not use labels. No per-case evidence, URLs, text or model weights enter Git.

| Pool | Metric | Answer only | Question aware |
|---|---|---:|---:|
| 591 | Hit@1 | 303/591 (51.3%) | 412/591 (69.7%) |
| 591 | Hit@3 | 384/591 | 474/591 |
| 591 | Hit@5 | 407/591 | 491/591 |
| 591 | MRR | 0.596921 | 0.758660 |
| 591 | Unranked | 70 | 32 |
| 12 | Hit@1 | 458/591 (77.5%) | 517/591 (87.5%) |
| 12 | Hit@3 | 510/591 | 554/591 |
| 12 | Hit@5 | 519/591 | 556/591 |
| 12 | MRR | 0.819966 | 0.905402 |
| 12 | Unranked | 70 | 32 |

Full pool: 202 improved, 48 regressed, 341 unchanged (reciprocal-rank comparison). Bounded pool: 79 improved, 8 regressed, 504 unchanged.

**Do not claim 69.7% or 87.5% misinformation accuracy.** Upstream investigative questions were authored for those claims; they can contain privileged wording unavailable in ordinary search. This previously exposed public pilot is not an independent held-out evaluation. Distractors are randomly hash-selected, not adversarial hard negatives. Other passages may be relevant, and attached answers may fail to establish the proposition. There are no independently reviewed pair labels, live source results, or multilingual quality estimates here. User-entered misleading questions can worsen the ranking. The frozen semantic review and release gate remain unchanged.

## Reproduce

From `backend/` in an environment with the existing licensed, ignored pilot and project dependencies:

```bash
PYTHONPATH=. python scripts/benchmark_evidence_context.py \
  --pilot ../research_work/phase21-domain-pilot/public_pilot.jsonl \
  --out ../frontend/src/app/data/evidenceContextReport.json
python -m pytest tests/test_evidence_context.py -q
python scripts/verify_evidence_context_http.py \
  --pilot ../research_work/phase21-domain-pilot/public_pilot.jsonl
```

The benchmark rejects inputs whose SHA-256 does not match the pinned pilot. The HTTP checker starts an isolated loopback server with disabled external providers and a temporary case database. It replays the same 24 public cases selected in Phase 22, verifies exact passage/question preservation, offsets, answer-only relation invariance, leading-question behavior, strict validation, and request size enforcement.

Next: conduct a blind question-generation/selection study using independently reviewed evidence with realistic hard negatives, and separate source/context authentication from reasoning. No model promotion until the private release criteria are met.
