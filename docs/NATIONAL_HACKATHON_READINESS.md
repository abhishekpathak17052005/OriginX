# OriginX — National hackathon readiness
## Milestone 1: trust and evidence-native investigations

### Implemented
- Explicit unavailable, insufficient, limited, conflicting, supported and contradicted evidence states.
- No synthetic production fallback scores or platform metrics; X, Facebook and Instagram are visibly unconnected.
- Directional evidence index, not a calibrated truth probability. Relevant snippet stance from distinct recognized publishers forms a conservative heuristic; independent corroboration is still unverified.
- Six-hour cache reuse for new verdict schema only; legacy verdicts require re-analysis.
- Recorded parent/reply graph links, timestamp-aware earliest observed event, and explicit caveats. A reply does not prove influence, endorsement or the claim's origin.
- Claim DNA Lab at `/claim-dna`: stable normalized Unicode text fingerprint, exact duplicate counting, explainable candidate comparisons, changed-number and negation indicators. Paste observed variants or load explicitly fictional synthetic demo data. This runs without provider credentials or a database and never persists the input. A separate panel displays DNA candidates from collected Reddit events.
- Private/stateless verification by default; shared demo history requires explicit opt-in and a synthetic-only Supabase project. Anonymous direct table access is removed by SQL migration. This is not full user authentication or per-user persistence.
- Diagnostic endpoints require a configured token; URL investigator blocks local/raw IP/unsafe schemes, disables direct web page fetches and validates all resolved IPs before opening a TLS connection to a selected public IP. Dedicated isolated crawling is still required.
- Backend regression tests, frontend production build and CI workflow.

### Demo run (local)
```bash
cd backend
python -m venv .venv
# activate .venv using your platform's command
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
uvicorn app.main:app --port 8000
```
In another terminal:
```bash
cd frontend
npm ci
npm run dev
```
Open http://localhost:5173/claim-dna and select **Load synthetic demo**, then **Compare variants**. Show changed quantities, negation and related text. Call the search and propagation integrations only when a valid authorized provider is configured. An unavailable integration must be shown honestly. No credentials are required for the lab.

For optional demo persistence in a separate synthetic-data database, apply `backend/sql/init_supabase.sql`, set the backend-only `SUPABASE_KEY` to the service-role key, configure the URL and set `ORIGINX_SHARED_DEMO_HISTORY=true`. Never use real users' claims in this configuration. Do not expose keys in the frontend, and do not apply the schema to an existing production DB without backup and review.

### Milestone 2: semantic Claim DNA (Phase 1 implemented)

- Optional pinned local multilingual E5 embeddings, CPU inference, explicit fallback or strict semantic mode, separate lexical overlap and semantic cosine scores.
- Cross-script candidate filtering and English/Hindi/Marathi fictional demo, with numerical digit normalization and heuristic negation signals.
- Reproducible 36-pair fictional benchmark (12 calibration, 24 held out). Semantic candidate retrieval at the preconfigured 0.85 threshold finds 12/12 related evaluation pairs, with five unrelated false positives; it is not factual equivalence.
- [Installation, measured benchmark, and limitations](CLAIM_DNA_SEMANTIC.md).

### Milestone 3: evidence intelligence graph (Phase 2 implemented)

- Interactive graph and timeline at `/evidence-graph`, also integrated into Verify Claim using original provider snippets without re-querying.
- Passage-local support/challenge word cues with explicit limitations, conflicting cues, citation links and unknown date states.
- Deduplicated observations and possible shared-reporting groups, including near-identical cross-publisher snippet grouping; counts are not independent corroboration.
- Explicit synthetic demo and JSON export. NewsAPI failure returns no invented articles.
- [Feature scope and reproducible demo](EVIDENCE_INTELLIGENCE_GRAPH.md).

### Milestone 4: narrative evolution and spread intelligence (Phase 3 implemented)

- Timestamped observation replay and distinct variant fingerprints, with duplicate and conflicting ID handling and unknown timestamp disclosure.
- Similarity / mutation candidates separate from explicit recorded parent references; sample-only platform and reply counts.
- Fictional demonstration, authorized JSON import, and bounded Reddit collection with partial/unavailable state; Verify Claim reuses the collected Reddit sample and Claim DNA.
- [Method, limitations and demonstration](NARRATIVE_EVOLUTION.md).

### Milestone 5: risk alerts and walk-forward replay (Phase 4 implemented)

- Fixed-window declared-coverage validation; missing, partial and conflicting windows cannot establish a rate baseline.
- Explainable rolling median/MAD surge thresholds, reference-relative wording-cue bursts and conditional rising-count extrapolation (not a truth risk or calibrated prediction).
- Three explicitly fictional replays, authorized monitoring-window JSON import, per-window audit and full JSON report export at `/risk-alerts`.
- Walk-forward comparison on issued forecasts: fictional surge MAE 4.00 vs persistence 3.75. Real-world predictive capability is unvalidated; no monitoring scheduler or notifications.
- [Reproducible demo, rules, API and limitations](RISK_ALERTS.md).

### Milestone 6: media forensics and visual claim DNA (Phase 5 implemented)

