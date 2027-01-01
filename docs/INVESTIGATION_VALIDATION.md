# Phase 18 — Real-data investigation replay and coverage-aware retrieval

## Decision

The Phase 17 investigator repeatedly retrieved the same passages, and its conservative rule engine did not produce directional relations on the open-domain AVeriTeC replay. Phase 18 fixes the retrieval policy without weakening abstention or promoting the experimental NLI adapter. **The open-domain reasoning gate remains blocked.**

## Dataset, provenance and method

Use the pinned, isolated local development partition from [the Phase 15 AVeriTeC research intake](AVERITEC_RESEARCH.md). AVeriTeC (Schlichtkrull, Guo and Vlachos, NeurIPS 2023) is published under CC BY-NC 4.0 in its pinned upstream repository. This is noncommercial research; review permissions before commercial use. The raw corpus remains in ignored `research_work/`. Only aggregate metrics are committed.

- All **486** eligible development cases were replayed; no cases were dropped by the investigator contract. There are 487 explicit claim parts (one compound case), 1,251 distinct normalized answer passages, and 1,256 case-to-passage links. Zero otherwise usable answer observations exceeded the passage constraints.
- Use the same fixed BM25 ranker (k1=1.2, b=0.75), answer-only text including supplied Boolean explanations, and content-hash tie break for all strategies. No curated question, verdict, article URL, case ID or gold membership enters ranking. Gold relevance is the case's attached usable answers, deduplicated by the investigator's exact normalized passage fingerprint; other relevance is unlabeled.
- Invoke the actual investigator with an in-process replay provider. Each strategy has two searches per claim part and retains at most four snippets per part, no submitted passages. Initial top-two ranking is identical. The legacy comparison explicitly uses the original policy; this replay-only option requires an injected provider and is never exposed by the API. For the adaptive string, generated terms are treated as soft lexical expansion, not NewsAPI Boolean semantics.
- The neutral comparator retrieves ranks 1–2 then 3–4 from the original ranking. Phase 17 retrieves the top two of its adaptive query. Phase 18 continues the neutral query with page 2 when round 1 produced usable results but no aligned candidates; otherwise it inspects up to four adaptive results and retains at most two, prioritizing unseen unique text. The new policy was selected after inspecting the baseline on this public development pool; it is **not a blind test or a generalization guarantee**.
- Run a separate attached-answer diagnostic using the real contextual engine on each eligible case part against every case-attached answer directly (outside the live retrieval cap). No pairwise labels are inferred from case verdicts. Also replay the existing 17 developer-authored public excerpt contracts through the submitted-mode investigator, a regression check rather than independent accuracy.

## Recorded result

| Strategy | Final hit | Macro recall | No novel passage in follow-up | Mean unique passages |
| --- | ---: | ---: | ---: | ---: |
| Neutral top-four comparator | 65.4% | 43.2% | 0.0% | 4.01 |
| Phase 17 adaptive top-two | 58.6% | 35.5% | 83.1% | 2.19 |
| Phase 18 coverage-aware | 65.4% | 43.2% | 0.0% | 4.01 |

Hit = fraction of cases retrieving at least one attached eligible answer. Macro recall = average fraction of each case's attached eligible answers retrieved. No novel follow-up = fraction of cases whose second round returns no new normalized retained passage. All arms started with 58.6% hit. The revised policy rescued 33 initially missed cases (6.8% of 486), and improved macro recall by 7.7 percentage points over Phase 17. It **matched**, not beat, the simpler neutral comparator. Because all cases lacked aligned directional passages, the new policy selected neutral continuation throughout this replay. Its adaptive novelty branch is covered by authored tests, not demonstrated by this corpus.

### Reasoning coverage is the critical blocker

- All **487** parts across the 486 development cases remained insufficient in all retrieval arms.
- With case-attached evidence provided directly, all **1,258** part/passage comparisons remained insufficient. This isolates a rule-coverage limitation beyond retrieval quality.
- The known 17 public-excerpt contracts returned 15 expected relations, including 10 directional predictions. These narrow developer-authored checks are not representative and were known before evaluation.
- Do not interpret abstention as correct fact checking, claim falsity, or a calibrated abstention threshold. AVeriTeC case verdicts are not passage-level entailment labels. Model promotion requires fresh, independently annotated claim-evidence pairs, including Marathi/Hindi and negation/scope cases, checked for overlap and permissions. See the [NLI regression](NLI_REGRESSION.md).

## Runtime improvements

The public endpoint remains `POST /analysis/investigation-agent`. Reports now identify version `investigation-agent-v2`, and live trace entries record `strategy`, `page`, `candidate_limit`, `returned`, `selected_observations` and `new_passages`. The page-2 continuation keeps the first-round page size of two (so ranks are not skipped). The existing provider call count, timeout, fixed HTTPS destination, per-request retained-text cap, consent, and no-storage policy are unchanged. Adaptive candidate inspection is capped at four, and the existing 256 KiB response cap still applies. Repeated observations may fill otherwise unused slots, without being misrepresented as additional unique evidence. The fictional demonstration and submitted-only flow remain offline.

The [Investigation agent workspace](http://127.0.0.1:5173/investigation-agent) has an aggregate research validation panel with the measured results and explicit limitations. This is not a live dataset browser; no case text, URLs or individual predictions are committed. Live NewsAPI ranking and source authenticity remain unverified.

## Reproduce

From the repository root using the previously imported pinned local corpus (see Phase 15 for intake steps; explicit acknowledgment of noncommercial terms required):

```bash
python backend/scripts/benchmark_investigation_agent.py --research-dir research_work/averitec-v1 --out research_work/averitec-v1/agent_replay_new.json --acknowledge-noncommercial
```

Use a new output filename for each run. The script verifies the local development partition fingerprint with the Phase 15 import report. The recorded [aggregate JSON](../frontend/src/app/data/investigationReplayReport.json) contains all three arms, the supplied India-location slice (not a language diagnostic), and separate reasoning diagnostics. No network, model download, secret, or training is required. The report can be reproduced independently from the pinned corpus.

Run backend tests and the frontend build after changes. CI exercises synthetic retrieval and orchestration contracts without requiring third-party case text.
