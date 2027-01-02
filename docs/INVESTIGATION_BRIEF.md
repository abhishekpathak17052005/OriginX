# Phase 27 — Unified investigation brief

## Run the judge demo (about 3 minutes)

Start the backend and frontend using the [repository quick start](../README.md#quick-start). Open `/investigation-brief` from the landing page's **Try the demo** link, workspace sidebar, or dashboard.

1. Select **Fictional demo** and click **Run fictional investigation**.
2. **Claim findings:** three explicit statements in a fictional city bulletin; one conflict (road closure, 2 vs 3 hours), one support-only wording candidate (150 minutes vs 2 hours 30 minutes), one insufficient (library closure). These are not real-world veracity decisions.
3. Choose **E1 · Support candidate**. Two submitted observations have the same normalized text and count once. Compare E2's changed duration and the exact cue offsets.
4. **Discovery trace:** inspect which passages were prioritized in each bounded local round and why terms are still missing. The unrelated gardening excerpt is not prioritized but remains visible in the registry and is audited against every claim.
5. **Review & export:** download the full JSON, including original observations, exact content hashes, methods, evidence IDs, scope checks, trace and review actions.
6. **My evidence:** submit a new claim with excerpts and optional metadata. The same workflow runs on the new content. Editing an input clears stale findings.

For propagation, image comparison, activity replay and a separate source-provenance exercise, use the existing `/demo`. Private authenticated review remains at `/investigations`; a brief is **not** automatically stored there or represented as a real human judgment.

## API

`POST /analysis/investigation-brief`

Fixed demo: `{"mode":"demo"}`. The server rejects user-supplied claims, records or anchors in demo mode.

Submitted sample:

```json
{
  "mode": "submitted",
  "claim": "The training lasts 150 minutes.",
  "records": [
    {"role": "seed", "passage": "The training lasts 150 minutes.", "publisher": "Submitted bulletin"},
    {"role": "candidate", "passage": "The training lasts 2 hours and 30 minutes.", "publisher": "Submitted schedule"}
  ],
  "anchors": ["training"]
}
```

Limits: 1–4 explicit semicolon/newline-delimited claim parts, 1–12 records, 2,000 characters per claim or passage, at most 8 literal anchors. Each record has optional publisher, HTTP(S) URL (metadata only), publication date (YYYY-MM-DD), and seed or candidate role. Requests are bounded to 512 KiB, rate-limited and capacity-limited. No arbitrary URL is fetched. No model, external search, history/database writes, or source authenticity check is performed. Browser may attempt the application's pre-existing optional font request; no source text is sent there. It works with fallback fonts when blocked.

## How it works

- Quality service establishes canonical evidence IDs in input order from normalized SHA-256 groups. Every original exact observation, supplied role, URL, and exact SHA-256 is preserved. Representative text is the first observation; grouping is not proof of copying or independence.
- Adaptive discovery ranks only the submitted candidate pool; seed-only inputs produce a plan. Temporary discovery IDs are mapped back to canonical IDs by normalized fingerprint. The lexical coverage bars measure prioritized passages only, not truth.
- Context triage ranks representatives within the full collection using its existing BM25-style lexical passage ranker. Exact spans use Unicode code-point offsets. No privileged upstream questions enter this ranking.
- Scope audit evaluates **every** claim–representative pair, including unprioritized passages (maximum 48 pairs). It exposes rule candidates, quantities, dates, entity anchors, quote cues, reciprocal conflicts and uncertainties. Final findings use the full audit, not just the search results.
- No new model, training or accuracy claim. Human review and optional local semantic review remain separate tools. All supplied metadata and claims are unverified.

## Verify locally

From `backend` (use the virtual environment created in quick start):

```bash
python -m pytest -q
python scripts/verify_investigation_brief_http.py
python scripts/verify_brief_export.py /path/to/originx-fictional-brief-*.json
```

The last command compares the embedded SHA-256 against compact, sorted-key, UTF-8, Unicode-unescaped canonical JSON excluding the top-level `report_sha256`. Different whitespace/key order is fine. The fingerprint is not a digital signature, authorship proof, or proof the underlying claims are true. Anyone with the report can modify it and recompute a hash.

Browser smoke (requires a free port 5173, Node, frontend dependencies, and Chromium):

```bash
# from repository root
npm ci --prefix frontend
python -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt playwright==1.51.0
python -m playwright install chromium
python backend/scripts/verify_investigation_brief_browser.py
```

The CI job installs Chromium with OS dependencies and runs the browser smoke against a temporary production build and isolated backend. It checks navigation, exact evidence IDs, original duplicate observations, trace, download verification, submitted input validation/recovery, stale-report clearing, and mobile width. The HTTP smoke checks real loopback responses, no configured providers, metadata validation, bounded input, Unicode, repeatability, and preservation of unprioritized contradiction candidates. These are functional tests, not evidence of factual accuracy or real human annotation.
