"""Bounded, stateless investigation orchestration over contextual passage rules."""
import asyncio
import hashlib
import json
import re
import unicodedata
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.config import settings
from app.services.contextual_reasoning import contextual_pair
from app.services.news_verification import _NEWSAPI_ENDPOINT

MAX_PARTS = 4
MAX_RESULTS = 2
MAX_FOLLOWUP_CANDIDATES = 4
MAX_QUERY = 500
QUERY_TIMEOUT = 6
MAX_PROVIDER_BYTES = 256 * 1024
MAX_PASSAGES = 28  # 12 submitted + 4 claims x 2 rounds x 2 snippets
DEMO_CLAIM = (
    "The road will be closed for 2 hours tomorrow for maintenance.; "
    "The duration of the training is 150 minutes.; "
    "Library doors will be closed for 24 hours tomorrow for maintenance."
)
LIMITATIONS = [
    "This is a bounded rule-based investigator, not a calibrated probability, autonomous fact checker, or factual verdict.",
    "Decomposition uses explicit semicolons or line breaks; it does not resolve conjunctions, pronouns, context, or implicit assumptions. Review each part.",
    "Candidate relations describe wording only. Confirm event identity, absolute dates, full source context and authenticity manually.",
    "Exact normalized copies share an evidence ID; publisher labels and URL hosts are self-reported hints, not proof of independent reporting.",
    "When the first search supplies no aligned evidence, the live agent continues the neutral ranking; otherwise it prioritizes novel passages from bounded follow-up candidates.",
    "Live retrieval searches English NewsAPI snippets only, not full articles. Ranking and query wording may miss important evidence. No results never means a claim is false.",
    "Only explicitly authorized live mode sends claim queries externally. Submitted passages are never sent; this endpoint has no storage or model inference.",
]
Provider = Callable[[str, int, int, int, int], Awaitable[list[dict[str, Any]]]]


class ProviderUnavailable(Exception):
    pass


class ProviderBlocked(Exception):
    """Provider rejected credentials or quota; do not retry for this investigation."""


def valid_text(value: Any) -> bool:
    """Reject invalid Unicode scalars and embedded NUL before hashing/JSON encoding."""
    if not isinstance(value, str) or "\x00" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeError:
        return False
    return True


def decompose(claim: str) -> list[str]:
    if not valid_text(claim):
        raise ValueError("Claim contains invalid text encoding.")
    # Do not split on 'and', periods (decimal/abbreviation), or commas.
    parts = [p.strip() for p in re.split(r"[;\n]+", claim) if p.strip()]
    if not parts or len(parts) > MAX_PARTS:
        raise ValueError("Provide 1–4 nonempty claim parts separated by semicolons or newlines.")
    return parts


def clean_url(value: Any) -> str | None:
    """Keep safe HTTP(S) metadata only. No URL from a result is fetched."""
    if not valid_text(value) or len(value) > 1800 or any(c.isspace() or ord(c) < 32 for c in value):
        return None
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or "\\" in value:
            return None
        if parsed.port not in {None, 80, 443}:
            return None
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, parsed.query, ""))
    except ValueError:
        return None


def _string(value: Any, limit: int) -> str:
    return value.strip()[:limit] if valid_text(value) else ""


def _fingerprint(text: str) -> str:
    normalized = " ".join(unicodedata.normalize("NFKC", text).casefold().split())
    return hashlib.sha256(normalized.encode()).hexdigest()


def _query(part: str, state: str | None) -> tuple[str, bool]:
    # Remove quotes/operator punctuation to keep user text from changing the query structure.
    words = " ".join(re.findall(r"[^\W_]+", part, re.UNICODE))
    # NewsAPI accepts up to 500 characters; reserve space for balanced follow-up terms.
    if not words:
        return "", False
    suffix = {
        "support_candidates_only": ' AND (correction OR "fact check" OR denial)',
        "contradiction_candidates_only": ' AND (original OR statement OR report)',
        "conflicting_candidates": ' AND (official OR correction OR records)',
        "insufficient": ' AND (notice OR records OR evidence)',
    }.get(state, "")
    phrase = words[:MAX_QUERY - len(suffix) - 4].rstrip()
    return (f"({phrase}){suffix}" if suffix else phrase), len(phrase) < len(words)


