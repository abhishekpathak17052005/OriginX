# Phase 20 — private model release gate

**Status: blocked.** The frozen MiniLM remains pinned to human review; neither it nor the Phase 13 experimental adapter has qualified for automated fact-checking. The public OriginX v1 dataset (324 pairs), the fictional challenge cases and previous public benchmarks cannot be reused as a fresh independent domain holdout. No fresh source records or independent reviewer judgments have been invented.

## A. Collect and keep a private domain corpus

Appoint a custodian, source curators and independent reviewers, including reviewers competent in Hindi and Marathi. Collect actual dated claims and rights-cleared evidence, verify quotation/context/source and language fidelity, group related events and translated claim/evidence families, and assign whole events/families to calibration or heldout before seeing predictions. Keep the holdout hidden from the model development team; do not train on calibration or heldout. Record all known domain exposure, including prior training, development, demos, evaluations and prompt cases. Do not put source snippets, private reviewer material or private dataset artifacts in Git. Use access-controlled storage, not just Git ignore.

The minimum is **1,170 independently double-reviewed language-pair rows**:

| Partition | Per language / NLI relation | Across all 3 languages | Distinct events per language | Distinct events per language / relation |
|---|---:|---:|---:|---:|
| Calibration | 30 | 270 | 15 | 10 |
| Heldout | 100 | 900 | 30 | 20 |

Languages: English, Hindi, Marathi; relations: entailment, contradiction, neutral. Translation families reduce independence; 1,170 rows do not imply 1,170 separate events. At least 2,340 first-pass judgments plus necessary adjudications are required. An NLI relation describes whether the **evidence passage** supports, contradicts or does not settle the **claim**; a source's factual verdict or AVeriTeC case label is not automatically a pair label.

Use UTF-8 JSONL (one object per line). The following is a **schema template only**, not an observed or annotated record:

```json
{"id":"<unique-id>","event_id":"<event-group>","family_id":"<translated-pair-family>","language":"<en|hi|mr>","split":"<calibration|heldout>","premise":"<actual evidence passage>","hypothesis":"<actual observed claim>","claim_url":"<actual claim URL>","evidence_urls":["<actual evidence URL>"],"observed_date":"<YYYY-MM-DD>","rights_reference":"<private rights/consent record reference>","reviews":[],"adjudication":null}
```

Each review/adjudication object must have exactly these fields. These placeholders are not a review:
```json
{"reviewer_id":"<distinct pseudonymous reviewer ID>","relation":"<entailment|contradiction|neutral|cannot_determine>","source_fidelity":"<verified|issue|uncertain>","language_fidelity":"<verified|issue|uncertain>","independent":true,"reviewed_date":"<YYYY-MM-DD>","rationale":"<reviewer's independent justification>"}
```

Reviewers work separately without model suggestions or other reviews. Use two distinct pseudonymous IDs (lowercase letters, numbers, underscore or hyphen, 3–32 characters starting with a letter) and keep identity mappings privately. Consensus is accepted only when both reviewers verify source and language fidelity and agree on a relation. Otherwise a distinct third reviewer must verify both fidelities and adjudicate; unresolved records block the seal. Do not convert unresolved judgments to neutral. No adjudicator may overwrite verified consensus. Structurally valid self-attestation is not proof of independence or reviewer identity.

**Phase 21 update:** the audit now requires the pinned 12,388-row AVeriTeC exposure inventory, in addition to the automatically loaded OriginX v1 inventory. Generate it and seed the exposure file using [Domain corpus collection](DOMAIN_CORPUS_COLLECTION.md). This intentionally blocks older incomplete inventories and invalidates their seals. Append additional known exposure using this separate schema:
```json
{"id":"<known exposed pair ID>","event_id":"<known event group>","family_id":"<known family>","language":"<en|hi|mr>","premise":"<exposed evidence>","hypothesis":"<exposed claim>","source_urls":["<known source URL>"]}
```

Use project root commands from Git Bash, with the same Python environment as the backend and optional CPU NLI dependencies installed. Create empty intake files only for an initial audit; populate them with real reviewed/exposed data before sealing. Keep all paths under ignored `review_work/` or `research_work/`, or outside the repo.

```bash
mkdir -p review_work/phase20-release-intake
touch review_work/phase20-release-intake/corpus.jsonl
# Generate the pinned public inventory using DOMAIN_CORPUS_COLLECTION.md, then:
cp research_work/phase21-domain-pilot/averitec_known_exposure.jsonl review_work/phase20-release-intake/exposure.jsonl
python backend/scripts/audit_release_corpus.py \
  --corpus review_work/phase20-release-intake/corpus.jsonl \
  --exposure review_work/phase20-release-intake/exposure.jsonl \
  --out review_work/phase20-release-intake/audit.json
```

This checks schema, review resolution, class/language/event minima, conflicting translation labels, repeated claim URLs masquerading as separate events, exact pair duplicates, split/exposure event/family/ID/normalized text/canonical URL collisions, and within-language word-trigram Jaccard ≥ 0.8 near duplicates. Report overlap counts are detected affected later records (not the count of every member of overlapping groups). This cannot detect all paraphrases, translated leakage, undisclosed model-training data or falsely declared event IDs; the custodian must verify those independently. Audit outputs are aggregate only, refused if the destination exists, created with restrictive permissions where supported by the OS. An initial audit on truly empty intake files recorded **0/1,170 reviewed pairs and 324 known v1 exposures**. This is the snapshot visible in the lab, not live review progress.

## B. Seal candidate and policy before heldout inference

Use a full inventoried local safetensors model with `originx-nli.json` and three-label configuration. The frozen base provisioning instructions are in [NLI_VALIDATION.md](NLI_VALIDATION.md). The existing low-rank adapter is not a standalone candidate directory. An independent custodian must attest to rights, review identities/independence, known exposure inventory and frozen weights/policy before holdout inference; only make attestations if true.

