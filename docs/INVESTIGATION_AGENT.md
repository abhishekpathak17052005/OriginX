# Phase 17 — bounded investigation agent

The workspace at `/investigation-agent` runs a stateless, two-round investigation over up to four explicit claim parts. It uses the existing contextual reasoning engine (not the experimental NLI adapter). It does not issue a fact verdict.

## Judge walkthrough (no keys)

1. Open **Investigation agent** in the workspace sidebar and select **Run fictional investigation**.
2. The three independent claim parts describe a road closure, a training duration, and a library closure. All are fictional.
3. Round 1 retrieves two copies of the same fictional road notice and one training statement. The duplicate is represented by one evidence ID with two observations; the training duration matches despite different units.
4. Round 2 selects the follow-up query based on the first round's coverage. A conflicting road notice appears. The library closure remains unresolved. Both versions of the road notice remain visible.
5. Open a candidate's evidence ID to inspect the exact passage and observation provenance. Expand the trace and limitations. Export the JSON if desired.

Expected result: 3 claim parts, 3 unique passages, 4 observations, 6 simulated lookup steps, one conflicting part and one insufficient part. There are no real source URLs, model calls or HTTP requests.

## Modes and API

`POST /analysis/investigation-agent`

| Mode | Input | Network behavior |
| --- | --- | --- |
| `demo` | `{"mode":"demo"}` | Fixed fictional fixture only |
| `submitted` | `{"mode":"submitted","claim":"Statement one; Statement two","passages":["A complete statement."]}` | No external retrieval; evaluates passages and generates a plan |
| `live` | Same as submitted, with `"mode":"live","allow_external_search":true` | Explicitly authorized claim-derived queries go to NewsAPI; pasted passages do not |

Configure `NEWSAPI_KEY` on the backend for live mode. The UI calls out external disclosure and resets consent when mode changes. There is no database write, automatic claim publication, or article URL fetching in this route. Exports are consciously initiated by the user.

## Agent design

- **Plan:** explicit semicolon/newline decomposition, maximum four parts. No inferred conjunction split or generated claim content. Review decomposition in the UI.
- **Retrieve:** one neutral search per part; snapshot all first-round evidence before planning the second round. Phase 18 continues the neutral ranking at page 2 when the first live search returned usable but unaligned snippets. Otherwise the follow-up targets corrections/denials for supporting candidates, original reports for opposing candidates, official records for conflicts, or records/evidence if insufficient. It inspects up to four adaptive candidates and prioritizes distinct unseen passage fingerprints, retaining at most two. Repeats can fill remaining slots; their observations preserve provenance. Searches are English NewsAPI snippet searches, not exhaustive opposed-source retrieval.
- **Compare:** apply contextual passage reasoning to every claim part against every retained passage. Keep support, contradiction, and insufficient candidates separate. Keep conflicts instead of choosing a winning source.
- **Trace:** each query records its part, purpose, search string, outcome, strategy, page, candidate limit, returned usable candidates, selected observations, new passage count, evidence IDs and whether the query was shortened. Each evidence ID groups exact normalized copies with original observed text, metadata, and query IDs. The register does not guarantee publisher identity, independent reporting or article authenticity.
- **Stop:** two rounds, at most eight provider searches, two retained snippets/search (up to four inspected for an adaptive live follow-up), a six-second timeout/search, a 256 KiB provider response cap, 28 total unique passages, 12 optional submitted passages. Up to two concurrent requests per worker; the existing analysis rate limiter covers the route. No redirects or user-selected network destinations in the adapter.

No results, errors, unconfigured provider and timeouts are distinct. Authentication/authorization failures and quota rejection stop further provider requests for that investigation. An unresolved claim remains unresolved even if a search fails. Metadata links are not automatically opened. Query normalization and term limits can alter search recall; trace is available for human inspection. A claim matching a snippet is not proof of truth. Decomposition is deterministic, not a general-purpose semantic parser, and multi-clause or specialized paraphrases may remain unresolved. Real live source quality must be tested with an authorized provider key and reviewed against full primary documents.

## Verification

```bash
cd backend
python -m pytest -q tests/test_investigation_agent.py
cd ../frontend
npm run build
```

Tests use fixed fixtures and HTTP mock transport; no live credentials are required. The offline investigation is a functional demonstration, not a real-world accuracy benchmark. Phase 16's experimental adapter remains unpromoted.

## Phase 18 measured validation

See [the real-data replay report and reproduction protocol](INVESTIGATION_VALIDATION.md). The Phase 18 policy matched the neutral fixed-ranking baseline and reduced repeated retrieval in the curated corpus. The contextual reasoner still abstained on all 486 development claims, including when given their attached answers. No live-provider accuracy or open-domain verdict readiness is claimed.

## Phase 19 optional semantic review

After completing a report, the user may explicitly run a separate pinned local NLI second opinion. See [the semantic review protocol, actual frozen-model results and remaining blockers](INVESTIGATION_SEMANTIC_REVIEW.md). Rule findings and search traces are unchanged; the model is not authorized to issue factual decisions.