- Byte and orientation-normalized raster fingerprints, coarse visual similarity candidates, allowlisted metadata with GPS values withheld, and visual difference maps from supplied reference pairs.
- Three labeled synthetic image comparison scenarios plus authorized image uploads at `/media-forensics`; bounded request/decode, rate and concurrency controls, metadata-stripped previews, measurements export and map download.
- Ordinary JPEG recompression and changed wording both yield measurable differences; no manipulation, AI generation, provenance authenticity or source-origin verdict is inferred.
- [Reproducible fixtures, measured results, API and limitations](MEDIA_FORENSICS.md).

### Milestone 7: guided demo and deployment hardening (Phase 6 implemented)

- One provider-free fictional investigation at `/demo`, real engine outputs, stage navigation and JSON report export.
- General request byte and concurrency bounds, bounded peer-based rate limits, validation redaction and sanitized OCR.
- Configuration-only health capabilities, sequential smoke/latency script in CI, route-level lazy loading and deployment guide.
- [Three-minute demonstration, verification and remaining production blockers](PRODUCTION_READINESS.md).

### Milestone 8: statement-level evidence reasoning (Phase 7 implemented)

- Conservative exact-frame rules for normalized quantities and polarity, guarded attribution and explicit abstention; integrated with the evidence graph without changing credibility verdicts.
- English, Hindi and Marathi fictional demos and submitted text in `/evidence-reasoning`; local-only JSON report and 38 authored fixture cases.
- Optional local NLI adapter with explicit unavailable state; real weights, independent evaluation, paraphrase/cross-language model quality, and model performance are still unverified.
- [Rule contract, fixture results, setup and limitations](EVIDENCE_REASONING.md).

### Milestone 9: source provenance and document evidence (Phase 8 implemented)

- Bounded authorized document analysis or operator-approved exact HTTPS retrieval at `/source-provenance`; no arbitrary URL fetching or automatic traversal.
- Separate byte/text fingerprints, passage offsets, possible shared-source groups, revision ambiguity, explicit references, primary review leads and publication-time intervals. Snippet hashes remain labeled as snippets.
- Five-source public-excerpt challenge with 17 developer-labeled claim variants: 8/17 label matches, only 3 directional predictions, 9 relevant cases abstained. No independent accuracy validation or live retrieval test.
- Integrated fifth stage in the fictional guided demo; [scope, method and measured limitations](SOURCE_PROVENANCE.md).

### Milestone 10: authenticated private case workspace (Phase 9 implemented)

- Opt-in SQLite pilot with operator-provisioned analysts, salted scrypt credentials, expiring hashed bearer sessions and owner isolation. Public analysis remains stateless by default.
- Persistent case lifecycle, exact authorized text snapshots, server-generated source-trail reports and stale-write protection. Private export, bounded activity history, explicit expiry and cascading deletion.
- No public signup, MFA, multi-instance storage, scheduled purge, provider cost quotas or production security certification. [Setup and verified boundaries](PRIVATE_INVESTIGATIONS.md).

### Milestone 11: contextual evidence reasoning (Phase 10 implemented)

- Typed context, measurement and limited multilingual closure grammars integrated into reasoning, evidence graph and source provenance. Preserve old baseline and exact evidence offsets.
- Known 17-pair public-source challenge improves 8/17 to 15/17; 42 authored contextual contracts pass. These are developer-labeled, not independent accuracy estimates.
- Optional NLI disagreement review, explicit unavailable state, reviewed-revision provisioning with file checksums, and external labeled pair evaluation CLI. No actual neural weights or independent dataset run in this milestone. [Method and evaluation](CONTEXTUAL_EVIDENCE_REASONING.md).

### Milestone 12: actual local NLI validation (Phase 11 implemented)

- Pinned model and public datasets; real CPU inference on 828 pairs including 120 calibration cases, 300 held-out English/Hindi, all 258 NaN-NLI negation cases and 150 translated Marathi cases (not independently annotated Marathi).
- Top-1 accuracy 67.0%, 58.1%, 60.0% respectively; offline engines abstain on all these external pairs. Confidence gate still produces wrong directional predictions, especially negation. Temperature experiment improves calibration but reduces coverage and is not deployed.
- Recorded validation panel with aggregate export, reproducible grouped split, confusion matrices, latency/memory, and explicit dataset/model identities. [Results and limitations](NLI_VALIDATION.md).

### Original dataset pilot (implemented)

- [OriginX Claim–Evidence v1](../datasets/originx_claim_evidence_v1/README.md): 324 author-labeled pairs, 108 distinct claim families, 18 real source/event groups with citations, English/Hindi/Marathi, grouped train/validation/test split, explicit constructed/not-observed provenance and review template.
- Actual frozen model validation: 29/54 correct with 18 abstentions; no fine-tuning or test inference; independent human translation, relation and source-fidelity annotation remains pending.

### Next milestones (not implemented)
1. Evaluate independently annotated real misinformation claim/evidence pairs, including Marathi and cross-language comparisons, and review stronger models before changing runtime thresholds.
2. Production-grade persistence/identity, scheduled cleanup, provider cost controls, distributed quotas and deployment security.
3. Persistent monitored narratives and campaign-risk baselines across authorized sources; no unverified attribution to people.
4. Validate live approved retrieval with deployment egress controls and authorized sources.
5. Signed multimedia provenance, video/audio support, realistic independent image pair evaluation, isolated decoding and active URL analysis, and end-to-end performance/security testing.
6. Validate the guided demo on a deployed browser, collect independent real-world evaluation and measure change against a reproducible March baseline.

Do not describe the project as a verified misinformation oracle, deepfake detector or complete cross-platform intelligence tool until those capabilities have been demonstrated.
