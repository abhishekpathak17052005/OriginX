"""Bounded gap-driven discovery. Lexical coverage guides searches, never verdicts."""
from __future__ import annotations

import asyncio
import unicodedata
from typing import Any

import httpx

from app.services.contextual_reasoning import contextual_pair
from app.services.evidence_context import FieldIndex, fingerprint, tokens
from app.services.investigation_agent import (
    Provider, ProviderBlocked, ProviderUnavailable, QUERY_TIMEOUT, clean_url,
    decompose, newsapi_provider, valid_text,
)

VERSION = "adaptive-discovery-v1"
MAX_SEEDS = 12
MAX_POOL = 40
MAX_ROUNDS = 2
MAX_SELECTED = 2
MAX_PROVIDER_RESULTS = 2
GAP_WEIGHT = 0.75
LIMITATIONS = [
    "Coverage is the fraction of distinct claim tokens observed across passages, not factual support, independence, or completeness.",
    "Follow-up questions are deterministic research prompts, not facts or model-generated judgments. Only original passage text enters relation analysis.",
    "Words absent from a passage may be paraphrased; words present may be negated or unrelated. Numeric, date, event and source identity need manual verification.",
    "Local mode ranks the submitted pool only; external mode retrieves English NewsAPI snippets and may miss critical sources. Neither authenticates sources.",
    "Only explicitly consented live mode sends bounded claim-derived terms externally. Submitted source text is never sent, but query selection may reflect which claim terms were found.",
    "Matching normalized passages are deduplicated. Different wording or publishers do not prove independent corroboration.",
    "Two rounds per part, up to two new passages per round. No evidence-based early truth decision; no storage or model inference.",
]


def terms(text: str) -> set[str]:
    return {t for t, _, _ in tokens(text)}


def covered(claim_terms: set[str], passages: list[str]) -> set[str]:
    return claim_terms & set().union(*(terms(p) for p in passages))


def focus_plan(claim: str, observed: set[str], *, has_evidence: bool) -> dict[str, Any]:
    """Rank only claim-derived terms; never use passage text in a query."""
    all_terms = terms(claim)
    missing = all_terms - observed
    # Quote tokens and restrict query terms to letters/numbers/combining marks.
    # Normalization may introduce punctuation; filter again after normalization.
    ordered = sorted((t for t in all_terms if len(t) <= 48 and all(unicodedata.category(c)[0] in "LMN" for c in t)),
                     key=lambda t: (not any(c.isdecimal() for c in t), -len(t), t))
    gap = [t for t in ordered if t in missing]
    anchors = [t for t in ordered if t in observed]
    if has_evidence and gap:
        focus = gap[:4]
        context = anchors[:2]
        strategy = "missing_claim_terms"
        question = "Which original record addresses these missing claim terms in the same event or context: " + ", ".join(focus) + "?"
    else:
        focus = ordered[:6]
        context = []
        strategy = "neutral_continuation" if has_evidence else "neutral_initial"
        question = ("Which independent original record addresses the claim, including possible corrections and context?"
                    if has_evidence else "What original record establishes or challenges this claim?")
    def group(words):
        return "(" + " OR ".join('"' + t + '"' for t in words) + ")" if words else ""
    query = group(focus)
    if context:
        query += " AND " + group(context)
    return {"strategy": strategy, "question": question, "focus_terms": focus, "context_terms": context,
            "missing_terms": sorted(missing), "query": query}


class PassageIndex:
    """Shared local replay ranker; no upstream questions or labels."""
    def __init__(self, passages: list[str]):
        self.passages = passages
        self.field = FieldIndex([tokens(p) for p in passages])
        self.fingerprints = [fingerprint(p) for p in passages]

    def base_scores(self, claim_terms: set[str]) -> list[float]:
        return [self.field.score(claim_terms, i) for i in range(len(self.passages))]

    def select(self, claim_terms: set[str], observed: set[str], seen: set[str], *,
               has_evidence: bool, limit: int = MAX_SELECTED, adaptive: bool = True,
               base: list[float] | None = None) -> list[int]:
        base = self.base_scores(claim_terms) if base is None else base
        gaps = claim_terms - observed if has_evidence and adaptive else set()
        # Same underlying lexical retrieval in both arms, with fixed gap boost.
        scores = [s + GAP_WEIGHT * self.field.score(gaps, i) if gaps else s for i, s in enumerate(base)]
        selected = []
        known = set(seen)
        for i in sorted(range(len(scores)), key=lambda j: (-scores[j], j)):
            if scores[i] <= 0 or self.fingerprints[i] in known:
                continue
            known.add(self.fingerprints[i])
            selected.append(i)
            if len(selected) == limit:
                break
        return selected


def coverage_payload(claim_terms, observed):
    return {"matched_terms": sorted(observed), "missing_terms": sorted(claim_terms-observed),
            "matched": len(observed), "total": len(claim_terms)}


def _safe_metadata(item, key, limit):
    value = item.get(key)
    return value.strip()[:limit] if valid_text(value) else ""


