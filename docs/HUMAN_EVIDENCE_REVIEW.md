# Phase 26 — Human-in-the-loop evidence intelligence

**Status:** application workflow implemented and verified using fictional fixtures. Actual independent reviewer judgments: **0**. Fresh private model-release corpus: unchanged. The optional authenticated private workspace is not a production review service.

This complements the Phase 14 offline dataset packet workflow and the Phase 20/21 private release gate. It lets assigned authenticated analysts collaborate on **one exact frozen claim–excerpt pair at a time** without sharing private case notes, other documents, automated outputs, or each other's first-pass answers.

## Setup

Follow [private investigations](PRIVATE_INVESTIGATIONS.md) to set an absolute `ORIGINX_CASE_DB_PATH` outside the repository with restricted filesystem permissions. New databases initialized by `manage_cases.py init` include schema v2. Existing v1 databases continue to support the base case workflow; human review returns a migration-required state until explicitly upgraded.

For a pre-existing private database, stop the backend, make a protected backup, and run from the backend directory using the same configured environment:

```bash
python scripts/manage_cases.py migrate-reviews
```

The migration is transactional, operator-only, idempotent, and preserves existing cases, documents, analyst accounts and sessions. It never creates a new DB over an existing file. Do not point it at an unrelated application DB. Restart the backend. Create four **distinct** operator-provisioned analyst accounts (owner, first-pass A, first-pass B and adjudicator); accounts and passwords are not shipped.

```bash
python scripts/manage_cases.py create-user coordinator
python scripts/manage_cases.py create-user reviewer-a
python scripts/manage_cases.py create-user reviewer-b
python scripts/manage_cases.py create-user adjudicator
```

Passwords are prompted; use distinct strong credentials. If a reviewer account is deleted, all tasks assigned to that account and their judgments are removed by foreign-key cascade, in addition to their owned cases. Use accounts/pseudonyms that map to distinct qualified people; the application cannot verify real identities or prevent collusion.

## Workflow

Open `/investigations` and sign in as coordinator. Create or open an owner-only case with a fixed claim and saved authorized source text.

1. In **Human evidence review**, select a saved document and highlight an exact excerpt (or enter zero-based Unicode code-point start/end offsets). A full short document can be selected. Confirm the preview and language, enter three existing analyst usernames other than yourself, and explicitly authorize sharing. Limit: 12 assignments per case, 2,000 code points per excerpt. Normalized copies of the same passage cannot be assigned twice within one case.
2. A frozen record binds the case ID, document ID, claim, exact excerpt, offsets, language, source metadata and original body SHA-256. A server-computed snapshot hash is checked before reads/submissions, and the stored document/claim are checked against it. Hashes detect mismatches; they do not authenticate publishers or provide tamper-proof custody.
3. Each first-pass reviewer signs in to their own queue. They see the assigned claim and excerpt (not the whole case), unverified source URL/metadata, and an empty human annotation form. They cannot see peer responses, owner identity/assignment names, or rule/model suggestions. They should verify the full original source separately, compare language/meaning, and never judge case truth from a bare snippet.
4. Each reviewer selects relation (entailment, contradiction, neutral, cannot determine), source and language fidelity (verified, issue, uncertain), clarity, entity/date/number/quotation scope assessments (aligned, mismatch, uncertain, not applicable), reason, and explicit independent-review attestation. All fields are required. A mismatch can be an authentic contradiction; a missing dimension can be not applicable. The reviewer cannot edit a submission; a corrected review requires revoking/reassigning.
5. Two clear matching relations **and identical scope assessments** with verified source/language fidelity and no uncertain scope value yield a retained consensus. Otherwise a distinct third account receives the two locked first-pass judgments without identities or automated suggestions, chooses retain or exclude, and records an independent rationale. Retain requires clear, verified fidelity and resolved scope. Before disagreement is established, the adjudicator sees only task status—not claim/excerpt. Consensus cannot be overwritten. Closing the case pauses new submissions; reopening resumes.
6. Coordinator sees progress counts, then locked judgments/outcome after resolution. The selected case reports paired raw relation agreement, Cohen's kappa (undefined when no paired outcomes or expectation=1), agreement per scope dimension, retained/withheld counts, and comparison of final retained human relations to the existing offline rule candidate. `insufficient` is abstention, never a correct neutral label. Counts distinguish missed directional labels (abstention on human entailment/contradiction), directional predictions on human neutral, and opposite directional labels. Matching directional counts are not factual accuracy and no model is changed.
7. Only the owner can export private reviewed candidates, and only after every **active** assignment is resolved with at least one retained candidate. Export includes exact snapshots, hashes, selected reviewer judgments, opaque reviewer IDs, final human candidates and rule comparison. Excluded rows never become candidates. Revocation is recorded in existing bounded activity; active-task export is not an immutable research cohort and can be selection-biased. Keep exports private; do not put evidence, rationales, identities or private review data in Git.