```bash
export INTAKE=review_work/phase20-release-intake
export BASE=backend/models/phase11-nli
export CANDIDATE=/path/to/full-inventoried-model
python backend/scripts/release_nli_gate.py seal \
  --corpus "$INTAKE/corpus.jsonl" --exposure "$INTAKE/exposure.jsonl" \
  --base "$BASE" --candidate "$CANDIDATE" --out "$INTAKE/seal.json" \
  --acknowledge-rights-and-distinct-independent-reviewers \
  --acknowledge-complete-known-exposure-inventory \
  --acknowledge-candidate-and-policy-frozen-before-holdout-inference
```

The seal binds corpus/exposure hashes, pinned v1 manifest, aggregate audit, model inventories, external benchmark input digests, thresholds and data requirements. The command refuses blocked corpora **before** model inspection. A seal binds bytes, not truth of claims or secure custody.

## C. Evaluate, never auto-promote

Use the pinned external inputs described in [NLI_REGRESSION.md](NLI_REGRESSION.md); keep the NaN-NLI CSV at the pinned path shown below or substitute its actual location.

```bash
python backend/scripts/release_nli_gate.py evaluate \
  --corpus "$INTAKE/corpus.jsonl" --exposure "$INTAKE/exposure.jsonl" \
  --base "$BASE" --candidate "$CANDIDATE" --seal "$INTAKE/seal.json" \
  --xnli-test research_work/nli-external/xnli.test.tsv \
  --nan research_work/nli-external/nan-nli/data/nan.csv \
  --indic-mr research_work/nli-external/xnli_mr.json \
  --out "$INTAKE/evaluation.json"
```

Both models score the same private inputs offline. Fit temperature separately per language using only the calibration partition (fixed grid 0.5–3); apply fixed decision gate top score ≥ 0.85 and margin ≥ 0.20. No holdout-dependent threshold tuning. Missing scores and abstentions do not count as correct predictions. Each language must pass:

| Criterion | Required |
|---|---:|
| Uncalibrated top-1 macro F1 | ≥ 0.80 |
| Calibrated directional precision | ≥ 0.95 |
| Correct directional recall (correct support/contradiction decisions divided by true directional pairs) | ≥ 0.50 |
| Contradiction predicted as entailment / all true contradictions | ≤ 0.02 |
| Decision coverage (including neutral decisions) | ≥ 0.50 |
| Calibrated top-1 ECE, 10 equal-width bins, scored inputs only | ≤ 0.10 |
| Scored fraction per partition | ≥ 0.95 |

No regression against frozen on heldout per language and pinned public XNLI, NaN-NLI, IndicXNLI slices: top-1 correct and directional precision cannot decrease; false supports cannot increase; decision coverage can fall by at most 5 percentage points. Undefined directional precision fails comparison. External comparison uses the unchanged raw gate. Recheck all sealed inputs after inference. The best result is `eligible_for_manual_release_review`, not production approval. These are conservative project engineering criteria rather than externally certified safety criteria; even passing is not proof of factual accuracy, statistical independence, indistinguishable group mix or real-world safety. The custodian must assess uncertainty, event-level error patterns, privacy, deployment integration, monitoring and rollback separately. After holdout exposure, tune on development data and acquire a new holdout before retesting; do not repeatedly optimize on this holdout.

## D. Actual new public diagnostic (not a release corpus)

Run the pinned base and unchanged adapter on newly selected XNLI English/Hindi and IndicXNLI (translated Marathi) samples. Prior Phase 11/16/19 selected IDs, prompt/premise groups and exact normalized sentences are excluded within each language/corpus. English/Hindi translation families remain together; Marathi uses local normalized premise groups. Cross-language Marathi overlap and exposure during upstream pretraining cannot be ruled out. These labels were supplied by the upstream NLI datasets, not independently reviewed by OriginX or validated against real-world misinformation. The English and Hindi slices are correlated translations.

```bash
python backend/scripts/benchmark_release_candidates.py \
  --xnli-test research_work/nli-external/xnli.test.tsv \
  --indic-mr research_work/nli-external/xnli_mr.json \
  --base backend/models/phase11-nli \
  --adapter backend/model_adapters/originx-nli-v1 \
  --out research_work/nli-external/phase20_new.json
```

Actual CPU run: 90 calibration + 180 heldout inputs in each of three languages; 810 language-pair inputs, 1,620 inferences across the two artifacts. No training or runtime modifications.

| Language | Model | Top-1 correct / 180 | Macro F1 | Directional precision | Decision coverage |
|---|---|---:|---:|---:|---:|
| English | Frozen | 140 | .776 | 98.18% | 53.33% |
| English | Adapter | 137 | .762 | 95.45% | 27.78% |
| Hindi | Frozen | 126 | .699 | 93.33% | 46.67% |
| Hindi | Adapter | 118 | .655 | 100% | 12.78% |
| Marathi (translated) | Frozen | 108 | .600 | 89.47% | 13.89% |
| Marathi (translated) | Adapter | 105 | .580 | Undefined | 0% |

All six slices fail at least one metric. The adapter's apparently high Hindi precision accompanies low decision coverage; Marathi abstention is not 100% precision. Public diagnostic counts are below the domain-heldout minima and not a substitute for the private gate. The actual aggregate data (no raw benchmark/private records or predictions) is in `frontend/src/app/data/releasePublicDiagnosticReport.json`; the separate aggregate corpus audit is `releaseCorpusAuditReport.json`. Both are displayed in the Evidence Reasoning Lab.

**Next milestone:** obtain real rights-cleared domain records, independent judgments and custodial separation, not synthetic review labels or yet another claim of automatic verification.
