# Phase 9 — Authenticated private investigation workspace

## What is implemented

OriginX's public analyses remain stateless by default. The new `/investigations` workspace is an **opt-in, single-instance private pilot**, separate from the existing fictional shared-history Supabase schema. Analyst accounts are provisioned by the operator, not publicly registered. No provider key, external auth service or cloud database is needed for a local hackathon walkthrough.

- Passwords are salted and hashed with scrypt (N=32768, r=8, p=1, 32-byte derived key). Bearer sessions are randomly generated 256-bit tokens; only SHA-256 token hashes are stored. Sessions expire after eight hours, at most five per analyst; sign-out revokes the token, and password reset revokes all sessions for the account. The frontend uses memory only (not local storage, session storage or cookies); refresh requires signing in again. No default accounts/passwords are shipped.
- Owner ID is derived from the verified session. Every case read, write, evidence change, analysis and deletion checks its owner. Case IDs are random. Another user's ID returns the same 404 as an absent case. The client cannot provide owner identity.
- Create a claim investigation with a fixed 7, 30 or 90-day retention period; title, notes and status are editable. Closed cases are read-only for evidence; reopening allows further investigation. Claim is fixed for that case; create a new case for another claim. Search your own list and reopen it after a backend restart.
- Store **explicitly authorized submitted text** and page metadata, exact UTF-8 text fingerprints, declared references and up to 12 documents per case. No URL is fetched and no provider is called. Run the real Phase 8 provenance engine against stored snapshots; reports are generated server-side, not supplied by clients. Changing evidence invalidates the old report.
- A saved report has its own SHA-256 over canonical compact JSON (sorted keys, UTF-8). Evidence offsets remain verifiable against exact stored text; neither hash authenticates a publisher or constitutes a signed chain of custody.
- Version checks prevent stale tabs from silently overwriting newer changes; provenance computation occurs outside the write transaction and its version is rechecked before saving. Activity records the latest 200 events per case (not a signed, immutable or independently audited log).
- Explicit full-case JSON export includes the stored text, metadata, notes, activity and latest report. No session token or owner credential is included. Export files remain the user's responsibility.
- Owner deletion removes case, documents, report and activity by foreign-key cascade. Expired cases are inaccessible and purged when their owner next uses an authenticated endpoint, or when the operator runs `purge-expired`. There is no built-in background scheduler; an operator must schedule the maintenance command for timely physical removal. Database deletion does not erase external backups, previously exported files or guarantee forensic erasure.

## Phase 26 — assigned human review

The optional [human evidence review workflow](HUMAN_EVIDENCE_REVIEW.md) extends the same private workspace. New databases include schema v2. Existing v1 case workflows continue to operate; an operator must stop the backend, back up the private database, then explicitly run `python scripts/manage_cases.py migrate-reviews` using the configured path to enable review assignments. Cases remain owner-only; assigned analysts can access only frozen review excerpts. Revoking an assignment or deleting its case/document/account cascades its judgments.

## Local setup (Windows Git Bash)

Use a **new dedicated database outside the repository**, in a private directory. Do not point at an existing application database. Initialization refuses to overwrite an existing file; the application never creates a database implicitly. Keep `ORIGINX_SHARED_DEMO_HISTORY=false`.

From the repository root:

