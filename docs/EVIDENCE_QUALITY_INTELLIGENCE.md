# Phase 25 — Evidence quality and scope audit

The Investigation Agent now includes a separate evidence scope audit at `/investigation-agent#evidence-quality`. It compares literal evidence cues, displays exact context, retains source metadata as unverified, and presents existing passage-only relation candidates alongside those cues. It does not assign a source truth score or automatically change any factual verdict.

## Investigator workflow

- Enter up to four explicit claim parts and 1–12 exact source passages. Optionally choose up to eight entity anchors already present in a claim part. Add supplied publication dates, publisher names, and HTTP(S) source URLs. Load a fictional scope example, or copy the first 12 registered passages from the current investigation (first observation's publisher/URL; publication date remains blank for manual review).
- **Literal relevance:** show matching and absent claim tokens using the existing Unicode-aware index; show existing scope markers for negation, quantity and qualifiers. This is not semantic relevance, entailment or a probability.
- **Entities:** exact word-sequence matching, with normalized case/Unicode and token boundaries, including Indic combining marks. Anchors are applied only to claim parts that contain them. A mention—even inside a quotation—does not prove identity, authorship, or reference to the same entity. No automatic named-entity recognition, alias resolution, or coreference.
- **Dates:** parse full ISO dates or supported English day/month/year and month/day/year forms, including valid calendar checking. Mark relative and ambiguous slash/hyphen dates unresolved. Compare absolute **mentions**, not event identity or occurrence. Publication metadata is separately compared chronologically to claim date mentions; never infer event timing or reject later corrections.
- **Numbers:** extract capped decimal literals, supported grouped thousands and finite unit aliases; exclude date spans. Show matching values and other literals with the same normalized unit, or no comparable literal. Bare numbers have no inferred measurement dimension. For quantities like 150 minutes vs 2 hours and 30 minutes, the existing typed rule engine may still identify equivalent quantities while the literal audit notes other values. No contradiction inferred from a number or unit alone.
- **Quotations:** identify bounded ASCII/curly double-quoted text; search exact case-sensitive wording with word-boundary protection, preferring occurrences inside source quotes. If wording is not exact, flag a similar quoted fragment only when at least two non-stopword tokens overlap with Jaccard similarity ≥0.5. Show exact surrounding passage (up to 100 characters either side). This is not verification of speaker, original recording, manipulation, or intent.
- **Conflicting evidence:** when passages have opposing directional claim-relation candidates, compare the passages directly in both directions using the existing rule engine. Mark direct reciprocal conflict candidate only when both text comparisons produce contradiction candidates. Resolve using the original records, not majority vote. No model threshold changes.
- **Optional semantic second opinion:** after the audit, explicitly invoke the existing pinned local NLI review on the report's representative passages. Review categories and model-unavailable status remain distinct from the audit. Unselected pairs are unreviewed. This does not establish semantic relevance or source truth.
- Export the audit and optional separate model review as JSON. Preserve exact source text and all normalized duplicate observations. Only representative text is audited; identical normalized wording does not establish source independence.

## API and safety

`POST /analysis/evidence-quality` accepts:

```json
{
  "claim": "The North Bridge reopened on 12 January 2026.",
  "anchors": ["North Bridge"],
  "records": [
    {
      "passage": "The North Bridge reopened on 2026-01-12.",
      "publisher": "Fictional council",
      "published_on": "2026-01-13",
      "url": ""
    }
  ]
}
```

Strict JSON fields: claim and passage max 2,000 characters, anchors 100 chars each (up to eight), records max 12, publisher 200, URL 1,800, optional publication date canonical ASCII YYYY-MM-DD with valid calendar day. Invalid/non-HTTP(S) source URLs are discarded, not fetched. Request body cap 1 MiB and analysis rate limiter. No storage, external provider or inferred source authenticity. Offsets are Unicode code points, zero-based and end-exclusive relative to the exact displayed field (explicit claim part after decomposition or representative passage); all displayed cue arrays bounded to 12 dates/numbers and 4 claim quotes, count disclosed when truncated.

Limitations include semicolon/newline claim splitting (including inside quoted text), incomplete date language grammar, unsupported abbreviated/ambiguous date formats, English-only relative date patterns, no nested/single-quote parser, no number-unit scope binding, no name disambiguation. No absence or mismatch cue modifies the original rule or model output. Relevance without shared tokens is possible.

## Observed public cue profile

Exact pinned Phase 21 AVeriTeC-derived English public research pilot, 591 distinct identity groups, CC BY-NC 4.0 research use. Counts describe literal patterns in the supplied excerpts, not independently reviewed facts or full source documents. Upstream questions, case verdicts and pair labels are not used.

| Cue | Observed |
|---|---:|
| Claim with a supported valid absolute date | 5 |
| Passage with a supported valid absolute date | 33 |
| Claim with unresolved date cue | 6 |
| Claim with numeric literal | 240 |
| Passage with numeric literal | 301 |
| Claim containing double-quoted wording | 55 |
| Passage containing double-quoted wording | 100 |
| Both have absolute date mentions | 2 |
| Shared absolute date mention | 1 |
| Quoted claim with at least one verbatim wording match | 2 |

The small date intersection, and only two detected verbatim quote matches, show why a scope audit often has to abstain. They do **not** imply the other claims or sources are false; answer excerpts are frequently incomplete or paraphrased.

### Controlled perturbation checks

Deterministically hash-select 120 public excerpts independent of labels. Append explicitly fictional marker sentences representing one exact and one modified name/date/number/quote variant. Evaluate 240 modified excerpts against a fixed fictional proposition. These are synthetic text-extraction contracts in realistic background text, not new real-world labeled contradictions.

| Contract | Passed |
|---|---:|
| Exact/changed entity anchor | 240/240 |
| Exact/different absolute date mention | 240/240 |
| Exact/different comparable numeric literal | 240/240 |
| Exact/similar quote wording | 240/240 |
| Existing passage-only relation invariant | 240/240 |

No aggregate accuracy claim: pilot is previously exposed, and controlled construction is not a fresh human-adjudicated corpus. Only aggregate counts enter Git; no raw public research materials or private documents are committed. Local semantic review remains the pinned model already present in OriginX, not a new release.

## Reproduce

From `backend/` with existing dependencies and pinned, ignored noncommercial research data:

```bash
PYTHONPATH=. python scripts/benchmark_evidence_quality.py \
  --pilot ../research_work/phase21-domain-pilot/public_pilot.jsonl \
  --out ../frontend/src/app/data/evidenceQualityReport.json
python -m pytest tests/test_evidence_quality.py -q
python scripts/verify_evidence_quality_http.py \
  --pilot ../research_work/phase21-domain-pilot/public_pilot.jsonl
# Optional second opinion using the existing verified local model:
python scripts/verify_evidence_quality_http.py \
  --pilot ../research_work/phase21-domain-pilot/public_pilot.jsonl \
  --frozen-model models/phase11-nli
```

The HTTP verifier uses an isolated loopback server, no external providers, and temporary case storage. It checks 24 selected public cases, fictional date/quantity/quote/entity and opposing-candidate examples, source scope invariance, bad requests, body limits, model unavailable behavior, and optional pinned local inference. Actual run: 605 backend tests passed (31 new); Vite production build passed. All 32 HTTP responses matched expected contracts (27 HTTP 200, four 422, one 413). The pinned local model completed eight fictional text pairs and returned two reciprocal review leads; all rule labels matched the original audit and no factual verdict changed. Browser visual validation remains pending because the local Chromium binary is missing.

Next: independent double-reviewed **evidence quality annotations**, including actual original document context, aliases, translated quotes, attribution, and time-sensitive claims. Measure scope-audit false alarms and missed risks on a fresh blind holdout before using quality cues as a retrieval or verdict gate.
