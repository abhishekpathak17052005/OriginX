# Phase 24 — Adaptive evidence discovery

The Investigation Agent includes a separate, optional discovery workflow at `/investigation-agent#adaptive-discovery`. It works without an API key in plan and local modes and can use the existing fixed NewsAPI provider only with explicit consent. It does not replace ordinary neutral continuation, change factual verdicts, or promote an NLI model.

## Workflow

1. Enter 1–4 explicit claim parts and optionally up to 12 initial source passages. Load a fictional example or copy up to 12 single-line passages from the current investigation.
2. Tokenize claim and evidence using Unicode-aware lexical matching. Display which distinct claim terms appear in existing passages and which remain absent. This is a retrieval diagnostic, not claim coverage in the semantic sense.
3. Generate a deterministic research question and bounded claim-derived query. Missing terms are prioritized (numeric terms, then longer terms, then alphabetically); up to four missing terms and two observed anchors. With no evidence, use a neutral query of up to six claim terms. With no eligible missing terms, request another independent record or possible correction.
4. In local mode, use BM25 over up to 40 submitted candidate passages. The fixed second-round (or seeded) ranker adds 0.75 times BM25 of missing claim terms to the whole-claim score; select up to two positively matching, previously unseen normalized passages. In live mode, request at most two snippets from the fixed NewsAPI endpoint and rank those snippets using the same lexical selector. Repeated identical queries use page two, not page one again. Local scoring is not a representation of NewsAPI's ranking.
5. Recompute gaps after each search. Round-robin across parts for at most two rounds, eight searches total and sixteen added passages. Plan mode produces one plan per part without executing a search. Existing passage-only contextual rules independently produce candidate relations; generated questions never enter the premise. Even complete lexical coverage does not prove a claim.
6. Review the query trace, before/after terms, exact retained passages, source-link metadata, candidate relations, outstanding question and exportable JSON. Normalized duplicate passages are counted once; differing text is not evidence of independence.

## API and safeguards

`POST /analysis/adaptive-discovery` accepts a strict object:

```json
{
  "mode": "local",
  "claim": "The fictional North Bridge reopened on Monday.",
  "seeds": ["The fictional North Bridge was closed."],
  "pool": ["The fictional North Bridge reopened on Monday."],
  "allow_external_search": false
}
```

- Modes: `plan`, `local`, `live`. Only local accepts a nonempty pool, and only live accepts the strict boolean consent flag set to true. All text must be valid Unicode, not empty, at most 2,000 characters per claim/passage; 2 MiB body limit. rate and worker limits apply.
- Offline modes cannot invoke the external provider. Live queries use only bounded, quoted normalized claim-derived terms, never arbitrary URLs, instructions, or pasted evidence text. The selection of terms can expose which claim terms appear in evidence; explicitly disclose this to users. Do not submit confidential claims. Only fixed HTTPS NewsAPI search is available; no arbitrary website fetch. Six-second timeout per call, two provider results, provider rejection or unconfigured state stops remaining calls; timeout/error recorded without declaring a claim false.
- No persistence, neural inference, external model calls, source authentication or truth decisions. NewsAPI snippets are unverified; source links must be inspected separately.
- No real browser or configured live provider was validated in this phase. Mocked provider behaviors and provider-disabled real local HTTP contracts were tested.

## Equal-budget public replay

Pinned 591-case Phase 21 English AVeriTeC research pilot, distinct identity groups (CC BY-NC 4.0). Both arms use identical first two passage selections and at most two additional unseen normalized passages. Neutral continuation uses the original lexical ranking; adaptive continuation boosts missing claim terms. No upstream questions or gold labels are supplied. Target is the known upstream attachment (matching normalized copies accepted), not a gold relevance judgment. Whole original claim is used per query. A second replay uses a 40-item pool (one target, 39 hash-determined distractors). Parameters and candidate order fixed; no private data or raw licensed source records committed.

| Pool | Measure | Initial 2 | Neutral 4 | Adaptive 4 |
|---|---|---:|---:|---:|
| 591 | Known attachment hits | 363 | 400 | 399 |
| 591 | Mean lexical coverage | 46.79% | 59.87% | 65.11% |
| 40 | Known attachment hits | 459 | 495 | 494 |
| 40 | Mean lexical coverage | 39.15% | 46.93% | 48.31% |

In the full pool the adaptive policy improved coverage in 254 cases and reduced it in 13, but gained eight known attachments and lost nine. The bounded pool had 92 coverage improvements, three regressions, five attachment gains, six losses. Adaptive discovery is useful as a gap exploration tool, not as a superior retrieval default. Higher lexical coverage may include irrelevant or contradictory passages. The pilot was previously exposed, the distractors are not independently judged hard negatives, and this is not blind live retrieval or independently verified accuracy. No change to production reasoning or model thresholds is justified.

## Reproduction and QA

From `backend/` with the pinned pilot available in ignored noncommercial research storage:

```bash
PYTHONPATH=. python scripts/benchmark_adaptive_discovery.py \
  --pilot ../research_work/phase21-domain-pilot/public_pilot.jsonl \
  --out ../frontend/src/app/data/adaptiveDiscoveryReport.json
python -m pytest tests/test_adaptive_discovery.py -q
python scripts/verify_adaptive_discovery_http.py \
  --pilot ../research_work/phase21-domain-pilot/public_pilot.jsonl
```

Actual local checks: 26 new regression tests; 574 backend tests passed across the suite; frontend Vite production build succeeded; 31 isolated HTTP responses passed expected contracts (26 HTTP 200, four 422, one 413), replaying the same 24 selected public claims with 12 candidates each (22 exact attached passages found). This replay is a contract check, not a separate performance estimate. Browser visual validation is pending because the local Chromium binary is missing. Live provider validation requires a configured key and an authorized network.

Next: obtain independent judgments of whether retrieved passages actually address claim-specific research questions, including challenging distractors, dates, numbers, negation and Hindi/Marathi. Improve discovery quality without rewarding word overlap alone.
