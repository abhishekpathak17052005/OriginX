# Phase 15 — AVeriTeC real-world research intake

This phase adds a real third-party, noncommercial research corpus and an actual lexical retrieval diagnostic. It does not expand the original 324-pair OriginX NLI gold set, verify claims live, collect independent OriginX annotation, or train/deploy a model.

## Source and license

- **Dataset:** [AVeriTeC: A Dataset for Real-world Claim Verification with Evidence from the Web](https://fever.ai/dataset/averitec.html), Michael Sejr Schlichtkrull, Zhijiang Guo, Andreas Vlachos (NeurIPS Datasets and Benchmarks 2023, [paper](https://openreview.net/forum?id=fKzSz0oyaI)).
- **Official data checkout:** [MichSchli/AVeriTeC](https://github.com/MichSchli/AVeriTeC/tree/7c62d1ec8df3fb560d6efe2b85fa191135636f81), revision `7c62d1ec8df3fb560d6efe2b85fa191135636f81`. Only the published train and dev splits are used. The official 1,000-example test is not used.
- **Terms:** the pinned official README states [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). This is a local, noncommercial research experiment. Raw dataset text, URLs, derived per-case labels and case-level predictions are not included in this repository or frontend. Attribution remains required; upstream evidence may incorporate third-party material. Before any commercial use, redistribution or adapter training toward a commercial product, obtain appropriate permissions and review third-party rights. This module does not grant such permission.
- Case verdicts are the four upstream case-level outcomes, not individual evidence entailment/contradiction/neutral labels. No fabricated labels or translations are added.
- India-tagged rows use the upstream location ISO field; they do not establish claim language or Hindi/Marathi coverage.

## Recorded intake

| Partition | Real cases | QA answers | Usable sourced QA answers |
|---|---:|---:|---:|
| Upstream train | 3,068 | 8,479 | 7,545 |
| Upstream dev | 500 | 1,399 | 1,278 |
| All imported | **3,568** | **9,878** | **8,823** |
| Research training candidates | 2,462 | 6,891 | 6,242 |
| Public development diagnostic | 486 | 1,380 | 1,278 |
| Quarantine | 620 | 1,607 | 1,303 |

The import stores all 3,568 rows in separate private JSONL partitions. A usable answer has nonempty question/answer text, an HTTP(S) source URL, and a non-unanswerable answer type. The URLs were syntax-checked, not fetched or independently validated. Empty claim or missing fact-check article URL and groups containing unusable cases are held conservatively. The source reports 404 cases with location tag IN; the eligible diagnostic contains 57. The actual aggregate [import report](../frontend/src/app/data/averitecImportReport.json) has exact per-split counts, fingerprints and verdict distributions.

### Overlap audit

Before designating training candidates, group cases transitively by normalized exact claim, canonical original/cached original claim URL, fact-check article URL, and word-trigram near duplicate similarity (Jaccard ≥ 0.8 with at least three distinct trigrams). URL identity removes common tracking parameters and fragments, normalizes host/scheme, and preserves the path and other query. Also hold any training component that shares a usable source/cached evidence URL with any upstream dev case.

- 2,357 identity components; **5** components cross train/dev and include 21 training cases.
- 304 near-duplicate edges in the full import.
- 41 training cases directly share at least one dev evidence URL; withholding their entire components holds 309 training cases.
- 105 cases lack usable sourced QA; 1 case has missing usable claim/article metadata. The quality gate holds affected train components, including other cases grouped with them.
- 620 cases quarantined overall (reason counts overlap). The remaining training candidates share no detected identity component or canonical usable evidence URL with any upstream dev case.

This is a conservative heuristic; it does not guarantee semantic/event isolation or independence from pretraining. The original public dev split is a diagnostic, not a new blind evaluation dataset.

## Real retrieval diagnostic

All 486 eligible development cases query a fixed pool of 1,270 unique curated QA documents derived from 1,278 usable answers. Build a lexical BM25 index (k1=1.2, b=0.75). A case's attached QA is treated as relevant; other cases' relevance is unlabeled. Deduplicate normalized question/answer text and use a stable content-hash tie break. Two fixed document representations are compared on the same pool. The query is just the claim. No verdict, justification, case ID, source URL, publisher, or split is a ranking feature.

| Fixed representation | Hit@1 | Hit@5 | Hit@10 | Macro recall@10 | MRR@10 |
|---|---:|---:|---:|---:|---:|
| Answer-only | 47.7% | 68.1% | 75.1% | 53.6% | 0.567 |
| Question + answer | 71.6% | 87.7% | 92.8% | 78.3% | 0.789 |

Hit@k is the proportion of queries with at least one attached QA in the first k returned results. Macro recall@k averages the fraction of a query's attached QA retrieved. MRR@10 counts reciprocal rank of the first attached QA within the first 10. The [aggregate retrieval report](../frontend/src/app/data/averitecRetrievalReport.json) includes additional cutoffs and the India-location subset.

**Do not interpret these as fact-check accuracy, NLI accuracy, or live web retrieval.** The corpus is constructed from curator-supplied QA, with questions often strongly related to the claim; the question+answer variant benefits from that annotation. The measured retrieval task is easier and different from finding independent web evidence. No checkpoint or thresholds were fitted/selected using this diagnostic.

## Reproduce locally

From the OriginX repository root. Python 3.12; Git and standard library only (no API key or model). The commands intentionally store third-party raw files under Git-ignored `research_work/`. Review the source terms first and acknowledge noncommercial use.

```bash
mkdir -p research_work
git clone https://github.com/MichSchli/AVeriTeC.git research_work/averitec_upstream
git -C research_work/averitec_upstream checkout 7c62d1ec8df3fb560d6efe2b85fa191135636f81

python backend/scripts/import_averitec.py --upstream research_work/averitec_upstream --out research_work/averitec-v1 --acknowledge-noncommercial

python backend/scripts/benchmark_averitec_retrieval.py --research-dir research_work/averitec-v1 --out research_work/averitec-v1/retrieval_report.json --acknowledge-noncommercial
```

Use a new output directory for each run. The importer verifies pinned train/dev and README SHA-256, validates the upstream schema, preserves the case verdict, separates data by research partition and checks detected overlap. It refuses in-repository raw output outside `research_work/`. The benchmark checks the derived dev artifact against its report hash before running.

Artifacts created locally: `train_candidate.jsonl`, `development_diagnostic.jsonl`, `quarantine.jsonl`, `import_report.json`, `retrieval_report.json`. Only the two aggregate reports are checked in (under frontend data); no raw cases or model weights. The Evidence Reasoning Lab displays the recorded reports, not a live status claim. The original OriginX v1 data and model runtime remain unchanged.

## Future promotion gate

Complete actual human annotation for OriginX v1, assemble a separately permissioned, fresh, event-held-out evaluation set (including independently verified multilingual pair labels), and require the frozen and candidate NLI models to pass external NLI/negation regression diagnostics before promoting any adapter. The [Phase 16 evaluation](NLI_REGRESSION.md) completed the public regression and the current adapter failed its research screen. AVeriTeC's case-level labels and the curated QA retrieval results cannot substitute for these gates.