Reviewers remain technically blind inside this workflow only; owners/users can consult other OriginX screens or external material, and the operator can inspect the database. Recruit and manage real independence and expertise separately. No raw reviewer answers are shown to another first-pass reviewer, even after completion. Pseudonymous accounts do not prove different real people.

## API

All endpoints use existing private Bearer sessions with case rate limits and no-store response headers. No external requests, model inference, or implicit persistence by public analysis endpoints.

| Method | Endpoint | Scope |
|---|---|---|
| GET | `/cases/reviews/capabilities` | Signed-in account; schema readiness |
| GET | `/cases/reviews/tasks?offset=0` | Assigned or owned active tasks, paginated 40/page |
| GET | `/cases/reviews/tasks?case_id=...` | Owner's selected case |
| POST | `/cases/reviews/tasks` | Owner; case version, document ID, offsets, language, three usernames, strict authorization boolean |
| GET | `/cases/reviews/tasks/{id}` | Assignment-scoped role-specific view |
| POST | `/cases/reviews/tasks/{id}/first-pass` | Assigned first-pass account only; hash + immutable judgment |
| POST | `/cases/reviews/tasks/{id}/adjudicate` | Assigned adjudicator, only after locked non-consensus judgments |
| DELETE | `/cases/reviews/tasks/{id}` | Owner; revoke assignment and judgments |
| GET | `/cases/reviews/metrics/{case_id}` | Owner, aggregate results |
| GET | `/cases/reviews/export/{case_id}` | Owner, resolved self-attested candidate export |

All mutations use transactions. First-pass duplicate/concurrent submissions cannot overwrite a judgment. Source scope and owner checks fail closed; unknown or unrelated assignment IDs yield 404. Case/document deletion, case expiry/purge and assigned-account deletion cascade to tasks and judgments. Existing expired-case checks happen on every read, even before physical cleanup. Operators still need scheduled purges and protected backups. Previously viewed or exported content cannot be recalled; no claim of forensic erasure.

## Evaluation

The new regression suite (14 tests; 619 total backend tests passed, frontend Vite build passed) tests role access, private source excerpt boundaries (including Unicode offsets), no peer/owner answer leakage before lock, no early adjudication, strict self-attestation, dimension disagreement, consensus, exclusion and retention, no duplicate submission under concurrency, stale version/hash, closed case, deletion/expiry/account cascade, fingerprint corruption, legacy migration, abstention semantics and export restrictions.

Actual loopback HTTP QA uses temporary, isolated SQLite storage and five fictional accounts: 34 expected HTTP responses (21 HTTP 200, five 201, five 404, three 409), two fictional assignments, four fixture first passes and one fixture adjudication. The source data and judgments are not actual real-world annotation or reviewer evidence. These checks are run in CI without credentials or models. The existing key-free investigation HTTP regression also passed all 42 expected responses.

```bash
cd backend
python -m pytest tests/test_human_review.py -q
python scripts/verify_human_review_http.py
```

Browser visual verification is pending; no live production migration or deployment was performed. The existing private gate is still blocked until a custodian collects rights-cleared fresh event-grouped sources, authentic distinct reviewer judgments (including qualified Hindi/Marathi review), leakage checks and independent heldout evaluation. Do not directly feed this export into training or assume it matches the Phase 20 corpus schema. No automatic model retraining or promotion is implemented.

Next: recruit real reviewers, run qualified blind annotation on a fresh permissioned corpus, pre-register the evaluation protocol and combine the workflow with a concise judge-facing demo and deployment acceptance test.
