# Phase 21 — domain evidence collection and private human-review workflow

OriginX now has a reproducible public-source annotation pilot, an expanded mandatory known-exposure inventory, and a local custodian workflow for **new** independent domain evidence. These are separate datasets and must remain separate.

## Measured status

| Item | Recorded count |
|---|---:|
| Pinned AVeriTeC train + development cases processed | 3,568 |
| English public claim/extractive-answer candidates | 591 |
| Distinct heuristic identity groups represented by candidates | 591 |
| Candidate cases with upstream India location metadata | 81 |
| Known-exposure claim markers | 3,567 |
| Known-exposure QA rows | 8,821 |
| Total pinned AVeriTeC exposure records | 12,388 |
| OriginX v1 exposure rows independently loaded by audit | 324 |
| Fresh private reviewed pairs completed | 0 / 1,170 |
| Independently checked source URLs, rights or pair labels in pilot | 0 |

These counts come from the actual pinned local import, not generated news, inferred verdicts or fabricated human judgments. The pilot is English-language text, not a Hindi/Marathi dataset. Location is upstream metadata. We choose one eligible, bounded extractive answer per previously audited train identity group, exclude development and quarantine cases, require an original-claim URL and upstream date, prefer India-tagged cases during deterministic selection, and avoid reusing canonical claim/evidence URLs and normalized claims/pairs. This is a convenience sample for practice, not a representative or statistically independent sample. Claim/evidence sentences and article metadata are upstream material; their accuracy, licenses, original context, source accessibility and dates have not been independently verified. Case-level verdicts are **never copied into NLI pair labels**.

### Reproduce the public pilot locally

