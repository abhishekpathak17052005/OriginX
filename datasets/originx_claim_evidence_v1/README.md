# OriginX Claim–Evidence v1.0.0

**A source-grounded multilingual pilot corpus for evidence relation learning.**

Release: 1 January 2027. This is an original **author-labeled, constructed evaluation/training dataset** based on real facts from 18 attributed public sources/events. It is not a collection of circulating social-media misinformation, not independently fact-checked or translated by human reviewers, and not a representative estimate of real-world misinformation prevalence.

## Dataset composition

| Split | Source/event groups | Claim families | Pairs | English | Hindi | Marathi |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Train | 12 | 72 | 216 | 72 | 72 | 72 |
| Validation | 3 | 18 | 54 | 18 | 18 | 18 |
| Test | 3 | 18 | 54 | 18 | 18 | 18 |
| Total | 18 | 108 | 324 | 108 | 108 | 108 |

Each event has six intentionally distinct claim variants: two entailed by the evidence, two contradicted by it and two not established by it. Every variant has one English, one Hindi and one Marathi rendering; the 324 rows therefore represent **108 claim families**, not 324 independent claims. Evidence in each language is an authored paraphrase of cited source facts. These are same-language pairs, not cross-language premise/hypothesis pairs. Every language has 36 pairs per label. Each of space, Indian heritage/civic history and environment has six source groups and 108 pairs.

### Labels

| Label | Meaning |
| --- | --- |
| `entailment` | The evidence supports the claim as written. |
| `contradiction` | The supplied evidence explicitly conflicts with at least one part of the claim. A date, quantity, location, event order or scope change may constitute a conflict. |
| `neutral` | The particular evidence does not establish the additional claim, and does not explicitly contradict it. Neutral does not mean false, verified, or a real-world fact-check verdict. |

Examples cover date/event conflation, quantity and unit changes, location/entity swaps, negation, scope changes, unsupported counts/durations/details, and supporting paraphrases or conversions. False-looking and unresolved claims are deliberately constructed educational examples, not quotes attributed to real people or claims known to have circulated.

### Provenance and files

- [sources.tsv](sources.tsv): 18 source/event groups, primary/supporting links, publisher, domain, predetermined split and source-grounded evidence paraphrases in all three languages. Sources were checked during creation on 1 January 2027 (India time). Some links point to dated reports; claims about those reports preserve their temporal scope.
- [claim_families.tsv](claim_families.tsv): the 108 original claim concepts, three language variants, evidence-relation labels, case types and English author rationales. This is the annotation audit table.
- [train.jsonl](train.jsonl), [validation.jsonl](validation.jsonl), [test.jsonl](test.jsonl): model-ready UTF-8 JSON Lines. These deterministic materializations are suitable for reading with Python, Hugging Face Datasets or other JSONL-capable ML tooling.
- [manifest.json](manifest.json): exact row and label counts, source/event group split, release scope and SHA-256 fingerprints.
- [validation_baseline.json](validation_baseline.json): actual frozen model validation run; **not** training results or test-set results.

No raw public-source article text, external training datasets, personal records, or model weights are distributed here. The summaries and examples are authored, rather than copied verbatim. Review source terms and attribution obligations before redistribution; no additional open-data license is asserted on source content.

### Example record (English)

```json
{
  "id": "chandrayaan3-03-en",
  "group_id": "chandrayaan3",
  "family_id": "chandrayaan3-03",
  "language": "en",
  "premise": "Chandrayaan-3 departed Sriharikota aboard LVM3-M4 on 14 July 2023. Vikram touched down on the Moon on 23 August 2023, and the Pragyan rover was deployed after the landing.",
  "hypothesis": "Chandrayaan-3 landed on the Moon on 14 July 2023, its launch day.",
  "label": "contradiction",
  "source": "https://www.isro.gov.in/ISRO_EN/Ch3_Propulsion_Module_moved_from_Lunar_orbit_to_Earth_orbit.html",
  "split": "train",
  "claim_origin": "constructed_not_observed",
  "annotation_status": "author_labeled_pending_independent_review"
}
```

