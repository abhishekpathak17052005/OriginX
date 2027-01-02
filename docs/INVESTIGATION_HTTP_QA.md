# Phase 22 — investigation HTTP integration and evidence replay

**Functional contract: passed. Automatic factual adjudication: not ready.** This phase verifies the actual running FastAPI routes over loopback TCP using an isolated Uvicorn server and an automatically deleted SQLite database. It does not use production records, credentials, external services or a live browser. The synthetic case lifecycle tests the persistence contract; the public replay uses real upstream case/question/answer text already imported for Phase 21.

## Defects reproduced and fixed

| Before | After |
|---|---|
| Escaped lone Unicode surrogate in an investigation passage caused HTTP 500 without the normal request/cache/CORS headers. | Invalid Unicode and embedded NUL in claims or passages are rejected as 422 before hashing or model calls. The agent filters malformed provider text and invalid metadata without discarding valid observations. |
| Reading a corrupt saved document returned modified body text with the original SHA-256 and possibly an old report. Re-analysis already refused a body hash mismatch, but malformed stored JSON could fail outside its error handler. | Both reads/export data and re-analysis verify stored snapshot structure and exact body fingerprint, refusing mismatches/invalid JSON as 409. Malformed stored report JSON and inconsistent missing-report metadata also fail closed. No raw corrupt text is returned. |

Stored fingerprints are consistency checks, not tamper-proof signatures or proof of source authenticity. A database administrator who modifies both content and hash is outside this check's threat model. Case metadata fields are structurally checked, not independently signed. Use a trusted backup/operator recovery process if a stored snapshot is corrupt; do not silently rewrite hashes to approve it.

## Actual recorded full run

138 measured JSON HTTP responses plus one separate CORS preflight. Every expected status and applicable no-store, request-ID, CORS, content-type and referrer header check passed. Only 120 responses are successful (118 HTTP 200 + 2 HTTP 201); **18 expected safe errors** are part of the successful test, not 18 runtime failures.

| Workload | Requests | Median | Nearest-rank p95 |
|---|---:|---:|---:|
| Health/capabilities | 2 | 29.2 ms | 43.1 ms |
| Fictional offline demos (including three languages) | 5 | 43.9 ms | 140.4 ms |
| Configured absent-provider/model handling | 6 | 45.9 ms | 48.0 ms |
| Validation/size limits | 6 | 43.9 ms | 44.1 ms |
| Private case lifecycle | 23 | 44.2 ms | 119.4 ms |
| Public contextual reasoning | 24 | 43.9 ms | 45.6 ms |
| Public submitted investigation | 24 | 43.9 ms | 44.1 ms |
| Public submitted provenance | 24 | 43.9 ms | 47.8 ms |
| Public frozen semantic review | 24 | 67.9 ms | 103.9 ms |

These are descriptive timings from one sequential local HTTP run, including serialization, loopback and the model cold load among the semantic requests. The p95 statistic may exclude the slowest request; there is no production latency, throughput, live provider availability, reliability SLA or concurrent load measurement here. User-facing browser rendering and downloads are not included.

### Synthetic operational workflows

Health and server capabilities; CORS preflight for bearer requests; fictional demo evidence, narrative, risk and media; English, Hindi and Marathi offline reasoning; unavailable NewsAPI / approved-source / local neural model; refusal to retrieve externally without consent; malformed Unicode and oversize requests. Private lifecycle uses two temporary provisioned users: authentication, case creation, evidence add, analyze, exact digest validation, cross-owner denial, stale versions, closed/reopen, corrupt body and invalid JSON denial, report invalidation on document deletion, full case removal, logout and revoked session. The test deliberately modifies only its temporary fixture, then restores it. The CI workflow runs this key-free subset, requiring no external model or research corpus.

### Actual public case replay (research only)

The source is the pinned, already exposed [AVeriTeC Phase 21 public practice pilot](DOMAIN_CORPUS_COLLECTION.md). 583 of 591 candidate rows meet the fixed eligibility criteria (single-part nonempty claim, bounded valid evidence). Select 12 with upstream India location metadata and 12 otherwise, sorting IDs within strata by a protocol-salted SHA-256; selection does not inspect labels or model outputs. The language is English, not an Indian-language benchmark. No original article was retrieved or source fidelity/third-party rights independently checked. The data is used only for local noncommercial research; no raw claims, source passages, per-case results or URLs are published in Git.

Across those 24 cases:

- All 72 requests to contextual reasoning, submitted investigation and source-provenance succeeded with expected structural contracts.
- 24/24 contextual and agent whole-pair rule outputs agreed. **All 24 were insufficient.**
- All 24 exact document fingerprints matched; returned offsets and excerpt hashes matched the original evidence. All 55 returned provenance excerpts were insufficient.
- With the unchanged pinned, frozen MiniLM loaded offline, the separate semantic-review endpoint completed all 24 pairs. Forward predictions: 16 abstained, 7 neutral, 1 contradiction. The single directional result was one-way model-only review; 1 reverse comparison and **0 reciprocal leads**. No original rule outcome changed and no model was promoted.

Candidate coverage is low. Agreement and HTTP completion are not correctness. There are no independent gold NLI pair labels for these inputs; case-level verdicts do not establish individual passage relations. This is a small deterministic sample of previously exposed, unreviewed upstream extractive answers, not a private blinded or representative end-to-end benchmark. Other real-world and multilingual cases need the independent validation workflow before asserting reliability.

## Reproduce

From the project root in the backend Python environment, run the key-free real HTTP subset:

```bash
python backend/scripts/verify_investigation_http.py
```

For the same public sample, first reproduce the Phase 21 noncommercial research pilot using [the pinned import instructions](DOMAIN_CORPUS_COLLECTION.md). To add frozen model checks, provision the exact local model as documented in [NLI validation](NLI_VALIDATION.md) and install the optional CPU inference dependencies. The following command runs all 138 checks (plus preflight); omit `--frozen-model` for the 114-request key-free public replay.

```bash
python backend/scripts/verify_investigation_http.py \
  --public-pilot research_work/phase21-domain-pilot/public_pilot.jsonl \
  --acknowledge-noncommercial \
  --frozen-model backend/models/phase11-nli \
  --out research_work/phase22-http-qa-replay.json
```

The script intentionally uses no developer .env provider keys, selects a loopback ephemeral port, provisions temporary test-only analyst credentials, and removes its temporary database on exit. It accepts only the exact pinned public pilot and frozen model inventory, never a private holdout. Optional report output is aggregate-only and must use a new ignored path or a private location outside the repository. The recorded aggregate snapshot is `frontend/src/app/data/investigationHttpQaReport.json`, displayed in the Investigation Agent Lab. Timing varies by machine/run.

**Remaining launch blockers:** live API credentials and provider quotas, browser flows including downloads and expired-session behavior, deployment smoke against the actual target, representative independent multilingual annotation, and model release eligibility. Until those are verified, do not describe OriginX as an automatic fact checker.
