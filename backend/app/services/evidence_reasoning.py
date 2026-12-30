"""Conservative statement alignment. Text-relation candidates, not truth labels."""
from __future__ import annotations

from collections import Counter
from decimal import Decimal
import re
import unicodedata
from typing import Any

VERSION = "evidence-reasoning-v1"
LABELS = ("support_candidate", "contradiction_candidate", "insufficient")
MAX_PAIRS = 12
MAX_TEXT = 2000

_UNITS: dict[str, tuple[str, int]] = {}
for aliases, dimension, factor in (
    ("second seconds sec सेकंड सेकंद", "duration_seconds", 1),
    ("minute minutes min मिनट मिनिटे मिनिट", "duration_seconds", 60),
    ("hour hours hr hrs घंटे घंटा तास", "duration_seconds", 3600),
    ("meter meters metre metres मीटर", "distance_meters", 1),
    ("kilometer kilometers kilometre kilometres km किलोमीटर", "distance_meters", 1000),
    ("gram grams g ग्राम ग्रॅम", "mass_grams", 1),
    ("kilogram kilograms kg किलोग्राम किलो", "mass_grams", 1000),
    ("% percent प्रतिशत टक्के", "percent", 1),
    ("", "percentage_points", 1),
):
    for alias in (["percentage points", "percentage point"] if dimension == "percentage_points" else aliases.split()):
        _UNITS[alias] = (dimension, factor)
_UNIT_PATTERN = "|".join(re.escape(x) for x in sorted(_UNITS, key=len, reverse=True))
_QUANTITY = re.compile(r"(?<!\S)(\d{1,12}(?:\.\d{1,6})?)\s*(" + _UNIT_PATTERN + r")(?=$|\s|[.,।])")
_NUMBERS = re.compile(r"\d")
_AMBIGUITY = set(
    "if unless whether may might could should would reportedly allegedly rumor rumour "
    "possible possibly estimated approximately about around nearly roughly least most "
    "more less than between from until except only also and or but however "
    "according said says claim claims claimed denied denies confirmed confirms unconfirmed "
    "unsure uncertain no never without false fake hoax some several each every any "
    "अगर यदि शायद लगभग करीब कथित कथिततौर या अथवा लेकिन और केवल कम अधिक तक बताया कहा "
    "अफवाह अनुमानित असेल कदाचित सुमारे अंदाजे किंवा पण आणि केवळ पर्यंत सांगितले अफवा"
    .split()
)
_NEGATION = re.compile(r"(?<!\S)(?:not|नहीं|नही|नाही)(?=$|\s)")
_EN_NEGATION = re.compile(r"(?<!\S)(is|are|was|were|will|does|do|did|has|have|had) not(?=$|\s)")
_INDIC_NEGATION = re.compile(r"(?<!\S)(नहीं|नही|नाही)(?=$|\s)")
_REPORT = re.compile(r"^(?:(?:transit|transport|city|school) )?officials (confirmed|denied)(?: that)? |^the transport desk (denied|confirmed) that ")


