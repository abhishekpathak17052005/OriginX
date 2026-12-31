"""Source trails with bounded evidence snapshots and conservative dependencies.

Never infers an original author, actual causal spread, truth or independence.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.services.claim_dna import normalize, tokens
from app.services.evidence_graph import citation_url
from app.services.contextual_reasoning import contextual_pair, VERSION as REASONING_VERSION

VERSION = "source-provenance-v2"
MAX_DOCUMENTS = 12
MAX_BODY = 25_000
MAX_PASSAGES = 5
MAX_EXCERPT = 280
LIMITATIONS = [
    "Contextual reasoning uses limited typed measurement and multilingual closure grammars. It is not general translation or a truth verdict.",
    "Document roles, publisher names, dates and canonical metadata are declared or page-reported, not independently authenticated.",
    "Earliest means earliest possible in the dated records supplied here; undated or missing records may precede it. No true origin or transmission order is proven.",
    "A hyperlink or submitted reference documents a reference candidate, not who copied whom or verified source ownership.",
    "Possible dependency groups use exact URL, reported publisher, exact normalized text or strong five-word shingle overlap. Singleton groups are not verified independent.",
    "SHA-256 fingerprints identify observed bytes/text, not authenticity, publisher identity, temporal existence or completeness. HTML extraction excludes scripts and non-article/main blocks.",
    "Passages are bounded slices of the submitted or extracted text, not whole-source entailment. Candidate directions do not change credibility scores.",
]


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_reference(value: str | None) -> str | None:
    url = citation_url(value)
    if not url:
        return None
    p = urlsplit(url)
    # Preserve protocol and exact hostname: a shared host name does not prove identity.
    query = urlencode(sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                             if not k.casefold().startswith("utm_") and k.casefold() not in {"fbclid", "gclid"}))
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path or "/", query, ""))


def publication(value: str | None) -> dict:
    raw = (value or "").strip()[:100]
    result = {"raw": raw or None, "precision": "unknown", "start": None, "end": None}
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            # No timezone supplied; include every possible local calendar date in
            # the UTC offsets -12 to +14, rather than forcing midnight UTC.
            day = datetime.fromisoformat(raw).replace(tzinfo=timezone.utc)
            start = day - timedelta(hours=14)
            end = day + timedelta(days=1, hours=12)
            result.update(precision="date", start=start.isoformat(), end=end.isoformat())
        elif raw:
            stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if stamp.tzinfo is not None:
                instant = stamp.astimezone(timezone.utc)
                result.update(precision="timestamp", start=instant.isoformat(), end=instant.isoformat())
    except (ValueError, OverflowError):
        pass
    return result


def _shingles(body: str) -> set[tuple[str, ...]]:
    # Token sequence (not a set of words): avoid treating reordered text as copied.
    words = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in normalize(body)).split()
    return {tuple(words[i:i+5]) for i in range(max(0, len(words)-4))}


def _passages(claim: str, body: str) -> tuple[list[dict], int]:
    spans = []
    terms = tokens(claim)
    start = 0
    for end in [m.start() for m in re.finditer(r"(?<=[.!?।])\s+|\n+", body)] + [len(body)]:
        # Newline separator and punctuation boundaries retain the exact text offsets.
        segment = body[start:end]
        left = len(segment) - len(segment.lstrip())
        right = len(segment.rstrip())
        if right > left:
            begin, finish = start + left, start + right
            text = body[begin:finish]
            complete = len(text) <= MAX_EXCERPT and text.endswith((".", "!", "?", "।"))
            excerpt = text[:MAX_EXCERPT]
            reason = contextual_pair(claim, text) if complete else {"label": "insufficient", "rule": "bounded_or_incomplete_passage", "explanation": "The displayed passage is incomplete or exceeds the bounded excerpt size.", "reporting": "unattributed", "quantity_comparison": None}
            shared = terms & tokens(text)
            spans.append({"start": begin, "end": begin+len(excerpt), "passage_end": finish,
                          "excerpt": excerpt, "excerpt_sha256": sha(excerpt), "complete_passage": complete,
                          "shared_terms": len(shared), "reasoning": reason})
        start = end
        while start < len(body) and body[start].isspace():
            start += 1
    spans.sort(key=lambda r: (r["reasoning"]["label"] != "insufficient", r["shared_terms"], -r["start"]), reverse=True)
    return spans[:MAX_PASSAGES], len(spans)


def build_provenance(claim: str, documents: list[dict], *, mode: str, failures: list[dict] | None = None) -> dict:
    if not claim.strip() or len(claim) > 2000 or len(documents) > MAX_DOCUMENTS:
        raise ValueError("Provide one claim and at most 12 documents within the text limits.")
    records = []
    by_url = defaultdict(list)
    normalized_hash = {}
    shingles = {}
    seen_ids = set()
    duplicates = 0
    for doc in documents:
        body = doc["body"]
        if not body.strip() or len(body) > MAX_BODY:
            raise ValueError("Each document must contain 1–25,000 characters of text.")
        url = canonical_reference(doc.get("url"))
        pub = publication(doc.get("published_at"))
        body_hash = sha(body)
        # Deduplicate identical snapshot observations while preserving revisions.
        identity = "doc:" + sha(json.dumps([url, body_hash, pub["raw"], doc.get("publisher") or "", doc.get("title") or "", doc.get("role") or "unknown", doc.get("modified_at"), doc.get("author"), doc.get("declared_canonical"), doc.get("raw_sha256"), sorted(doc.get("links") or [])], ensure_ascii=False, separators=(",", ":")))[:24]
        if identity in seen_ids:
            duplicates += 1
            continue
        seen_ids.add(identity)
        passages, passage_total = _passages(claim, body)
        normalized_hash[identity] = sha(normalize(body))
        shingles[identity] = _shingles(body)
        if url:
            by_url[url].append(identity)
        records.append({
            "id": identity, "url": None if mode == "synthetic" else citation_url(doc.get("url")),
            "reference_key": url, "title": doc.get("title") or "Untitled document",
            "publisher": doc.get("publisher") or None, "author": doc.get("author") or None,
            "declared_role": doc.get("role") or "unknown", "publication": pub,
            "modified_at_raw": doc.get("modified_at") or None,
            "declared_canonical": None if mode == "synthetic" else citation_url(doc.get("declared_canonical")),
            "acquisition": doc.get("acquisition", "synthetic" if mode == "synthetic" else "submitted"),
            "extraction": doc.get("extraction", "submitted_text"),
            "retrieved_at": doc.get("retrieved_at"), "raw_sha256": doc.get("raw_sha256"),
            "raw_bytes": doc.get("raw_bytes"), "body_sha256": body_hash,
            "normalized_body_sha256": normalized_hash[identity],
            "body_characters": len(body), "passages": passages, "passages_total": passage_total,
            "references": doc.get("links") or [],
        })
    parent = {r["id"]: r["id"] for r in records}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        parent[root(b)] = root(a)

    dependencies = []
    for i, a in enumerate(records):
        for b in records[i+1:]:
            reasons = []
            aid, bid = a["id"], b["id"]
            if a["reference_key"] and a["reference_key"] == b["reference_key"]:
                reasons.append("same_normalized_url")
            if a["publisher"] and b["publisher"] and normalize(a["publisher"]) == normalize(b["publisher"]) and normalize(a["publisher"]) not in {"unknown", "unknown publisher"}:
                reasons.append("same_reported_publisher")
            if normalized_hash[aid] == normalized_hash[bid]:
                reasons.append("identical_normalized_text")
            x, y = shingles[aid], shingles[bid]
            score = len(x & y)/len(x | y) if x and y and min(len(x), len(y)) >= 15 else None
            if score is not None and score >= .80:
                reasons.append("strong_shingle_overlap")
            if reasons:
                union(aid, bid)
                dependencies.append({"a": aid, "b": bid, "reasons": reasons, "shingle_jaccard": round(score, 4) if score is not None else None})

    reference_edges = []
    unresolved_refs = []
    for record in records:
        unique = set()
        for raw in record.pop("references"):
            ref = canonical_reference(raw)
            if not ref or ref in unique or ref == record["reference_key"]:
                continue
            unique.add(ref)
            matches = by_url.get(ref, [])
            basis = "observed_hyperlink" if record["acquisition"] == "approved_fetch" else "declared_reference"
            # More than one observed revision matches the URL: don't pick a revision.
            if len(matches) == 1:
                reference_edges.append({"source": record["id"], "target": matches[0], "basis": basis})
            else:
                unresolved_refs.append({"source": record["id"], "url": None if mode == "synthetic" else ref,
                                        "reason": "ambiguous_revision" if matches else "document_not_in_collection",
                                        "basis": basis})
    groups = defaultdict(list)
    for r in records:
        groups[root(r["id"])].append(r["id"])
    group_rows = []
    for members in groups.values():
        group_rows.append({"id": "group:" + sha("|".join(sorted(members)))[:20], "members": members,
                           "status": "possible_shared_provenance" if len(members) > 1 else "independence_not_verified"})

    dated = [r for r in records if r["publication"]["start"] is not None]
    # Compare datetimes, not strings (fractional seconds and offsets).
    if dated:
        first_end = min(datetime.fromisoformat(r["publication"]["end"]) for r in dated)
        earliest = [r["id"] for r in dated if datetime.fromisoformat(r["publication"]["start"]) <= first_end]
    else:
        earliest = []
    cited = Counter(edge["target"] for edge in reference_edges)
    primary_leads = [r["id"] for r in records if r["declared_role"] == "primary" or cited[r["id"]] > 0]
    for r in records:
        r.pop("reference_key")
    counts = Counter(p["reasoning"]["label"] for r in records for p in r["passages"])
    return {"version": VERSION, "reasoning_version": REASONING_VERSION, "mode": mode, "claim": claim, "documents": records,
            "reference_edges": reference_edges, "unresolved_references": unresolved_refs,
            "dependency_edges": dependencies, "groups": group_rows, "earliest_candidates": earliest,
            "primary_review_leads": primary_leads, "failures": failures or [],
            "coverage": {"documents": len(records), "duplicate_observations": duplicates,
                         "dated_documents": len(dated), "unknown_dates": len(records)-len(dated),
                         "possible_groups": sum(len(g["members"])>1 for g in group_rows),
                         "passages_returned": sum(counts.values()), "passages_total": sum(r["passages_total"] for r in records),
                         "support_candidates": counts["support_candidate"], "contradiction_candidates": counts["contradiction_candidate"],
                         "insufficient_passages": counts["insufficient"]},
            "limitations": LIMITATIONS}


def synthetic_provenance() -> dict:
    primary_url = "https://metro.example.invalid/notice"
    first = "Metro service will be suspended for 2 hours tomorrow for maintenance. The fictional maintenance team will inspect the electrical equipment before reopening the route to passengers."
    copy = "Metro service will be suspended for 2 hours tomorrow for maintenance. The fictional maintenance team will inspect the electrical equipment before reopening the route to passengers."
    return build_provenance("Metro service will be suspended for 24 hours tomorrow for maintenance.", [
        {"url": primary_url, "title": "Fictional maintenance notice", "body": first, "publisher": "Demo transit authority", "role": "primary", "published_at": "2026-06-12T02:30:00Z"},
        {"url": "https://citywire.example.invalid/reprint", "title": "Fictional reprint", "body": copy, "publisher": "Demo City Wire", "role": "secondary", "published_at": "2026-06-12T03:30:00Z", "links": [primary_url]},
        {"url": "https://community.example.invalid/story", "title": "Fictional changed duration", "body": "Metro service will be suspended for 24 hours tomorrow for maintenance. A local bulletin repeated the notice without checking the duration.", "publisher": "Demo Community Bulletin", "role": "secondary", "published_at": "2026-06-12", "links": [primary_url, "https://unknown.example.invalid/story"]},
        {"url": "https://other.example.invalid/post", "title": "Fictional undated observation", "body": "Metro service may be suspended for 24 hours tomorrow for maintenance.", "publisher": "Demo Reader", "role": "unknown"},
    ], mode="synthetic")
