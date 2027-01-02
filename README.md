# OriginX — News Verification & Misinformation Analysis

OriginX is a full-stack workspace for investigating potentially false or misleading news. Start with a headline, claim, link, or image. Compare the available evidence, trace its sources, and document what it supports, contradicts, or leaves unresolved.

[Guided demo](#guided-demo) · [Investigation tools](#investigation-tools) · [Quick start](#quick-start) · [Architecture and API](#architecture-and-api) · [Testing](#testing)

## Guided demo

**Start here:** [Unified investigation brief](http://127.0.0.1:5173/investigation-brief) runs one bounded evidence collection through claim decomposition, local discovery, lexical ranking and scope checks with stable evidence IDs. Try the fixed fictional case or supply up to 12 excerpts. Inspect duplicates, conflicting wording, and unresolved claims, then export a content-fingerprinted JSON report. No external evidence retrieval, model or database is required. See [demo playbook and verification](docs/INVESTIGATION_BRIEF.md).

The [media and narrative demo](http://127.0.0.1:5173/demo) runs a separate fictional investigation without API keys, model downloads, or a database. A transit notice says service will close for **2 hours**. Another version says **24 hours**.

1. **Read the evidence.** Find the exact passages containing each duration and check whether articles repeat the same reporting.
2. **Trace the narrative.** Compare timestamped versions and distinguish recorded reply links from wording similarity.
3. **Review the activity replay.** See how gaps in coverage affect alerts and compare the forecast with a baseline that carries the last value forward.
4. **Compare the images and documents.** Use the split slider and difference map to locate the changed wording. Inspect the source trail for matching text, explicit references, and uncertain dates.
5. **Export the report.** Review the findings and their limitations in one downloadable record.

Try the [investigation agent](http://127.0.0.1:5173/investigation-agent) for a separate three-part fictional case with duplicate evidence, a conflicting notice, and an unresolved statement.

See the [demo and verification guide](docs/PRODUCTION_READINESS.md) for the full walkthrough.

## Investigation tools

| Workspace | What you can investigate |
| --- | --- |
| **Investigation brief** (`/investigation-brief`) | One offline workflow for supplied passages: compare every claim–passage pair, prioritize local evidence, preserve original observations and export an integrity-checkable handoff. [Method and demo](docs/INVESTIGATION_BRIEF.md) |
| **Evidence quality and scope audit** (`/investigation-agent#evidence-quality`) | Inspect literal entity anchors, date and quantity mentions, quotation wording/context, opposing passage-only candidates and an optional guarded local model review. [Method and controlled checks](docs/EVIDENCE_QUALITY_INTELLIGENCE.md) |
| **Adaptive evidence discovery** (`/investigation-agent#adaptive-discovery`) | Generate scoped question plans and discover distinct passages with bounded local or explicitly consented live searches. Review before/after lexical gaps and trace. [Method and equal-budget benchmark](docs/ADAPTIVE_EVIDENCE_DISCOVERY.md) |
| **Question-aware evidence triage** (`/investigation-agent#evidence-context`) | Compare answer-only and question-aware passage relevance; inspect exact matched spans and missing claim terms. Questions are ranking metadata, never evidence for a relation. [Method and public benchmark](docs/EVIDENCE_CONTEXT_TRIAGE.md) |
| **Investigation Agent** (`/investigation-agent`) | Break a multi-part claim into explicit statements, compare evidence, execute or plan two bounded search rounds, preserve conflicts and export the trace. Offline fictional demo, submitted passages, or consented live NewsAPI snippets. [Method](docs/INVESTIGATION_AGENT.md) · [Measured real-data validation](docs/INVESTIGATION_VALIDATION.md) · [Guarded local semantic review](docs/INVESTIGATION_SEMANTIC_REVIEW.md) |
| **Verify Claim** (`/verify`) | Check a headline or claim against available reporting. Review cited evidence, the assessment, and coverage gaps. |
| **Evidence Intelligence** (`/evidence-graph`) | Explore cited snippets, publication dates, and groups of possibly shared reporting. [Method](docs/EVIDENCE_INTELLIGENCE_GRAPH.md) |
| **Evidence Reasoning** (`/evidence-reasoning`) | Compare claims and passages for candidate support or contradiction, using typed scope, normalized measurements and limited multilingual paraphrases. Compare against the original rules or optional local neural NLI without overriding offline results. [Method](docs/CONTEXTUAL_EVIDENCE_REASONING.md) · [Actual model evaluation](docs/NLI_VALIDATION.md) · [Private model release gate](docs/MODEL_RELEASE_GATE.md) |
| **Claim DNA** (`/claim-dna`) | Compare narrative variants in English, Hindi, and Marathi using token overlap or an optional local semantic model. [Benchmark and setup](docs/CLAIM_DNA_SEMANTIC.md) |
| **Source Provenance** (`/source-provenance`) | Compare document snapshots, exact passage offsets, explicit references, and date uncertainty. [Method](docs/SOURCE_PROVENANCE.md) |
| **Narrative Evolution** (`/narrative-evolution`) | Replay observed versions of a claim from fictional data, authorized JSON, or a bounded Reddit sample. [Method](docs/NARRATIVE_EVOLUTION.md) |
| **Risk Alerts & Replay** (`/risk-alerts`) | Review activity changes in comparable windows, inspect coverage gaps, and evaluate forecasts against a baseline. [Method and results](docs/RISK_ALERTS.md) |
| **Media Forensics** (`/media-forensics`) | Compare still images with file fingerprints, perceptual similarity, selected EXIF fields, difference maps, and JPEG diagnostics. [Measured examples](docs/MEDIA_FORENSICS.md) |
| **Private Investigations** (`/investigations`) | Save authorized document snapshots, source trail reports and notes in owner-scoped cases. Assign a frozen excerpt to two authenticated reviewers and a distinct adjudicator; review agreement and export resolved private candidates. Optional SQLite pilot. [Setup](docs/PRIVATE_INVESTIGATIONS.md) · [Human review](docs/HUMAN_EVIDENCE_REVIEW.md) |
| **URL Investigation** (`/url-investigation`) and **Trending News** (`/trending`) | Examine configured domain risk signals and browse source-linked headlines as leads for verification. |

## Quick start

Use **Python 3.12** and **Node.js 22** to match CI. Start the backend and frontend in separate terminals from the repository root.

**Backend — Windows PowerShell**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
$env:ORIGINX_SHARED_DEMO_HISTORY = 'false'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --no-proxy-headers
```

<details>
<summary>Backend on macOS or Linux</summary>

```bash
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt
ORIGINX_SHARED_DEMO_HISTORY=false .venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --no-proxy-headers
```

</details>

**Frontend**

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

Open [OriginX](http://127.0.0.1:5173/) or go directly to the [guided demo](http://127.0.0.1:5173/demo). If your backend uses a different address, set `VITE_API_BASE_URL` in `frontend/.env.local` and restart Vite. Set `BACKEND_CORS_ORIGINS` if you use a different frontend origin.

### Optional integrations

Copy [`backend/.env.example`](backend/.env.example) to `backend/.env` when you need live providers. Keep credentials in the backend. `VITE_` values are public client configuration.

| Configuration | Enables |
| --- | --- |
| `NEWSAPI_KEY` | Additional live news search. |
| `GOOGLE_AI_STUDIO_API_KEY` | Gemini summaries and optional OCR. OCR sends a processed image to the configured provider. |
| `VIRUSTOTAL_API_KEY`, `OPENPHISH_FEED_URL`, `REDDIT_USER_AGENT` | Optional domain intelligence, phishing feed, or Reddit sampling. |
| `CLAIM_DNA_MODEL_DIR`, `EVIDENCE_NLI_MODEL_DIR` | Optional local semantic and language inference models. |
| `EVIDENCE_APPROVED_URLS` | Optional document retrieval from operator-approved public HTTPS URLs. |
| `ORIGINX_SHARED_DEMO_HISTORY`, `SUPABASE_URL`, `SUPABASE_KEY` | Shared history for a dedicated fictional demo. Apply the [Supabase schema](backend/sql/init_supabase.sql) and keep the service-role key server-side. |

Verification is stateless by default. Authorized retained cases use the separately configured [private investigations pilot](docs/PRIVATE_INVESTIGATIONS.md).

## Architecture and API

- [`frontend/`](frontend/) contains the React and Vite workspaces, evidence visualizations, and report exports.
- [`backend/`](backend/) contains the FastAPI routes, analysis services, and regression tests.
- [`backend/sql/`](backend/sql/) contains the optional Supabase demo schema.

The running API exposes [Swagger UI](http://127.0.0.1:8000/docs) and [ReDoc](http://127.0.0.1:8000/redoc). `GET /health` checks that the service is responding. `GET /health/capabilities` reports configuration presence. Test provider connectivity separately.

## Testing

From `backend/` with the virtual environment active:

```bash
python -m pytest -q
python scripts/verify_demo.py --iterations 3
python scripts/benchmark_evidence_reasoning.py --check
python scripts/benchmark_contextual_reasoning.py --check
python scripts/benchmark_public_sources.py
python scripts/build_originx_dataset.py --check
```

From `frontend/`, run `npm ci` and `npm run build`. [GitHub Actions](.github/workflows/ci.yml) runs the backend tests, demo smoke check, benchmarks, and frontend build.

## Actual model evaluation

The Evidence Reasoning Lab contains a recorded real CPU NLI evaluation over externally labeled English/Hindi XNLI, English NaN-NLI negation and translated Marathi IndicXNLI pairs. It shows coverage, error counts, confidence calibration and failure cases; not misinformation accuracy or the current server's model availability. [Protocol, results and reproduction](docs/NLI_VALIDATION.md).

## OriginX’s original dataset

[OriginX Claim–Evidence v1](datasets/originx_claim_evidence_v1/README.md) is a source-grounded pilot of 324 labeled English, Hindi and Marathi pairs (108 claim families across 18 source/events), with grouped 216/54/54 train, validation and test splits. The authored translations, deliberately constructed claim variants and evidence summaries remain pending independent review; they are not observed viral claims. Model-ready JSONL, source citations, audit rationales, reproducibility and actual validation baseline are included.

[OriginX NLI v1 experimental adapter](backend/model_adapters/originx-nli-v1/README.md) records actual low-rank CPU training, validation-only checkpoint selection, event-held-out comparison, downloadable safetensors weights, and replay instructions. Results are also visible in the Evidence Reasoning Lab. The frozen runtime remains unchanged; independent annotation is pending and the subsequent external regression failed the promotion screen.

[Dataset review workflow](docs/DATASET_REVIEW.md): generate shuffled private reviewer packets for two independent first-pass judgments per row, review them locally in the Evidence Reasoning Lab browser workbench, compute agreement, adjudicate conflicts, and export reviewed candidates only after resolution. No human annotation is claimed yet; candidate files and reviewer notes stay outside Git.

[AVeriTeC external research intake](docs/AVERITEC_RESEARCH.md) records the actual import of 3,568 real-world cases and 9,878 annotated QA answers, conservative overlap quarantine, and a fixed public-development lexical retrieval diagnostic. The CC BY-NC 4.0 source and per-case outputs remain in ignored noncommercial research storage; only aggregate reports are published. No external case verdicts are treated as NLI labels and no runtime model is changed.

[External NLI regression and calibration](docs/NLI_REGRESSION.md) compares the frozen MiniLM and fixed experimental adapter on 708 prior public diagnostic pairs, 120 separate calibration pairs and 72 fictional multilingual contrasts. The adapter failed the predeclared research screen and remains undeployed. Actual aggregate reports and paired/error/coverage comparisons are shown in the Evidence Reasoning Lab.

[Private model release gate](docs/MODEL_RELEASE_GATE.md) adds a separate double-review, event-held-out corpus intake and frozen candidate seal. Actual newly selected public NLI diagnostics cover 810 inputs across English, Hindi and translated Marathi; neither model passed the per-language screen. Fresh independently reviewed domain data is still missing; no model has been promoted.

[Domain evidence collection](docs/DOMAIN_CORPUS_COLLECTION.md) prepares 591 unreviewed real public-source English candidate pairs and 12,388 pinned AVeriTeC exposure records for leakage screening. The independent private intake uses a local reviewer workbench and separate adjudication; no public case verdicts become NLI labels and no raw dataset or private reviewer files enter Git.

[Investigation HTTP QA](docs/INVESTIGATION_HTTP_QA.md) records 138 actual local HTTP responses plus CORS preflight, with isolated private-case lifecycle checks and 24 publicly sourced research case replays. All expected contracts passed; all 24 whole-pair rule results were insufficient and the frozen semantic review produced no reciprocal leads. The CI workflow runs the key-free HTTP subset.

[Question-aware evidence triage](docs/EVIDENCE_CONTEXT_TRIAGE.md) compares lexical retrieval on 591 pinned public English cases. Top-1 known-attachment retrieval rises from 303 to 412 on the full pool; 48 cases regress. Upstream questions are privileged metadata; this is not a fact-check accuracy or blind live retrieval result.

[Adaptive evidence discovery](docs/ADAPTIVE_EVIDENCE_DISCOVERY.md) adds gap-driven follow-up questions and bounded offline/local or consented NewsAPI retrieval. Equal-budget answer-only replay on 591 public claims increased mean lexical coverage from 59.87% to 65.11%, while known attachment retrieval declined from 400 to 399; it remains optional, not a replacement for neutral retrieval.

[Evidence quality and scope audit](docs/EVIDENCE_QUALITY_INTELLIGENCE.md) profiles literal cues across 591 public research records and records 960 controlled cue checks on 240 fictional marker variants plus 240 passage-only relation invariance checks. It does not authenticate source claims or establish model accuracy.

[Human evidence review](docs/HUMAN_EVIDENCE_REVIEW.md) adds authenticated two-reviewer assignments, blind locked first passes, third-person adjudication, scope annotations, owner-only agreement/rule comparison and private resolved-candidate export. No real reviewer judgments or model promotion are claimed.

## Interpreting findings

- **Check the cited passages.** Scores and rule outputs help prioritize review. Coverage gaps, contradictory reports, and shared reporting affect what the evidence supports.
- **Keep identity and provenance separate.** Identical image bytes establish a file match. Authorship, dates, and whether a caption is true require separate evidence. The earliest captured item is limited to the observed sample.
- **Read evaluations in context.** Benchmarks describe their documented fixtures and source excerpts. Risk alerts flag activity for review, and the fictional demo shows how to investigate it.

See the [production readiness guide](docs/PRODUCTION_READINESS.md) for deployment checks and outstanding work and the [hackathon readiness notes](docs/NATIONAL_HACKATHON_READINESS.md) for project scope.
