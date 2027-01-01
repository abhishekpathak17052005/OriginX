# Phase 14 — Independent annotation workflow

OriginX v1 has **324 constructed claim–evidence pairs** (108 multilingual claim families, 18 source/event groups). This phase adds a functioning review pipeline, not completed human annotation, a new corpus, or a new accuracy result.

## Review responsibilities

Assign two people fluent in each assigned language as first-pass reviewers and a third distinct person per language as adjudicator. The same real people may cover multiple languages only if qualified and their roles do not conflict for that language. Use pseudonyms, not names or contact information. The coordinator should confirm qualifications, actual distinct people and independence outside the tool. Reviewers must not consult the v1 author labels, rationale, model output or each other's answers. Since v1 is public, the packet's hidden labels do **not** guarantee independent blinding.

For each row:

1. Read the localized claim and evidence, then open the cited source(s).
2. Judge the **evidence relation**, not whether the claim is true in the world: entailment (supports), contradiction (explicit conflict), neutral (not established nor explicitly contradicted), or cannot determine.
3. Assess source fidelity. If the source is unavailable, cannot be read or does not clearly support the summary, mark uncertain or issue.
4. For Hindi/Marathi, compare both the claim and evidence with the English reference. Check dates, quantities, units, negation and scope. Mark translation quality verified, issue or uncertain; English is not applicable.
5. Mark clarity and give a short reason without personal information. Attest that the judgment was made independently; do not attest on behalf of another person.

Adjudicators see both first-pass judgments but not reviewer identities or the author label. They must independently resolve the issue on the unchanged text and sources, document reasoning, and retain only clear and verified rows. Exclude rows whose text needs correction or whose source or translation cannot be verified. An edited claim or evidence requires a new version and review.

## 1. Generate private packets

From the repository root (Python 3.12; standard library only):

```bash
python backend/scripts/review_originx_dataset.py prepare --out review_work/round1 --en en-a en-b en-c --hi hi-a hi-b hi-c --mr mr-a mr-b mr-c
```

Every language has 108 pairs, so this generates six reviewer packets and 648 first-pass assignments. The third ID per language is reserved for adjudication. If the same qualified pair of people reviews more than one language, repeat their IDs to obtain fewer combined packets. This command creates a new directory and refuses to overwrite an existing one.

- Keep `review_work/round1/private_session.json` with the coordinator. It contains the secret used for opaque per-session and per-reviewer task IDs. Do not send it to reviewers.
- Give each first-pass reviewer only the matching file in `review_packets/`.
- Packets contain shuffled opaque task IDs, claim/evidence, sources and where applicable English reference. No author labels, rationale, model predictions, split, family ID or original row ID.
- Keep the session, returned packets, notes, adjudication artifacts and candidate labels private. `review_work/` is Git-ignored. Do not publish them or add personal data. The local directory is not an encrypted vault.

## 2. Review in OriginX

Start the frontend:

```bash
cd frontend
npm ci
npm run dev
```

Open `/evidence-reasoning` (the Evidence Reasoning Lab) and expand **Dataset review workbench**. Import your assigned JSON, review the sources and complete the form. Save each judgment, navigate with Previous/Next, and export saved responses. You can reopen your exported packet to resume. Return the exported JSON to the coordinator privately.

The workbench reads files in your browser, holds judgments in memory, and uses a local download; it makes no intentional API submission. Source links open external pages when the reviewer chooses. **Unsaved edits and unexported session state can be lost when leaving the page.** The browser performs convenience checks; the CLI performs authoritative packet validation. The UI is not an identity/authentication service.

## 3. Collect partial or complete responses

Example using a folder of returned first-pass JSONs (Bash; in PowerShell, explicitly list paths or use `Get-ChildItem`):

```bash
python backend/scripts/review_originx_dataset.py collect --session review_work/round1/private_session.json --responses review_work/round1/returned/review-*.json --out review_work/round1-results
```

You can omit `--responses` to obtain an empty status report or import partial saved packets. Supply only the latest version of each reviewer/stage packet per run. The tool validates the pinned v1 manifest and split hashes, assignment, task text, reviewer/stage/session, response fields, attestation, dates and task IDs. It rejects foreign, duplicate, edited or stale packets. It cannot establish that pseudonyms represent real distinct people or that the attestation is true.

Review `review_report.json` for total/paired judgments, raw relation agreement, Cohen's kappa (four reviewer outcomes including cannot determine; null when undefined), per-language agreement, escalations and pending counts. Raw agreement is not accuracy against a gold label.

Only two clear, source/translation-verified matching labels count as first-pass consensus. All other fully paired judgments enter `adjudication_packets/`. Wait until the first pass is complete before distributing adjudication packets; rerun if any first-pass response changes, because task IDs bind those judgments. A third reviewer must complete each flagged row.

## 4. Resolve adjudications and export reviewed candidates

Import the adjudication packet in the same browser workbench. The assigned reviewer chooses **retain** or **exclude**, gives the final relation, fidelity and clarity, and exports. Collect the original first-pass responses **and** returned adjudications in one new output directory:

```bash
python backend/scripts/review_originx_dataset.py collect --session review_work/round1/private_session.json --responses review_work/round1/returned/review-*.json review_work/round1/returned/adjudication-*.json --out review_work/round1-final
```

An unresolved batch never exports a candidate dataset. Once every pair has two valid responses and every escalation has been resolved, `reviewed_candidates.jsonl` and `candidate_manifest.json` are generated. All three languages within a claim family must have accepted, aligned relation labels; otherwise the full family is withheld. Candidate labels may differ from the author labels. Counts and fingerprints are recorded. The original v1 files and prior model metrics stay immutable.

Export status is **self-attested reviewed candidates, not promoted**. A previously public v1 test set, even after review, does not become an independent blind test. No model is retrained, no live model is switched, and no review data changes the application runtime.

## 5. Next research gate

- Recruit qualified reviewers and finish the actual first pass/adjudications. At implementation, completed human judgments = **0**, reviewed rows = **0**.
- Separately collect observed fact-check cases with permission, claim/evidence provenance, dates/language, and event/family IDs. The 3,000-pair expansion remains a collection goal, not completed data. Don't inflate translated variants into independent claims or invent observed misinformation.
- Reserve a new event-held-out evaluation collection unseen during training and threshold selection. Record its split policy before inference; test source/claim overlap, near-duplicate clusters, language coverage, and blind reviewer agreement.
- Rerun external XNLI/NaN-NLI/IndicXNLI regression evaluation plus confidence calibration and error analysis on independently reviewed development/evaluation data. No production promotion until reviewed evidence supports it.

## Tests

`backend/tests/test_originx_dataset_review.py` covers the workflow with synthetic test-only judgments (not a dataset or annotation result). Optional local browser smoke:

```bash
python backend/scripts/verify_dataset_review_browser.py --frontend-url http://127.0.0.1:5173
```

Install Playwright and a reviewed Chromium binary separately. This smoke uses temporary fixture packets, performs save/export/CLI reimport and monitors network requests; it never produces human annotation records.