async def discover(mode: str, claim: str, seeds: list[str], pool: list[str], *,
                   allow_external_search: bool = False, provider: Provider | None = None) -> dict:
    if mode not in {"plan", "local", "live"} or (mode == "live") != allow_external_search:
        raise ValueError("Live mode requires explicit external-search consent; offline modes prohibit it.")
    if not valid_text(claim) or len(claim) > 2000:
        raise ValueError("Provide valid claim text of at most 2,000 characters.")
    parts = decompose(claim)
    if len(seeds) > MAX_SEEDS or len(pool) > MAX_POOL:
        raise ValueError("At most 12 initial passages and 40 candidate passages.")
    if (mode == "local") != bool(pool):
        raise ValueError("Local mode requires a candidate pool; plan/live modes do not accept one.")
    if any(not valid_text(p) or not p.strip() or len(p) > 2000 for p in seeds+pool):
        raise ValueError("Passages must be nonempty, valid text of at most 2,000 characters.")
    provider = (provider or newsapi_provider) if mode == "live" else None
    index = PassageIndex(pool) if mode == "local" else None
    evidence = []
    by_digest = {}
    trace = []
    terminal = None
    prior_queries: dict[int, str] = {}

    def add(text, origin, item=None, query_id=None):
        digest = fingerprint(text)
        if digest in by_digest:
            return None
        item = item or {}
        record = {"id": f"E{len(evidence)+1}", "text": text, "normalized_sha256": digest,
                  "origin": origin, "query_id": query_id,
                  "url": clean_url(item.get("url")), "publisher": _safe_metadata(item, "publisher", 200),
                  "published_at": _safe_metadata(item, "published_at", 80),
                  "title": _safe_metadata(item, "title", 500)}
        evidence.append(record)
        by_digest[digest] = record
        return record["id"]

    for text in seeds:
        add(text, "submitted_seed")
    seed_texts = [r["text"] for r in evidence]
    initial = [covered(terms(part), seed_texts) for part in parts]
    # Round-robin by claim part so every part gets one search before follow-up.
    for round_number in range(1, (1 if mode == "plan" else MAX_ROUNDS)+1):
        for n, part in enumerate(parts, 1):
            claim_terms = terms(part)
            texts = [r["text"] for r in evidence]
            before = covered(claim_terms, texts)
            plan = focus_plan(part, before, has_evidence=bool(texts))
            entry = {"id": f"D{len(trace)+1}", "part_id": f"C{n}", "round": round_number, **plan,
                     "status": "planned_only", "before": coverage_payload(claim_terms, before),
                     "page": None,
                     "after": None, "evidence_ids": [], "returned_candidates": 0}
            trace.append(entry)
            if mode == "plan":
                entry["after"] = entry["before"]
                continue
            candidates = []
            if not claim_terms or (mode == "live" and not plan["query"]):
                entry["status"] = "no_searchable_terms"
            elif terminal:
                entry["status"] = "provider_skipped"
            elif index is not None:
                result = index.select(claim_terms, before, set(by_digest), has_evidence=bool(texts))
                candidates = [{"text": pool[i]} for i in result]
                entry["returned_candidates"] = len(result)
                entry["status"] = "completed" if result else "no_new_matches"
            else:
                try:
                    # Fixed NewsAPI provider; no arbitrary URLs or submitted evidence.
                    page = 2 if prior_queries.get(n) == plan["query"] else 1
                    entry["page"] = page
                    prior_queries[n] = plan["query"]
                    items = await asyncio.wait_for(provider(plan["query"], n, round_number, page, MAX_PROVIDER_RESULTS), timeout=QUERY_TIMEOUT)
                    if not isinstance(items, list):
                        raise ValueError("Invalid provider results")
                    entry["returned_candidates"] = min(len(items), MAX_PROVIDER_RESULTS)
                    valid = [item for item in items[:MAX_PROVIDER_RESULTS] if isinstance(item, dict)
                             and valid_text(item.get("text")) and item["text"].strip() and len(item["text"]) <= 2000]
                    if valid:
                        reranker = PassageIndex([item["text"] for item in valid])
                        chosen = reranker.select(claim_terms, before, set(by_digest), has_evidence=bool(texts))
                        candidates = [valid[i] for i in chosen]
                    entry["status"] = "completed" if candidates else "no_new_matches"
                except ProviderUnavailable:
                    terminal = entry["status"] = "provider_unavailable"
                except ProviderBlocked:
                    terminal = entry["status"] = "provider_blocked"
                except (TimeoutError, httpx.TimeoutException):
                    entry["status"] = "timed_out"
                except (httpx.HTTPError, ValueError, TypeError, KeyError, OSError):
                    entry["status"] = "provider_error"
            for item in candidates:
                evidence_id = add(item["text"], "local_candidate" if index is not None else "retrieved_snippet", item, entry["id"])
                if evidence_id:
                    entry["evidence_ids"].append(evidence_id)
            entry["after"] = coverage_payload(claim_terms, covered(claim_terms, [r["text"] for r in evidence]))

    findings = []
    for n, part in enumerate(parts, 1):
        claim_terms = terms(part)
        after = covered(claim_terms, [r["text"] for r in evidence])
        relations = [{"evidence_id": r["id"], **contextual_pair(part, r["text"])} for r in evidence]
        labels = {r["label"] for r in relations}
        state = ("conflicting_candidates" if {"support_candidate", "contradiction_candidate"} <= labels
                 else "support_candidates_only" if "support_candidate" in labels
                 else "contradiction_candidates_only" if "contradiction_candidate" in labels else "insufficient")
        findings.append({"id": f"C{n}", "text": part, "initial": coverage_payload(claim_terms, initial[n-1]),
                         "final": coverage_payload(claim_terms, after), "state": state, "relations": relations,
                         "next_question": focus_plan(part, after, has_evidence=bool(evidence))["question"]})
    return {"version": VERSION, "mode": mode, "claim": claim, "parts": findings, "evidence": evidence,
            "trace": trace, "stop_reason": terminal or ("plan_only" if mode == "plan" else "round_budget_completed"),
            "budget": {"max_rounds": MAX_ROUNDS, "max_searches": len(parts)*MAX_ROUNDS,
                       "max_new_per_search": MAX_SELECTED, "query_timeout_seconds": QUERY_TIMEOUT},
            "limitations": LIMITATIONS}
