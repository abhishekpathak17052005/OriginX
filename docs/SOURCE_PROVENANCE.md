# Phase 8 — Source provenance and document evidence

Phase 10 upgrades newly generated source trail reports to contextual evidence reasoning v2. Existing saved reports retain their original version; rebuild to use the new engine. See [Phase 10](CONTEXTUAL_EVIDENCE_REASONING.md).

## What is delivered

The source trail lab distinguishes **observed document text**, **explicit references**, and **possible dependencies**. It does not identify the original author, authenticate a publisher, reconstruct actual diffusion or issue a fact verdict.

- Open `/source-provenance` with the backend and frontend running. Choose Fictional case and Build source trail. Four fictional observations cover an original-looking notice, matching reprint, changed-duration story and undated observation. Inspect two resolved declared references, one unresolved reference, one possible shared-source group, two possible earliest dated observations, and the declared/referenced primary review lead.
- Choose Submitted documents to paste up to 12 authorized texts, at most 25,000 Unicode characters each (also subject to the global request byte limit). URLs are citation metadata, never fetched by the submitted mode. Enter a claim, optional reported dates/publishers/roles and up to 20 reference URLs per document. Acknowledge authorization. Do not submit sensitive material.
- Choose Approved retrieval to select up to three preconfigured public HTTPS documents. Successful retrieval and extraction is separate from page-reported metadata. Failed retrieval is explicit, with no fictional fallback.
- Export the report as JSON locally. The backend does not persist these texts or snapshots; retain original authorized source material separately if needed to verify the hashes. At most five passages per snapshot are returned, each at most 280 code points; the full body is not returned or stored.
- `/demo` now includes source trail as its fifth fictional stage. Evidence Intelligence Graph records a SHA-256 of the compact UTF-8 JSON array `[title, description]` of its displayed title and snippet, not article bytes. Existing credibility scoring is unchanged.

## How the trail is constructed

- SHA-256 of exact UTF-8 extracted/submitted text; a second SHA-256 of normalized text; for retrieval, SHA-256 of received response entity bytes before decoding and extraction. A match documents content identity only, not authenticity, observation time, authorization or ownership.
- Exact Unicode code-point offsets (exclusive end) and passage hashes identify bounded text slices. Sentence splitting is heuristic (punctuation and newlines); long or incomplete slices abstain. Passages are ranked by directional candidate availability, shared claim terms and position, not probability of correctness. The underlying reasoner is the Phase 7 rule engine.
- Reference arrows go from referencing document to referenced document. Tracking query keys are removed for matching; fragments are ignored; other query keys retained. If more than one observed revision matches a URL, the reference remains ambiguous. Explicit links are not copying, independence, endorsement or proof of truth.
- Conservative possible-dependency edges connect equal normalized URLs, reported publishers, normalized text, or Jaccard similarity of at least 0.80 over five-word shingles (minimum 15 distinct shingles in each text). These are heuristic connected components; even singleton groups are **not** verified independent.
- Explicit timezone timestamps are converted to UTC. A calendar date without timezone is an interval spanning UTC midnight minus 14 hours to following midnight plus 12 hours. Earliest candidates are any known interval that starts no later than the minimum upper endpoint. Missing or invalid dates are unknown and may precede everything in the collection. Primary leads are declared primary documents or documents referenced within the collection.
- Submitted metadata is unverified. Retrieved canonical URL, publisher, authors and dates are page-reported only. All documents and source URLs must be independently reviewed.

## Retrieval configuration, disabled by default

Set a server-side environment variable in `backend/.env` or deployment environment using an exact JSON ID-to-URL mapping, **only after the operator has verified permission to retrieve the specific public document and reviewed its content/terms**. Illustrative placeholder (not a recommended live source):

```env
EVIDENCE_APPROVED_URLS='{"authorized-notice":"https://example.com/notice"}'
```

The default is empty. IDs are limited to ASCII letters, digits, underscores and hyphens. At most 12 exact URLs may be configured. URLs must be lower-case DNS HTTPS hosts, ordinary port 443, without credentials, query, fragment, raw IP literals, local suffixes, unsafe path segments or redirects. Approved retrieval accepts IDs only, validates all resolved IP addresses, pins a selected public address for the TLS connection, uses the original hostname for certificate verification and SNI, and does not use environment proxies, credentials, cookies, scripts or link traversal. Response limit 512 KiB; only strict UTF-8 plain text or HTML article/main block extraction; no compression, paywall bypass, PDF, dynamic rendering or arbitrary crawling. Response framing and incomplete bodies are checked. HTML can be incomplete or malformed, and article/main extraction is not guaranteed complete.

Socket timeouts are 5 seconds, with a 12-second elapsed check at retrieval boundaries and during body reads. System DNS and HTTP header parsing are not guaranteed to honor a strict total wall-clock deadline. Sequential retrieval of three documents may be slow. Current tests use controlled transports, DNS and TLS mocks, not a live source. Before enabling in a public deployment, require network egress controls denying private/metadata targets (including translated/routed addresses), distributed budgets, strict worker deadlines and an isolated retrieval worker. The authorization checkbox is not user authentication or proof of permission.

## API contract

- `GET /analysis/provenance-sources`: configuration status (`not_configured`, `configuration_invalid`, `configured_not_verified`) and approved public IDs/URLs. Status is not a connectivity check.
- `POST /analysis/source-provenance`: `{"mode":"synthetic"}`, or `{"mode":"submitted","claim":"...","authorized":true,"documents":[{"body":"...","title":"...","role":"unknown"}]}`, or `{"mode":"approved_fetch","claim":"...","authorized":true,"source_ids":["authorized-notice"]}`. Retrieval reports `completed`, `partial`, or `unavailable`; never swaps in simulated documents. Unknown IDs reject before any network request.
- `GET /health/capabilities`: configuration-only `approved_evidence` state.

## Public-source excerpt challenge

Run from backend:

```bash
python scripts/benchmark_public_sources.py
python scripts/benchmark_evidence_reasoning.py --check
python -m pytest -q
python scripts/verify_demo.py --iterations 3
```

The reproducible challenge is in `benchmarks/public_source_reasoning.json`. It uses short cited excerpts from five NASA/USGS public science pages and 17 developer-authored claim variants/semantic labels. The excerpts are offline fixtures, not output from live OriginX retrieval, not independently labeled misinformation samples, and not a held-out accuracy study. The script reports all mismatches, including abstentions, without treating them as desired labels or using an accuracy gate.

| Intended label | Predicted support | Predicted contradiction | Predicted insufficient |
|---|---:|---:|---:|
| Support (7) | 2 | 0 | 5 |
| Contradiction (5) | 0 | 1 | 4 |
| Insufficient (5) | 0 | 0 | 5 |

8/17 label matches (47.1%); directional outputs 3/17 (17.6%); 3/12 intended directional examples classified (25%). All three observed directional predictions matched the authored label, but the sample is too small and curated to claim precision. Nine relevant pairs abstained, including multi-quantity descriptions, parentheses and paraphrases. This motivates evaluated semantic/NLI models and better scope handling rather than simply loosening thresholds.

## Remaining work

Independent multilingual real-world evaluation, local NLI weight provisioning and validation, authenticated per-user case ownership with retention and deletion, replayable provenance storage, isolated/deadline-bound crawling with deployment egress enforcement, and deployed browser testing. No background crawler, verified source origin, signed proof, or production safety certification is claimed.