For NLI, use **premise and hypothesis as input text, label as target**. The ID, source, language, split, family IDs and annotation status are metadata for audit/evaluation only. Do not use the claim-family audit rationale, case-type, filenames, or other label-correlated metadata as model features.

## Splitting and leakage

Splits are preassigned by entire source/event group (four train, one validation, one test group per domain). Every variant and all translations of the same event are grouped in one split. Exact normalized claim duplicates, duplicate source URLs and repeated evidence across event groups are rejected; same-language exact text overlaps between splits in both input roles are checked. No random row split is allowed. Publishers and general subject areas do cross splits, and semantic overlaps, paraphrase artifacts and prior-model exposure to public facts cannot be ruled out. Do not claim external held-out or independent dataset accuracy.

This small, balanced pilot is suitable for demonstration, validation, focused error analysis and prototyping fine-tuning. It does not yet provide enough independent events or genre coverage for production-grade training. The test split is committed for future use but was not used for the baseline run. A subsequent [experimental adapter run](../../backend/model_adapters/originx-nli-v1/README.md) evaluated it after validation-only checkpoint selection, so its results are now known. If training or selection uses test labels, the split ceases to be held out. Keep future independent human annotations and later release test sets separate from this known, public corpus.

## Validation baseline (frozen Phase 11 model, no fine-tuning)

The existing pinned MiniLM NLI model was run on **all 54 validation rows only** using the unchanged confidence gate. The old and contextual offline grammars each abstained on all 54; their zero coverage is not correctness. The neural gate issued 36 predictions, got 29 right and abstained on 18. Overall accuracy counting abstentions as incorrect was 53.7%; accuracy when decided was 80.6%. Four actual contradiction cases were labeled as entailment. Results are developer-authored validation labels, not independent fact verification. The model and runtime policy remain unchanged. Test inference was intentionally not run.

To reproduce the data files (no network or model required), from the repository root:

```bash
python backend/scripts/build_originx_dataset.py --check
# If intentional edits are made to either authoring TSV, rebuild and review the diff:
python backend/scripts/build_originx_dataset.py
```

To reproduce the validation baseline with optional provisioned local weights, follow [NLI setup](../../docs/NLI_VALIDATION.md), configure `EVIDENCE_NLI_MODEL_DIR`, and run from `backend/`:

```bash
python scripts/evaluate_labeled_nli.py --input ../datasets/originx_claim_evidence_v1/validation.jsonl --format jsonl --languages en hi mr --per-label 6 --with-nli
```

The per-language, per-label selection is exactly the complete validation file. No model weights or runtime thresholds are trained by this command. The aggregate report contains no raw input rows. Re-evaluating after changes requires versioning the report and checking its recorded dataset hash.

## Independent review before research/training claims

Reviewers should work from the source URL and the localized evidence/claim, **without seeing the current label/rationale during first-pass annotation**. Record two independent judgments per row: reviewer ID (pseudonymous), proposed relation, source fidelity, translation fidelity, ambiguity/notes, and the exact reviewed release/record ID. Adjudicate disagreements; calculate inter-reviewer agreement and per-language quality; record corrections in a new version with an audit trail. The blank [review template](review_template.tsv) is available for this purpose; no human review has been fabricated. The [Phase 14 private review workflow](../../docs/DATASET_REVIEW.md) is now the supported packet, agreement and adjudication pipeline; the template remains historical. Human responses have not yet been collected.

Expand future versions with independently sampled Indian public fact-checks under appropriate permissions, timestamps, article-level source provenance, out-of-domain events and cross-language evidence pairs. Do not use this constructed corpus to claim detection of live misinformation, diagnose individuals, or assign a credibility score to a publisher.
