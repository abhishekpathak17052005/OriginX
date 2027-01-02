"""Question-aware passage triage, never question-as-evidence or fact verification."""
from collections import Counter
from dataclasses import dataclass
import hashlib
import math
import unicodedata
from typing import Any

from app.services.contextual_reasoning import contextual_pair
from app.services.investigation_agent import decompose, valid_text

VERSION = "evidence-context-v1"
QUESTION_WEIGHT = 0.75
MAX_RECORDS = 12
STOP = set("a an and are as at be been being but by can could did do does for from had has have he her his how i in is it its me my of on or our she so than that the their them then there these they this those to was we were what when where which who will with would you your".split())
LIMITATIONS = [
    "Ranks measure lexical retrieval relevance within the submitted collection, not truth, confidence, or completeness.",
    "Optional investigative questions are unverified metadata. They affect ranking only; all relation candidates use the original passage alone.",
    "Question-only matches may simply repeat the claim or contain a leading assumption. Review the underlying answer and original document.",
    "Token matching supports Unicode letters, marks and numbers; English stopwords only. No translation, stemming or semantic equivalence.",
    "Offsets count Unicode code points, zero-based and end-exclusive, in the exact original field. At most 12 matched spans per field are shown.",
    "Matching normalized passages share a fingerprint; separate records or questions do not prove independent corroboration.",
    "No external retrieval, model inference, source authenticity check or persistence is performed by this service.",
]


def tokens(text: str) -> list[tuple[str, int, int]]:
    """Preserve raw character offsets, including Indic combining marks."""
    out = []
    start = None
    for i, char in enumerate(text + " "):
        if unicodedata.category(char)[0] in "LMN":
            if start is None:
                start = i
        elif start is not None:
            term = unicodedata.normalize("NFKC", text[start:i]).casefold()
            if term not in STOP:
                out.append((term, start, i))
            start = None
    return out


def fingerprint(text: str) -> str:
    return hashlib.sha256(" ".join(unicodedata.normalize("NFKC", text).casefold().split()).encode()).hexdigest()


@dataclass
class FieldIndex:
    rows: list[list[tuple[str, int, int]]]

    def __post_init__(self):
        self.counts = [Counter(t[0] for t in row) for row in self.rows]
        self.df = Counter(term for row in self.counts for term in row)
        self.avg = sum(map(len, self.rows)) / max(1, len(self.rows)) or 1

    def score(self, terms: set[str], i: int) -> float:
        # Standard positive BM25 IDF; k1=1.2, b=.75; no parameter tuning on pilot.
        counts = self.counts[i]
        norm = 1.2 * (0.25 + 0.75 * len(self.rows[i]) / self.avg)
        return sum(
            math.log1p((len(self.rows) - self.df[t] + 0.5) / (self.df[t] + 0.5))
            * counts[t] * 2.2 / (counts[t] + norm)
            for t in sorted(terms & counts.keys())
        )


class EvidenceIndex:
    def __init__(self, records: list[dict[str, str]]):
        self.records = records
        self.answer = FieldIndex([tokens(r["passage"]) for r in records])
        self.question = FieldIndex([tokens(r.get("question", "")) for r in records])

    def score(self, claim: str) -> tuple[set[str], list[float], list[float]]:
        terms = {t[0] for t in tokens(claim)}
        return terms, [self.answer.score(terms, i) for i in range(len(self.records))], [
            self.question.score(terms, i) for i in range(len(self.records))
        ]


def ranks(scores: list[float]) -> dict[int, int]:
    """Only positive matches are ranked. Equal scores use input order."""
    return {i: n for n, i in enumerate(sorted((i for i, s in enumerate(scores) if s > 0),
                                               key=lambda i: (-scores[i], i)), 1)}


def combined_scores(answer: list[float], question: list[float]) -> list[float]:
    return [a + QUESTION_WEIGHT * q for a, q in zip(answer, question)]


def spans(text: str, row: list[tuple[str, int, int]], terms: set[str]) -> list[dict]:
    return [{"start": a, "end": b, "text": text[a:b]} for t, a, b in row if t in terms][:12]


def review_context(claim: str, records: list[dict[str, str]]) -> dict[str, Any]:
    if not valid_text(claim) or len(claim) > 2000:
        raise ValueError("Provide valid claim text of at most 2,000 characters.")
    parts = decompose(claim)
    if not 1 <= len(records) <= MAX_RECORDS:
        raise ValueError("Provide 1–12 evidence records.")
    for record in records:
        p, q = record.get("passage"), record.get("question", "")
        if not valid_text(p) or not p.strip() or len(p) > 2000 or not valid_text(q) or len(q) > 500:
            raise ValueError("Each passage must be nonempty (max 2,000 characters); optional questions max 500.")
    index = EvidenceIndex(records)
    registry = [{"id": f"E{i+1}", "passage": r["passage"], "question": r.get("question", ""),
                 "normalized_sha256": fingerprint(r["passage"])} for i, r in enumerate(records)]
    reviewed = []
    for part in parts:
        terms, answer, question = index.score(part)
        base = ranks(answer)
        context = ranks(combined_scores(answer, question))
        rows = []
        for i, r in enumerate(registry):
            a_terms = terms & index.answer.counts[i].keys()
            q_terms = terms & index.question.counts[i].keys()
            status = "answer_and_question" if a_terms and q_terms else "answer_only" if a_terms else "question_only" if q_terms else "no_lexical_match"
            rows.append({
                "evidence_id": r["id"], "answer_rank": base.get(i), "context_rank": context.get(i),
                "match_status": status, "answer_score": round(answer[i], 6), "question_score": round(question[i], 6),
                "answer_terms": sorted(a_terms), "question_terms": sorted(q_terms),
                "missing_answer_terms": sorted(terms - a_terms),
                "answer_spans": spans(r["passage"], index.answer.rows[i], terms),
                "question_spans": spans(r["question"], index.question.rows[i], terms),
                "relation": contextual_pair(part, r["passage"]),
            })
        reviewed.append({"claim": part, "rows": sorted(rows, key=lambda r: r["context_rank"] or MAX_RECORDS + 1)})
    return {"version": VERSION, "question_weight": QUESTION_WEIGHT, "parts": reviewed, "records": registry,
            "unique_passages": len({r["normalized_sha256"] for r in registry}), "limitations": LIMITATIONS}