AVeriTeC: [upstream repository](https://github.com/MichSchli/AVeriTeC), revision `7c62d1ec8df3fb560d6efe2b85fa191135636f81`, [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). The dataset-level license does not automatically establish rights to the underlying third-party articles or original claims. Keep the pilot local and noncommercial; independently check source rights before redistribution, training or product use. No raw upstream/derived dataset, reviewer opinions or private records are included in this Git commit.

From the OriginX repository root, use Git Bash or equivalent shell with the backend Python environment active:

```bash
mkdir -p research_work
git clone https://github.com/MichSchli/AVeriTeC.git research_work/averitec_upstream
git -C research_work/averitec_upstream checkout 7c62d1ec8df3fb560d6efe2b85fa191135636f81

python backend/scripts/prepare_domain_candidates.py \
  --upstream research_work/averitec_upstream \
  --out research_work/phase21-domain-pilot \
  --acknowledge-noncommercial
```

If the upstream checkout already exists at the pinned revision, skip clone. The importer verifies the pinned file fingerprints and license notice before processing; output paths must be new, and repository outputs must be in ignored `research_work/` or `review_work/`.

Local output:
- `public_pilot.jsonl`: 591 unreviewed candidate rows, public research only. Each has real upstream claim, extractive QA answer and question, source URLs, date metadata, null pair relation and explicit ineligibility for private release.
- `averitec_known_exposure.jsonl`: 12,388 bounded known-exposure records across train, development and quarantine. A claim-only marker repeats the claim in both text fields strictly for exposure matching; it is not an NLI example. One upstream case with an invalid claim is excluded (including its answers).
- `report.json`: aggregate data and reproducible file digests.

The release audit now requires the entire pinned AVeriTeC exposure subset, whether or not its records are reordered. It rejects a missing, incomplete or altered subset; reserve `averitec-` IDs for that inventory (use unique other prefixes for other known exposure). This is in addition to the 324 pinned v1 rows. It is not evidence of complete upstream model-training exposure and cannot discover all semantic paraphrases or shared events. Older Phase 20 aggregate reports are historical; this requirement intentionally invalidates earlier seals that lack the new audit field. Public candidates, including their translations, must not be treated as fresh private holdout.

### Practice on the public pilot (optional)

Use your own actual reviewer alias, not a generated human identity. The command below asks for the alias and prepares 20 tasks.

```bash
read -r -p "Your pseudonymous reviewer ID: " REVIEWER
python backend/scripts/prepare_public_practice.py \
  --pilot research_work/phase21-domain-pilot/public_pilot.jsonl \
  --reviewer "$REVIEWER" --offset 0 --limit 20 \
  --out review_work/public-practice.json --acknowledge-noncommercial
```

Open `backend/tools/release-reviewer.html` as a local file (double-click in Explorer; no server needed). Open the practice JSON, manually check source context, select relation/source/language fidelity, explain the judgment, save, and download your response file. Increase offsets for the other candidates. Practice packets are explicitly a separate protocol; the release collector rejects them. Practice answers are for local learning only and **are not counted as independent holdout judgments**.

## Fresh domain corpus: independent custodian workflow

A real custodian, outside model development, must collect observed claims and source evidence with verified reuse rights; check exact source context and dates; preserve natural-language fidelity for English, Hindi and Marathi; create event and translation-family IDs; isolate calibration versus heldout by event/family. Use actual dated claims, not AI-generated fake labels. Collect data sources with diverse event domains, geographic settings, languages, and evidence relations; avoid merely rewriting the same event to inflate sample size. Keep reviewer identities and rights records separately and securely. Do not redistribute source passages without rights or expose any heldout data to model developers/AI tools. See [MODEL_RELEASE_GATE.md](MODEL_RELEASE_GATE.md) for the exact JSONL schema, requirements and evaluation protocol.

The goal is 270 calibration and 900 heldout language-pair rows (1,170 total); two first-pass judgments per pair, minimum 2,340 judgments plus adjudications. For Hindi and Marathi, pair with reviewers who are competent in the relevant language. Do not translate the old public pilot into a purported new holdout.

### 1. Prepare private intake and assignments

Keep the new unrevised release corpus (with `reviews: []`, `adjudication: null`) in `review_work/phase21-private/corpus.jsonl`. Start the declared exposure file with the generated mandatory AVeriTeC inventory, then append all other known exposure records in the documented schema (ensure the file ends in a newline). The custodian is responsible for completeness.

```bash
mkdir -p review_work/phase21-private
export INTAKE=review_work/phase21-private
cp research_work/phase21-domain-pilot/averitec_known_exposure.jsonl "$INTAKE/exposure.jsonl"
```

Create `$INTAKE/assignments.json` with keys `en`, `hi`, `mr`, each mapped to an array of **three real distinct reviewer aliases** (first two independent reviewers, third adjudicator). Example schema only, replace placeholders with actual assigned pseudonyms before running:

```json
{"en":["<first reviewer>","<second reviewer>","<adjudicator>"],"hi":["<first reviewer>","<second reviewer>","<adjudicator>"],"mr":["<first reviewer>","<second reviewer>","<adjudicator>"]}
```

The CLI refuses invalid aliases, existing sessions, already reviewed drafts, missing/altered pinned exposure, or detected split/exposure collisions. Inadequate class coverage is expected until label review; a batch can be reviewed even if smaller than the final release minimum. Do not create an assignment or attest on someone else's behalf.

```bash
python backend/scripts/review_release_corpus.py prepare \
  --corpus "$INTAKE/corpus.jsonl" --exposure "$INTAKE/exposure.jsonl" \
  --assignments "$INTAKE/assignments.json" \
  --session "$INTAKE/session.json" --packets "$INTAKE/review-packets"
```

Keep session (which contains an HMAC secret), corpus and exposure privately with the custodian; distribute **only the intended individual's packet**. Each task uses a reviewer-specific opaque token; no internal record ID, split, label, rights reference, other reviewer, or model prediction is included. Tasks are sorted by opaque token; reviewers obtain claim/evidence text, source URLs, date and optional English reference for the same translation family. The HMAC token and original prompt are checked on collection. This prevents packet mixups or prompt edits, not impersonation or collusion; use personal secure channels and verify returned files' provenance.

### 2. Review locally

Each reviewer opens the local `backend/tools/release-reviewer.html` file and their JSON packet. It uses no external scripts, sends no network requests by design (CSP restricts connections), and stores only in memory plus explicitly downloaded response files. It displays URLs as text; check destinations before opening in a separate browser session. Reviewers must actually confirm source fidelity or select uncertain/issue. Save each judgment and export before closing. Return the completed response JSON privately to the custodian. Review dates cannot precede observed dates. Responses are self-attested; the software does not verify identities, permissions or whether sources were actually consulted.

### 3. Adjudication and collection

Collect returned first-pass response files in `$INTAKE/returned/review/`. When every first-pass judgment is present, generate packets for only disputed or non-verified rows:

```bash
python backend/scripts/review_release_corpus.py adjudicate \
  --corpus "$INTAKE/corpus.jsonl" --exposure "$INTAKE/exposure.jsonl" \
  --session "$INTAKE/session.json" --reviews "$INTAKE"/returned/review/*.json \
  --packets "$INTAKE/adjudication-packets"
```

Each adjudicator receives anonymized first-pass opinions and the original evidence, bound to exactly those previous responses. Return exported files to `$INTAKE/returned/adjudication/`. If there are no contested rows, omit the `--adjudications` argument below. Reviewers should avoid any identity or personal info in rationales; redaction of reviewer ID fields does not de-identify prose.

```bash
python backend/scripts/review_release_corpus.py collect \
  --corpus "$INTAKE/corpus.jsonl" --exposure "$INTAKE/exposure.jsonl" \
  --session "$INTAKE/session.json" --reviews "$INTAKE"/returned/review/*.json \
  --adjudications "$INTAKE"/returned/adjudication/*.json \
  --out "$INTAKE/collected.jsonl" --report "$INTAKE/collection-report.json"
```

First passes must be complete; unknown/tampered packets, wrong reviewer, date mismatches or changed corpus/exposure are rejected. A third reviewer must actually verify source and language fidelity to resolve contested cases. Unresolved judgments block output; they are never converted to neutral. Retain unresolved opinions privately and fix the underlying evidence or collect replacement records with a new session. For a fully reviewed batch, `collected.jsonl` retains exactly the Phase 20 private schema (no generated gold label); `collection-report.json` runs the release audit and records remaining class/event/family deficits. Even a collected batch may be too small to seal. New batches and holdouts need separate custody and cross-batch exposure/leakage checks. Do not tune after seeing holdout results.

### 4. Continue the model release gate only after real evidence

Use the collected corpus and same pinned-plus-additional exposure inventory with the [Phase 20 audit/seal/evaluate commands](MODEL_RELEASE_GATE.md). The recorded empty fresh intake with the actual full AVeriTeC exposure inventory remains blocked. No model inference, training, automatic judgment, production threshold change or promotion was performed in Phase 21.

## Dashboard and validation

The Evidence Reasoning Lab's Domain evidence collection panel displays `domainSourcePilotReport.json` (actual public pilot aggregate) and `domainReleaseIntakeReport.json` (actual fresh intake audit with the full public exposure inventory). This is not live annotation status. Raw data, review sessions and outputs remain local and ignored.

Run `python -m pytest tests/test_domain_corpus_collection.py tests/test_model_release_gate.py -q` from backend. Tests use **synthetic unit fixtures only**; they are not human annotations. The offline reviewer HTML requires a modern browser; always verify the exported response file before closing.
