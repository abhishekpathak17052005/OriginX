"""Evidence scope audit: exact reproducible cues, never a source truth score."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
import re
import unicodedata
from typing import Any

from app.services.contextual_reasoning import contextual_pair
from app.services.evidence_context import fingerprint, tokens
from app.services.investigation_agent import clean_url, decompose, valid_text
from app.services.investigation_semantic_review import scope_markers

VERSION = "evidence-quality-v1"
MAX_RECORDS = 12
MAX_ANCHORS = 8
MAX_CUES = 12
MAX_QUOTES = 4
MONTHS = {m.casefold(): i for i, m in enumerate(
    ("January","February","March","April","May","June","July","August","September","October","November","December"),1)}
MONTHS.update({m[:3]: i for m,i in list(MONTHS.items())})
_MONTH = "|".join(sorted(MONTHS,key=len,reverse=True))
DATE_RE = re.compile(r"(?<!\w)(?:(?P<iso>\d{4}-\d{2}-\d{2})|(?P<d>\d{1,2})\s+(?P<m>"+_MONTH+r")\s+(?P<y>\d{4})|(?P<m2>"+_MONTH+r")\s+(?P<d2>\d{1,2}),?\s+(?P<y2>\d{4}))(?!\w)",re.I)
AMBIG_DATE_RE = re.compile(r"(?<!\w)\d{1,2}[/-]\d{1,2}[/-]\d{2,4}(?!\w)")
RELATIVE_RE = re.compile(r"(?<!\w)(?:today|yesterday|tomorrow|last (?:week|month|year)|next (?:week|month|year)|this (?:week|month|year))(?!\w)",re.I)
QUOTE_RE = re.compile(r'“([^”\n]{1,500})”|"([^"\n]{1,500})"')
NUMBER_RE = re.compile(r"(?<![\w.,])(?P<num>[+\-−]?(?:\d{1,3}(?:,\d{3}){1,3}|\d{1,12})(?:\.\d{1,9})?)\s*(?P<unit>percentage points?|percent|%|kilomet(?:er|re)s?|km|met(?:er|re)s?|kilograms?|kg|grams?|hours?|minutes?|seconds?|crores?|lakhs?|millions?|billions?)?(?![\w.,]\d|\w)", re.I)
UNIT_ALIASES = {"percent":"%","percentage point":"percentage points","kilometer":"km","kilometers":"km","kilometre":"km","kilometres":"km",
                "meter":"metre","meters":"metre","metres":"metre","kilogram":"kg","kilograms":"kg","grams":"gram","hours":"hour",
                "minutes":"minute","seconds":"second","crores":"crore","lakhs":"lakh","millions":"million","billions":"billion"}
LIMITATIONS = [
    "This is a scope and excerpt audit, not a truth score, verified source rating, or independent corroboration.",
    "Entity anchors are user-selected literal word sequences; matching a name does not identify the same real-world entity. Aliases and coreference are not resolved.",
    "Explicit ISO and English day/month/year dates are compared as mentions only. Relative or ambiguous date strings need context; publication dates are unverified metadata, not event dates.",
    "Numeric cues compare literal values and bounded unit aliases; no inference about which event or quantity a number describes. The existing typed relation engine performs its separate bounded comparisons.",
    "Quote matching is case-sensitive exact substring; nearby wording and overlapping quotes are retrieval leads, not proof of a speaker, original recording, or misleading intent.",
    "Lexical gaps and marker cues can miss paraphrases, negation scope, sarcasm and translations. Local semantic review, if explicitly invoked separately, is only a frozen-model second opinion.",
    "Opposing passage-only rule candidates are not factual contradictions; direct reciprocal rule checks may still be wrong. Copies count once, different text does not prove independence.",
    "No external retrieval, model call, persistence, or automatic change to any existing claim verdict is performed.",
]


def cue(text: str, a: int, b: int, **extra: Any) -> dict:
    return {"start": a, "end": b, "text": text[a:b], **extra}


def _digits(text: str) -> str:
    return "".join(str(unicodedata.decimal(c)) if unicodedata.category(c)=="Nd" else c for c in text)


def absolute_dates(text: str) -> list[dict]:
    results = []
    for m in DATE_RE.finditer(text):
        value = None
        try:
            if m["iso"]:
                value = date.fromisoformat(_digits(m["iso"])).isoformat()
            else:
                value = date(int(_digits(m["y"] or m["y2"])),MONTHS[(m["m"] or m["m2"]).casefold()],
                             int(_digits(m["d"] or m["d2"]))).isoformat()
        except ValueError:
            pass
        results.append(cue(text,m.start(),m.end(),value=value,kind="absolute" if value else "invalid_date"))
    return results


def temporal_cues(text: str) -> list[dict]:
    dated = absolute_dates(text)
    for regex,kind in ((AMBIG_DATE_RE,"ambiguous_date"),(RELATIVE_RE,"relative_date")):
        for m in regex.finditer(text):
            if not any(m.start()<r["end"] and m.end()>r["start"] for r in dated):
                dated.append(cue(text,m.start(),m.end(),value=None,kind=kind))
    return sorted(dated,key=lambda r:r["start"])


def numeric_cues(text: str, dates: list[dict]) -> list[dict]:
    result=[]
    for m in NUMBER_RE.finditer(text):
        if any(m.start()<r["end"] and m.end()>r["start"] for r in dates):
            continue
        try:
            value=Decimal(_digits(m["num"]).replace(",","").replace("−","-"))
            unit=(m["unit"] or "").casefold()
            unit=UNIT_ALIASES.get(unit,unit)
            end=m.end() if unit else m.end("num")
            result.append(cue(text,m.start(),end,value=format(value.normalize(),"f") if value else "0",unit=unit))
        except (ValueError,ArithmeticError):
            continue
    return result


def word_spans(text: str) -> list[tuple[str,int,int]]:
    start=None
    result=[]
    for i,c in enumerate(text+" "):
        if unicodedata.category(c)[0] in "LMN":
            if start is None:
                start=i
        elif start is not None:
            result.append((unicodedata.normalize("NFKC",text[start:i]).casefold(),start,i))
            start=None
    return result


def mention(text: str, anchor: str) -> dict | None:
    words=word_spans(text)
    target=[t for t,_,_ in word_spans(anchor)]
    if not target:
        return None
    for i in range(len(words)-len(target)+1):
        if [t[0] for t in words[i:i+len(target)]]==target:
            return cue(text,words[i][1],words[i+len(target)-1][2])
    return None


def quotes(text: str) -> list[dict]:
    return [cue(text,m.start(1 if m[1] is not None else 2),m.end(1 if m[1] is not None else 2)) for m in QUOTE_RE.finditer(text)]


def verbatim_position(text: str, wording: str) -> int:
    """Avoid treating a fragment inside a longer word as quoted wording."""
    def word(c):
        return unicodedata.category(c)[0] in "LMN"
    if not wording.strip():
        return -1
    start=0
    while (i:=text.find(wording,start))>=0:
        end=i+len(wording)
        if not ((i and word(wording[0]) and word(text[i-1])) or
                (end<len(text) and word(wording[-1]) and word(text[end]))):
            return i
        start=i+1
    return -1


def quote_review(claim_quote: dict, passage: str, passage_quotes: list[dict]) -> dict:
    wording=claim_quote["text"]
    matches=[]
    # Choose a quoted occurrence over a plain echo; preserve original text and offsets.
    for q in passage_quotes:
        pos=verbatim_position(q["text"],wording)
        if pos>=0:
            a=q["start"]+pos
            matches.append(("verbatim_in_quoted_text",cue(passage,a,a+len(wording))))
    if not matches:
        pos=verbatim_position(passage,wording)
        if pos>=0:
            matches.append(("verbatim_in_passage",cue(passage,pos,pos+len(wording))))
    if not matches:
        target={t for t,_,_ in tokens(wording)}
        best=None
        for q in passage_quotes:
            words={t for t,_,_ in tokens(q["text"])}
            overlap=len(target & words)
            similarity=overlap/len(target | words) if target|words else 0
            if overlap>=2 and similarity>=.5 and (best is None or similarity>best[0]):
                best=(similarity,q)
        if best:
            matches.append(("similar_quote_review",best[1]))
    if not matches:
        return {"claim_quote":claim_quote,"status":"not_found","match":None,"context":None}
    status,match=matches[0]
    return {"claim_quote":claim_quote,"status":status,"match":match,
            "context":cue(passage,max(0,match["start"]-100),min(len(passage),match["end"]+100))}


def canonical_date(value: str) -> str:
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value) or not value.isascii():
        raise ValueError("Publication date must be YYYY-MM-DD.")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError("Publication date must be a valid calendar date.") from exc


def _bounded(text: str, max_length: int, *, required=False):
    if not valid_text(text) or len(text)>max_length or (required and not text.strip()):
        raise ValueError("Invalid or oversized evidence quality input.")
    return text


def review_quality(claim: str, records: list[dict], anchors: list[str]) -> dict:
    _bounded(claim,2000,required=True)
    parts=decompose(claim)
    if not 1<=len(records)<=MAX_RECORDS or len(anchors)>MAX_ANCHORS:
        raise ValueError("Supply 1–12 passages and at most eight entity anchors.")
    for anchor in anchors:
        _bounded(anchor,100,required=True)
        if not any(mention(p,anchor) for p in parts):
            raise ValueError("Each entity anchor must occur as a word sequence in a claim part.")
    if len({tuple(w[0] for w in word_spans(a)) for a in anchors})!=len(anchors):
        raise ValueError("Duplicate entity anchor.")
    registry=[]
    seen={}
    for i,r in enumerate(records,1):
        p=_bounded(r["passage"],2000,required=True)
        publisher=_bounded(r.get("publisher",""),200)
        url=_bounded(r.get("url",""),1800)
        published=r.get("published_on","")
        _bounded(published,10)
        if published:
            published=canonical_date(published)
        digest=fingerprint(p)
        observation={"record_number":i,"publisher":publisher,"url":clean_url(url) if url else None,
                     "published_on":published or None,"exact_text":p}
        if digest in seen:
            seen[digest]["observations"].append(observation)
            continue
        row={"id":f"E{len(registry)+1}","passage":p,"normalized_sha256":digest,"observations":[observation]}
        registry.append(row)
        seen[digest]=row
    findings=[]
    for part_id,part in enumerate(parts,1):
        claim_dates=temporal_cues(part)
        claim_nums=numeric_cues(part,claim_dates)
        claim_quotes=quotes(part)
        claim_terms={t for t,_,_ in tokens(part)}
        part_anchors=[a for a in anchors if mention(part,a)]
        part_rows=[]
        for r in registry:
            p=r["passage"]
            pd=temporal_cues(p)
            pn=numeric_cues(p,pd)
            pq=quotes(p)
            pterms={t for t,_,_ in tokens(p)}
            matched=claim_terms & pterms
            date_values={x["value"] for x in pd if x["value"]}
            dc=[]
            for c in claim_dates[:MAX_CUES]:
                if not c["value"]:
                    status="claim_date_unresolved"
                    matches=[]
                else:
                    matches=[x for x in pd if x["value"]==c["value"]][:MAX_CUES]
                    status="matching_date_mention" if matches else "different_date_mentions" if date_values else "no_absolute_date_mention"
                dc.append({"claim":c,"status":status,"matches":matches})
            nc=[]
            for c in claim_nums[:MAX_CUES]:
                pool=[x for x in pn if x["unit"]==c["unit"]]
                matches=[x for x in pool if x["value"]==c["value"]][:MAX_CUES]
                nc.append({"claim":c,"status":"matching_literal" if matches else "different_comparable_literals" if pool else "no_comparable_literal",
                           "matches":matches,"other_literals":[x for x in pool if x["value"]!=c["value"]][:MAX_CUES]})
            entity=[{"anchor":a,"claim_span":mention(part,a),"match":mention(p,a)} for a in part_anchors]
            # Publication metadata comparison only against explicit claim mentions, never inferred event timing.
            pub=[]
            for obs in r["observations"]:
                if obs["published_on"]:
                    pub.append({"record_number":obs["record_number"],"published_on":obs["published_on"],
                                "relative_to_claim_dates":[{"claim_date":c["value"],"order":"before" if obs["published_on"]<c["value"] else "after" if obs["published_on"]>c["value"] else "same"}
                                  for c in claim_dates[:MAX_CUES] if c["value"]]})
            part_rows.append({"evidence_id":r["id"],"lexical":{"matched":sorted(matched),"missing":sorted(claim_terms-matched)},
                              "entities":entity,"dates":dc,"passage_dates":pd[:MAX_CUES],"publication_dates":pub,
                              "numbers":nc,"passage_numbers":pn[:MAX_CUES],
                              "quotes":[quote_review(q,p,pq) for q in claim_quotes[:MAX_QUOTES]],
                              "passage_quote_count":len(pq),"scope_markers":scope_markers(part,p),
                              "cue_counts":{"dates":len(pd),"numbers":len(pn),"claim_dates":len(claim_dates),"claim_numbers":len(claim_nums),"claim_quotes":len(claim_quotes)},
                              "relation":contextual_pair(part,p)})
        # Cross-check only opposing directional candidates about the same claim.
        supports=[x["evidence_id"] for x in part_rows if x["relation"]["label"]=="support_candidate"]
        challenges=[x["evidence_id"] for x in part_rows if x["relation"]["label"]=="contradiction_candidate"]
        lookup={r["id"]:r["passage"] for r in registry}
        opposing=[]
        for a in supports:
            for b in challenges:
                ab=contextual_pair(lookup[a],lookup[b])
                ba=contextual_pair(lookup[b],lookup[a])
                opposing.append({"support_id":a,"challenge_id":b,
                                 "direct_reciprocal_conflict":ab["label"]==ba["label"]=="contradiction_candidate",
                                 "forward_rule":ab["rule"],"reverse_rule":ba["rule"]})
        findings.append({"id":f"C{part_id}","claim":part,"rows":part_rows,"opposing_candidates":opposing})
    return {"version":VERSION,"claim":claim,"records":registry,"parts":findings,
            "input_records":len(records),"unique_passages":len(registry),"limitations":LIMITATIONS}