async def newsapi_provider(query: str, _part: int, _round: int, page: int = 1, limit: int = MAX_RESULTS) -> list[dict[str, Any]]:
    if page not in {1, 2} or limit not in {MAX_RESULTS, MAX_FOLLOWUP_CANDIDATES} or (page == 2 and limit != MAX_RESULTS):
        raise ValueError("Invalid bounded retrieval plan.")
    if not settings.NEWSAPI_KEY:
        raise ProviderUnavailable
    # Fixed HTTPS host; no redirects, no environment proxy, bounded bytes and results.
    async with httpx.AsyncClient(timeout=QUERY_TIMEOUT, follow_redirects=False, trust_env=False) as client:
        async with client.stream(
            "GET", _NEWSAPI_ENDPOINT,
            params={"q": query, "language": "en", "sortBy": "relevancy", "pageSize": limit, "page": page},
            headers={"X-Api-Key": settings.NEWSAPI_KEY, "Accept": "application/json", "Accept-Encoding": "identity"},
        ) as response:
            if response.status_code in {401, 403, 429}:
                raise ProviderBlocked
            response.raise_for_status()
            raw = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=8192):
                raw.extend(chunk)
                if len(raw) > MAX_PROVIDER_BYTES:
                    raise ValueError("Provider response exceeds limit")
    payload = json.loads(raw)
    if not isinstance(payload, dict) or payload.get("status") != "ok" or not isinstance(payload.get("articles"), list):
        raise ValueError("Invalid provider response")
    results = []
    for item in payload["articles"][:limit]:
        if not isinstance(item, dict):
            continue
        description = _string(item.get("description"), 2001)
        raw_title = _string(item.get("title"), 2001)
        title = raw_title[:500]
        # Do not truncate a passage into a new claim; skip incomplete oversized text.
        passage = description or raw_title
        if not passage or len(passage) > 2000 or passage == "[Removed]":
            continue
        source = item.get("source")
        results.append({
            "text": passage, "publisher": _string(source.get("name"), 200) if isinstance(source, dict) else "",
            "title": title, "url": clean_url(item.get("url")), "published_at": _string(item.get("publishedAt"), 80),
            "field": "description" if description else "title",
        })
    return results


async def demo_provider(_query: str, part: int, round_number: int, _page: int, _limit: int) -> list[dict[str, Any]]:
    fixtures = {
        (1, 1): [
            ("Fictional transit bulletin", "The road will be closed for 2 hours tomorrow for maintenance."),
            ("Fictional copied bulletin", "The road will be closed for 2 hours tomorrow for maintenance."),
        ],
        (1, 2): [("Fictional revised notice", "The road will be closed for 3 hours tomorrow for maintenance.")],
        (2, 1): [("Fictional training schedule", "The training lasts 2 hours and 30 minutes.")],
    }
    return [
        {"publisher": publisher, "text": text, "field": "fixture", "url": None, "title": "", "published_at": ""}
        for publisher, text in fixtures.get((part, round_number), [])
    ]


def _summarize(part: str, evidence: list[dict]) -> dict:
    rows = [{"evidence_id": e["id"], **contextual_pair(part, e["text"])} for e in evidence]
    support = [row["evidence_id"] for row in rows if row["label"] == "support_candidate"]
    challenge = [row["evidence_id"] for row in rows if row["label"] == "contradiction_candidate"]
    if support and challenge:
        state, gap = "conflicting_candidates", "Resolve competing statements against original dated records."
    elif support:
        state, gap = "support_candidates_only", "Seek corrections, opposing accounts and original dated records."
    elif challenge:
        state, gap = "contradiction_candidates_only", "Seek the original statement and potentially supporting records."
    else:
        state, gap = "insufficient", "Find a complete, scope-matched statement and its original source."
    return {"state": state, "gap": gap, "support_ids": support, "contradiction_ids": challenge,
            "insufficient_count": sum(row["label"] == "insufficient" for row in rows), "relations": rows}