```bash
cd backend
# If not already created:
# python -m venv .venv
source .venv/Scripts/activate
pip install -r requirements.txt -r requirements-dev.txt

mkdir -p "$HOME/originx-private"
export ORIGINX_CASE_DB_PATH="$(cygpath -w "$HOME/originx-private/cases.sqlite3")"
export ORIGINX_SHARED_DEMO_HISTORY=false
python scripts/manage_cases.py init
python scripts/manage_cases.py create-user analyst
python scripts/manage_cases.py create-user reviewer
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

The CLI prompts for passwords twice; use distinct strong passwords, 12–256 UTF-8 bytes. Do not include passwords in shell commands or source control. On Linux/macOS use `source .venv/bin/activate` and `export ORIGINX_CASE_DB_PATH="$HOME/originx-private/cases.sqlite3"` instead. For subsequent starts use the same environment path (or set it in backend/.env as an absolute path) and skip init/account creation. On Windows protect the directory with the operating system's file ACLs; on Unix restrict directory permissions (e.g. `chmod 700 "$HOME/originx-private"`).

In another terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173/investigations and sign in.

## Judge walkthrough

1. Sign in as analyst. Create a case using **Fill fictional example**; select retention and acknowledge storage. Case title/claim are clearly fictional.
2. Select **Add document → Fill fictional document**. Review the fictional notice, acknowledge authorization and save. Repeat with the fictional changed-duration bulletin.
3. **Analyze and save source report**. Show the exact text hashes, reference arrow, competing duration and uncertainty, and inspect the source-trail report. This is a fictional, submitted-text demonstration, not live retrieval.
4. Write notes, set In review, save details. Close the case, demonstrate evidence edits are blocked, reopen and export full case JSON.
5. Sign out and sign in as reviewer. The list contains only reviewer-owned cases; the first analyst's case ID cannot be opened or modified by reviewer. Return to analyst, reopen the saved case and (optionally) delete it.
6. With the same private file path and operator-created accounts, restart the backend and sign in again to show durable storage.

## Operator maintenance

```bash
python scripts/manage_cases.py reset-password analyst
python scripts/manage_cases.py purge-expired
python scripts/manage_cases.py delete-user reviewer
```

Reset requires a new password; removing an analyst requires typed confirmation and cascades their stored cases and sessions. Configure regular purge with a task scheduler or cron under the same private environment; no automatic scheduler is provided.

## API

Case capabilities are public configuration-only; all data routes require a valid bearer token (except login). Response policy is no-store. The CORS allowlist must match the frontend origin.

| Endpoint | Behavior |
| --- | --- |
| GET /cases/capabilities | disabled or configured_not_verified |
| POST /cases/session/login | operator-provisioned username + password; bearer token |
| GET /cases/session | session username and expiration |
| POST /cases/session/logout | revoke current session |
| GET /cases | scoped case summaries |
| POST /cases | authorized title, fixed claim and retention days |
| GET /cases/{id} | full owned case, evidence, audit and current report |
| PATCH /cases/{id} | title, notes, status, expected version |
| POST /cases/{id}/documents | authorized submitted document, expected version |
| DELETE /cases/{id}/documents/{doc} | expected version; invalidate report |
| POST /cases/{id}/analyze | expected version; save real provenance report |
| DELETE /cases/{id} | expected version; cascading active DB deletion |

## Bounds and deployment constraints

- 20 operator-provisioned users, 10 retained cases per user, 12 documents per case, 25,000 Unicode characters per document, 200 recent activity events per case, and existing general request cap/concurrency bounds. Cases and sessions expire; the operator can explicitly purge.
- SQLite uses foreign keys, parameterized queries, transactional writes, an application/schema marker, secure_delete and a new file (mode 0600 on Unix). The path is operator-controlled. This is not encrypted storage. Restricted filesystem access, backups, disk budget and a durable volume are mandatory. Do not put sensitive data on an ephemeral or shared demo server. A file on a Render ephemeral filesystem will not survive redeployment.
- Login is peer-rate-limited (8 attempts/window), authenticated/private case endpoints are grouped by peer, and existing concurrency guard applies. These are per-process controls, not distributed abuse prevention; keep rate limiting enabled. Require HTTPS and trusted ingress, use one backend instance and independently audit before opening to the public. There is no MFA, public registration, account recovery via email, federated identity, organization/team sharing, immutable audit ledger, or independent penetration test. Do not send passwords or tokens over unsecured remote HTTP.
- Public-source/NLI capability and real-world detection accuracy remain at Phase 8's measured limitations. No provider quota/cost enforcement or live crawling is introduced here.

Run `python -m pytest -q` from backend and `npm run build` from frontend. The test suite covers owner isolation across every case operation, hashed credentials and tokens, session expiry/revocation/reset, exact hashes, report invalidation, concurrency conflicts, closed/reopen, expiry/cascade, rate limits, body limits, CORS, and disabled/uninitialized storage. Production deployment, backups and browser rendering require separate verification.
