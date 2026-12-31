# OriginX

OriginX is a full-stack misinformation analysis platform with a FastAPI backend and a React + Vite frontend.

It includes:

- Claim verification with evidence-backed scoring.
- URL/domain risk and propagation analysis.
- Trusted-source trending news aggregation.
- Real-time dashboard and history views backed by Supabase records.

## Readiness milestone

See [National hackathon readiness](docs/NATIONAL_HACKATHON_READINESS.md) for the actual feature scope, test plan, privacy defaults and reproducible judge demo. Claim DNA Lab at `/claim-dna` runs independently of third-party providers. Verification is stateless by default; persistent shared history is opt-in for fictional demo data only. Do not use the old anonymous database policy or expose service-role credentials.

## Multilingual Claim DNA (Phase 1)

The lab can compare related narrative candidates in English, Hindi and Marathi using a locally provisioned multilingual E5 model. Token-overlap mode remains available without model weights, credentials or external inference. See the [benchmark and setup guide](docs/CLAIM_DNA_SEMANTIC.md) for measured results, limitations and CPU model installation. Similarity does not establish truth or origin.

## Evidence Intelligence Graph (Phase 2)

The `/evidence-graph` workspace maps provider-returned article snippets, exact passage cues, source attribution, possible shared reporting, publication dates, and local Claim DNA variant links. A fictional demo is explicitly labeled and works without an API key. The graph is also available in Verify Claim. See [workflow, API and limitations](docs/EVIDENCE_INTELLIGENCE_GRAPH.md).

## Narrative Evolution (Phase 3)

The `/narrative-evolution` workspace replays timestamped observations, deduplicates platform-scoped records, compares narrative variants, inspects explicit parent references and measures sample-only reply activity. Use its fictional demo, authorized JSON import or bounded Reddit collection. See [method and demo](docs/NARRATIVE_EVOLUTION.md).

## Risk Alerts (Phase 4)

The `/risk-alerts` workspace detects review-worthy activity changes in declared, comparable historical windows, explains baseline and wording-cue rules, conditionally projects the next window and compares its replay error with a persistence baseline. Fictional scenarios include a surge, steady activity and an explicit coverage gap; no background monitoring or calibrated prediction is claimed. See [method, results and API](docs/RISK_ALERTS.md).

## Media Forensics and Visual Claim DNA (Phase 5)

The `/media-forensics` workspace fingerprints original image bytes and normalized rasters, inspects allowlisted EXIF metadata, compares supplied visual references, displays aligned preview differences and JPEG recompression residuals, and exports measurements. Fictional changed-wording, recompressed and exact-duplicate scenarios run without keys. No deepfake, manipulation or source-authenticity verdict is claimed. See [method, measurements and demo](docs/MEDIA_FORENSICS.md).

## Guided investigation and deployment hardening (Phase 6)

Open `/demo` to run a complete fictional case across evidence, narrative, risk replay, media analysis and source provenance without third-party APIs, model downloads or database access. Download the report and inspect limitations. See [demo and production readiness](docs/PRODUCTION_READINESS.md) for security controls, repeatable smoke checks, proxy configuration and outstanding production work.

## Evidence reasoning (Phase 7)

Open `/evidence-reasoning` to compare English, Hindi and Marathi notices or your own passages using exact-frame measurement and negation rules. Review support/contradiction candidates and explicit abstentions, independently of keyword cues and credibility scores. The same results are attached to graph passages. An optional local NLI adapter requires separately provisioned weights. See [method, evaluation, and setup](docs/EVIDENCE_REASONING.md).

## Source provenance and document evidence (Phase 8)

Open `/source-provenance` to compare bounded document snapshots, SHA-256 fingerprints, exact passage offsets, explicit reference trails, possible shared-source groups, and date uncertainty. Use the fictional demo or authorized pasted text; optional retrieval is disabled unless an operator configures exact approved public HTTPS URLs. Provider snippets retain separate displayed-text fingerprints. The public-source excerpt challenge exposes rule limitations (8/17 intended labels matched, 3/17 directional outputs). See [methods, evaluation, retrieval constraints and demo](docs/SOURCE_PROVENANCE.md).

## Authenticated private investigations (Phase 9)

Open `/investigations` to create retained, owner-scoped cases, save authorized document snapshots, generate and persist source-trail reports, review notes, close/reopen cases and export the investigation. Private storage is disabled by default; the optional local SQLite pilot uses operator-provisioned accounts and expiring bearer sessions, separate from shared demo history. See [setup, security boundaries and judge walkthrough](docs/PRIVATE_INVESTIGATIONS.md).

## Architecture

- `backend/`: FastAPI API server, services, Supabase integration, tests.
- `frontend/`: React UI with route-based pages and API service layer.
- `backend/sql/init_supabase.sql`: schema + policies for `claims` and `verification_history`.

## Prerequisites

- Python 3.11+
- Node.js 18+ (20 LTS recommended)
- npm 9+
- Optional: a dedicated Supabase synthetic-demo project (URL + backend-only service-role key)

## Quick Start

### 1) Backend

```bash
cd backend
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
```

Create `backend/.env` from `backend/.env.example` and set optional demo persistence values only if needed:

- `SUPABASE_URL`
- `SUPABASE_KEY` (service-role key, server only)
- `ORIGINX_SHARED_DEMO_HISTORY=true` (only for synthetic data)

Recommended for local frontend integration:

- `BACKEND_CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173`

Run backend:

```bash
uvicorn app.main:app --reload --no-proxy-headers
```

Backend base URL: `http://127.0.0.1:8000`

### 2) Frontend

```bash
cd frontend
npm install
```

Create `frontend/.env` (or `.env.local`) and set:

```text
VITE_API_BASE_URL=http://127.0.0.1:8000
```

Run frontend:

```bash
npm run dev
```

Frontend URL (default): `http://localhost:5173`

## Real-Time Product Behavior

- Dashboard (`/dashboard`)
  - Uses database-backed summary endpoint.
  - Auto-refreshes every 30 seconds.
  - Trending Topics are derived from live trending news topics.

- History (`/history`)
  - Reads latest verification records from database.
  - Auto-refreshes every 30 seconds.
  - Supports search, status filter, and sorting on live records.

- Verify Claim (`/verify`)
  - Calls backend verification API.
  - Persists generated verification into `verification_history`.

- URL Investigation (`/url-investigation`)
  - Uses domain-security and Reddit propagation APIs.
  - Refreshes analysis view periodically on the page.

- Trending News (`/trending`)
  - Uses trusted-source RSS aggregation.
  - Country/category aware.
  - Auto-refreshes every 30 minutes.

## Core API Endpoints

- `GET /health`
- `POST /verify-claim`
- `POST /verify-claim/final`
- `GET /dashboard/summary`
- `GET /history/verifications`
- `POST /analysis/claim-dna` (auto, semantic or lexical mode)
- `POST /analysis/evidence-graph` (live or explicitly synthetic)
- `POST /analysis/narrative-evolution` (fictional, submitted or Reddit sample)
- `POST /analysis/risk-alerts` (fictional or authorized submitted monitoring windows)
- `POST /analysis/media-forensics` (fictional or authorized submitted image comparison)
- `POST /analysis/domain-security`
- `POST /analysis/reddit-propagation`
- `GET /analysis/trending-news`

## Database Setup

Run the SQL script below in Supabase SQL Editor:

- `backend/sql/init_supabase.sql`

## Testing

Backend tests:

```bash
cd backend
pytest -q
```

Frontend production build:

```bash
cd frontend
npm run build
```

## API Documentation

When backend is running:

- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