def normalized(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = "".join(str(unicodedata.decimal(c)) if unicodedata.category(c) == "Nd" else c for c in text)
    return " ".join(text.split()).rstrip(".।").strip()


def _clean(text: str) -> bool:
    if not text or len(text) > MAX_TEXT:
        return False
    for i, c in enumerate(text):
        if c.isalnum() or unicodedata.category(c).startswith("M") or c in " %":
            continue
        if c == "." and 0 < i < len(text)-1 and text[i-1].isdigit() and text[i+1].isdigit():
            continue
        return False
    words = set(text.split())
    return not (_AMBIGUITY & words) and "up to" not in text and len(text.split()) >= 3


def _quantity(text: str) -> dict[str, Any] | None:
    matches = list(_QUANTITY.finditer(text))
    if len(matches) != 1:
        return None
    match = matches[0]
    frame = (text[:match.start()] + "<value>" + text[match.end():]).strip()
    if _NUMBERS.search(frame):
        return None
    amount, unit = match.groups()
    dimension, factor = _UNITS[unit]
    return {"surface": match.group(), "value": str(Decimal(amount)), "unit": unit,
            "canonical_value": format(Decimal(amount) * factor, "f"), "dimension": dimension, "frame": frame}


def _polarity(text: str) -> tuple[str, bool] | None:
    matches = list(_NEGATION.finditer(text))
    if not matches:
        return text, False
    if len(matches) != 1:
        return None
    english = _EN_NEGATION.search(text)
    if english:
        # Require a predicate following the auxiliary and negation.
        if english.end() == len(text):
            return None
        return text[:english.start()] + english.group(1) + text[english.end():], True
    indic = _INDIC_NEGATION.search(text)
    if indic:
        if indic.group() == "नाही":
            if indic.end() == len(text):
                return text[:indic.start()] + "आहे", True
            return None
        if indic.end() == len(text):
            return None
        return " ".join((text[:indic.start()] + " " + text[indic.end():]).split()), True
    return None


def _result(label: str, rule: str, explanation: str, *, compared: dict | None = None,
            reporting: str = "unattributed") -> dict[str, Any]:
    return {"label": label, "rule": rule, "explanation": explanation,
            "reporting": reporting, "quantity_comparison": compared}


def reason_pair(claim: str, passage: str) -> dict[str, Any]:
    if not claim.strip() or not passage.strip() or max(len(claim), len(passage)) > MAX_TEXT:
        return _result("insufficient", "input_limit", "A complete non-empty statement of at most 2,000 characters is required.")
    left, right = normalized(claim), normalized(passage)
    if any("?" in t or "..." in t or "…" in t for t in (claim, passage)):
        return _result("insufficient", "ambiguous_scope", "A question or incomplete statement cannot establish a directional relation.")
    match = _REPORT.match(right)
    reporting = "unattributed"
    if match:
        reporting = "reported_confirmation" if "confirmed" in match.group() else "reported_denial"
        right = right[match.end():]
    if not _clean(left) or not _clean(right):
        return _result("insufficient", "ambiguous_scope", "Unresolved wording, attribution, qualification, multiple clauses or punctuation requires review.", reporting=reporting)
    if left == right:
        if reporting == "reported_denial":
            return _result("contradiction_candidate", "reported_denial", "The passage explicitly reports a denial of the same statement; the denial itself is not independently verified.", reporting=reporting)
        return _result("support_candidate", "same_statement", "The normalized statement wording matches; repetition is not verification.", reporting=reporting)
    if reporting == "reported_denial":
        return _result("insufficient", "denial_scope", "The reported denial does not apply to identical claim wording.", reporting=reporting)
    a, b = _quantity(left), _quantity(right)
    if a and b and a["dimension"] == b["dimension"] and a["frame"] == b["frame"] and not _NEGATION.search(left) and not _NEGATION.search(right):
        same = Decimal(a["canonical_value"]) == Decimal(b["canonical_value"])
        return _result("support_candidate" if same else "contradiction_candidate",
                       "equivalent_quantity" if same else "changed_quantity",
                       "Same remaining wording and equivalent unit-normalized value." if same else
                       "Same remaining wording, but a different unit-normalized value. Verify event, time and measurement scope.",
                       compared={"claim": a, "passage": b, "equal": same}, reporting=reporting)
    p, q = _polarity(left), _polarity(right)
    if p and q and p[0] == q[0] and p[1] != q[1]:
        return _result("contradiction_candidate", "polarity_flip",
                       "Only one supported explicit negation marker changes in the same wording. Verify its intended scope.", reporting=reporting)
    return _result("insufficient", "unresolved_alignment",
                   "The remaining statement frames do not match, or a unit, entity, quantity, time or wording difference is unresolved.", reporting=reporting)


LIMITATIONS = [
    "Candidates describe the wording of supplied passages, not whether the claim is true, what happened, or which publisher is trustworthy.",
    "Rules use conservative exact-frame matching with a limited English/Hindi/Marathi unit and negation vocabulary. Paraphrases, translations and complex scope may be missed.",
    "Matching relative dates like tomorrow do not establish the same calendar date; event identity, source authenticity and independence remain unverified.",
    "A coincidentally identical frame can still refer to different measurements or entities. Numeric differences require human review.",
]


def reason_passages(claim: str, passages: list[str]) -> dict[str, Any]:
    rows = [{"text": text, **reason_pair(claim, text)} for text in passages]
    counts = Counter(row["label"] for row in rows)
    return {"version": VERSION, "claim": claim, "method": "conservative_frame_rules", "rows": rows,
            "counts": {label: counts[label] for label in LABELS}, "limitations": LIMITATIONS}


def synthetic_reasoning(language: str) -> dict[str, Any]:
    cases = {
        "en": ("Metro service will be suspended for 24 hours tomorrow for maintenance.", [
            "Transit officials confirmed metro service will be suspended for 24 hours tomorrow for maintenance.",
            "Metro service will be suspended for 2 hours tomorrow for maintenance.",
            "Metro service will be suspended for 1440 minutes tomorrow for maintenance.",
            "Metro service will not be suspended for 24 hours tomorrow for maintenance.",
            "Metro service will be suspended for 24 hours next week for maintenance.",
            "Metro service may be suspended for 24 hours tomorrow for maintenance.",
            "Library doors will be closed for 24 hours tomorrow for maintenance.",
        ]),
        "hi": ("रखरखाव के लिए मेट्रो सेवा २४ घंटे बंद रहेगी।", [
            "रखरखाव के लिए मेट्रो सेवा 24 घंटे बंद रहेगी।",
            "रखरखाव के लिए मेट्रो सेवा २ घंटे बंद रहेगी।",
            "रखरखाव के लिए मेट्रो सेवा 1440 मिनट बंद रहेगी।",
            "रखरखाव के लिए मेट्रो सेवा २४ घंटे बंद नहीं रहेगी।",
            "रखरखाव के लिए मेट्रो सेवा लगभग 24 घंटे बंद रहेगी।",
            "रखरखाव के लिए बस सेवा 24 घंटे बंद रहेगी।",
        ]),
        "mr": ("देखभालीसाठी मेट्रो सेवा २४ तास बंद राहणार आहे.", [
            "देखभालीसाठी मेट्रो सेवा 24 तास बंद राहणार आहे.",
            "देखभालीसाठी मेट्रो सेवा २ तास बंद राहणार आहे.",
            "देखभालीसाठी मेट्रो सेवा १४४० मिनिटे बंद राहणार आहे.",
            "देखभालीसाठी मेट्रो सेवा २४ तास बंद राहणार नाही.",
            "देखभालीसाठी मेट्रो सेवा सुमारे 24 तास बंद राहणार आहे.",
            "देखभालीसाठी बस सेवा 24 तास बंद राहणार आहे.",
        ]),
    }
    claim, passages = cases[language]
    return {**reason_passages(claim, passages), "provenance": "synthetic", "language": language, "nli": None}