async def investigate(mode: str, claim: str = "", passages: list[str] | None = None,
                      provider: Provider | None = None, *, replay_legacy: bool = False) -> dict:
    if replay_legacy and (mode != "live" or provider is None):
        raise ValueError("Legacy policy is restricted to an injected research provider.")
    if mode == "demo":
        claim = DEMO_CLAIM
        provider = demo_provider
    elif mode == "live":
        provider = provider or newsapi_provider
    else:
        provider = None
    parts = decompose(claim)
    if any(not valid_text(p) or not p.strip() or len(p) > 2000 for p in passages or []):
        raise ValueError("Passages must be valid nonempty text of at most 2,000 characters.")
    evidence: list[dict] = []
    seen: dict[str, dict] = {}
    trace: list[dict] = []

    def add(item: dict, origin: str, query_id: str | None) -> str | None:
        passage = item.get("text")
        if not valid_text(passage) or not passage.strip() or len(passage) > 2000:
            return None
        passage = passage.strip()
        digest = _fingerprint(passage)
        observation = {
            "query_id": query_id, "publisher": _string(item.get("publisher"), 200) or None,
            "title": _string(item.get("title"), 500) or None,
            "url": clean_url(item.get("url")),
            "published_at": _string(item.get("published_at"), 80) or None,
            "field": item.get("field") if isinstance(item.get("field"), str) and item["field"] in {"submitted", "fixture", "description", "title"} else "unknown",
            "origin": origin, "exact_text": passage,
        }
        if digest in seen:
            entry = seen[digest]
            if observation not in entry["observations"]:
                entry["observations"].append(observation)
            return entry["id"]
        if len(evidence) >= MAX_PASSAGES:
            return None
        entry = {"id": f"E{len(evidence) + 1}", "text": passage, "normalized_sha256": digest, "observations": [observation]}
        seen[digest] = entry
        evidence.append(entry)
        return entry["id"]

    for i, passage in enumerate(passages or [], 1):
        add({"text": passage, "publisher": f"Submitted passage {i}", "field": "submitted"}, "submitted", None)

    blocked = False
    unavailable = False
    initial_status: dict[int, str] = {}
    for round_number in (1, 2):
        # Snapshot the coverage at the end of the previous round before planning.
        summaries = [_summarize(part, evidence) for part in parts]
        for index, part in enumerate(parts, 1):
            state = summaries[index - 1]["state"]
            # Generic follow-up suffixes often repeat initial results. When the
            # initial search returned usable snippets but none align, continue
            # the neutral ranking instead of repeatedly querying its first page.
            strategy = "neutral_initial" if round_number == 1 else "adaptive_followup"
            page, limit = 1, MAX_RESULTS
            if round_number == 2 and mode == "live" and not replay_legacy:
                if state == "insufficient" and initial_status.get(index) == "completed":
                    strategy, page = "neutral_continuation", 2
                else:
                    limit = MAX_FOLLOWUP_CANDIDATES
            query, truncated = _query(part, state if strategy == "adaptive_followup" else None)
            entry = {
                "id": f"Q{len(trace) + 1}", "round": round_number, "part_id": f"C{index}",
                "purpose": "Initial neutral search" if round_number == 1 else summaries[index - 1]["gap"],
                "query": query, "query_truncated": truncated, "status": "planned_only",
                "strategy": strategy, "page": page, "candidate_limit": limit,
                "evidence_ids": [], "returned": 0, "new_passages": 0, "selected_observations": 0,
            }
            trace.append(entry)
            if provider is None:
                continue
            if unavailable or blocked:
                entry["status"] = "provider_unavailable" if unavailable else "provider_blocked_skipped"
                continue
            if not query:
                entry["status"] = "invalid_query"
                continue
            try:
                items = await asyncio.wait_for(provider(query, index, round_number, page, limit), timeout=QUERY_TIMEOUT)
                if not isinstance(items, list):
                    raise ValueError("Invalid result shape")
                entry["returned"] = min(len(items), limit)
                candidates = [item for item in items[:limit] if isinstance(item, dict)
                              and valid_text(item.get("text")) and item["text"].strip()
                              and len(item["text"]) <= 2000]
                if round_number == 2 and mode == "live" and not replay_legacy:
                    # Prefer distinct unseen passages, preserving provider order
                    # within each group. Only fill spare slots with repeats.
                    known = set(seen)
                    fresh, repeat = [], []
                    for item in candidates:
                        key = _fingerprint(item["text"])
                        if key in known:
                            repeat.append(item)
                        else:
                            fresh.append(item)
                            known.add(key)
                    candidates = fresh + repeat
                before = len(evidence)
                for item in candidates[:MAX_RESULTS]:
                    evidence_id = add(item, "fictional" if mode == "demo" else "retrieved_snippet", entry["id"])
                    if evidence_id:
                        entry["selected_observations"] += 1
                        if evidence_id not in entry["evidence_ids"]:
                            entry["evidence_ids"].append(evidence_id)
                entry["new_passages"] = len(evidence) - before
                entry["status"] = "completed" if entry["evidence_ids"] else "no_usable_results"
                if round_number == 1:
                    initial_status[index] = entry["status"]
            except ProviderBlocked:
                blocked = True
                entry["status"] = "provider_blocked"
            except ProviderUnavailable:
                unavailable = True
                entry["status"] = "provider_unavailable"
            except (TimeoutError, httpx.TimeoutException):
                entry["status"] = "timed_out"
            except (httpx.HTTPError, ValueError, TypeError, KeyError, OSError):
                entry["status"] = "provider_error"
    findings = [{"id": f"C{i}", "text": part, **_summarize(part, evidence)} for i, part in enumerate(parts, 1)]
    return {
        "version": "investigation-agent-v1" if replay_legacy else "investigation-agent-v2", "mode": mode, "claim": claim,
        "provider": {"demo": "fictional_fixture", "submitted": "none", "live": "newsapi"}[mode],
        "parts": findings, "evidence": evidence, "trace": trace,
        "coverage": {"parts": len(parts), "unique_passages": len(evidence),
                     "observations": sum(len(e["observations"]) for e in evidence),
                     "queries_attempted": sum(q["status"] in {"completed", "no_usable_results", "timed_out", "provider_error", "provider_blocked"} for q in trace),
                     "conflicting_parts": sum(p["state"] == "conflicting_candidates" for p in findings),
                     "insufficient_parts": sum(p["state"] == "insufficient" for p in findings)},
        "budget": {"max_parts": MAX_PARTS, "rounds": 2, "max_queries": MAX_PARTS * 2,
                   "max_results_per_query": MAX_RESULTS, "max_followup_candidates": MAX_FOLLOWUP_CANDIDATES, "query_timeout_seconds": QUERY_TIMEOUT, "max_unique_passages": MAX_PASSAGES},
        "stop_reason": "external_search_not_requested" if mode == "submitted" else "provider_unconfigured" if unavailable else "provider_rejected_or_quota" if blocked else "two_round_budget_completed",
        "limitations": LIMITATIONS,
    }
