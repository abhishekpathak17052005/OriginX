"""Bounded multilingual typed-frame alignment, not a neural classifier or truth verdict.

The original Phase 7 rules remain a separate reproducible baseline. Full-match
grammars deliberately refuse unsupported scope instead of dropping modifiers.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Any

from app.services.evidence_reasoning import (
    LABELS, LIMITATIONS as BASE_LIMITATIONS, MAX_TEXT, _UNITS, _AMBIGUITY, normalized, reason_pair,
)

VERSION = "evidence-reasoning-v2"
METHOD = "contextual_typed_frames"
LIMITATIONS = [
    "Typed frames cover a limited audited vocabulary and grammar (English measurements and English/Hindi/Marathi closure notices); this is not open-domain language understanding or general translation.",
    "An exact entity, property, qualifier, and time match is needed for the contextual rules. A shared relative time or unspecified reference does not establish event identity.",
    "Compound durations and explicitly reported alternate units are compared with Decimal arithmetic. A small consistency tolerance is used only for rounded alternate representations; near-but-not-exact values abstain.",
    "A model comparison, when explicitly requested, remains separate. Unsupported grammar, vague scope, or model disagreement needs human review.",
    BASE_LIMITATIONS[0], BASE_LIMITATIONS[2], BASE_LIMITATIONS[3],
]

UNITS = {**_UNITS}
for aliases, dim, factor in (
    ("day days दिन दिवस", "duration_seconds", Decimal(86400)),
    ("mile miles mi", "distance_meters", Decimal("1609.344")),
    ("centimeter centimeters centimetre centimetres cm", "distance_meters", Decimal(".01")),
    ("m", "distance_meters", Decimal(1)),
    ("millimeter millimeters mm", "distance_meters", Decimal(".001")),
    ("feet foot ft", "distance_meters", Decimal(".3048")),
):
    for alias in aliases.split():
        UNITS[alias] = (dim, factor)
NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{3}){1,3}|[0-9]{1,12})(?:\.[0-9]{1,6})?"
UNIT = "|".join(re.escape(x) for x in sorted(UNITS, key=len, reverse=True))
TERM = re.compile(rf"(?P<number>{NUMBER})\s*(?P<unit>{UNIT})")
ROUND_TOLERANCE = Decimal("0.005")
# For sub-components measure their actual unit, rather than the preceding unit.
SUBUNIT_MAX = {Decimal(3600): 24, Decimal(60): 60, Decimal(1): 60}

# Controlled entity aliases, not ungrounded entity linking or word-level substitution.
_CLOSURE_ENTITY = {
    "road": "road", "सड़क": "road", "रस्ता": "road",
    "metro service": "metro service", "मेट्रो सेवा": "metro service",
    "bridge": "bridge", "पुल": "bridge", "पूल": "bridge",
    "school": "school", "स्कूल": "school", "शाळा": "school",
    "library": "library", "पुस्तकालय": "library", "ग्रंथालय": "library",
    "museum": "museum", "संग्रहालय": "museum",
}
_DAY_ADJECTIVES = {"martian": "mars", "jovian": "jupiter", "venusian": "venus", "mercurian": "mercury", "saturnian": "saturn", "terrestrial": "earth"}
# Reject obvious scope words in entity capture. Do not remove meaningful entity tokens.
_ENTITY_BLOCK = _AMBIGUITY | set("not before after during likely unlikely usually generally probably allegedly purported estimated suggested कल आज उद्या नाही नहीं नही न".split())


@dataclass(frozen=True)
class Measure:
    surface: str
    dimension: str
    values: tuple[Decimal, ...]
    alternative: bool = False
    approximate_alternative: bool = False

    @property
    def exact_values(self):
        return self.values[:1] if self.approximate_alternative else self.values

    def payload(self) -> dict:
        return {"surface": self.surface, "dimension": self.dimension,
                "canonical_values": [format(v, "f") for v in self.values],
                "has_rounded_alternative": self.alternative, "approximate_alternative": self.approximate_alternative}


@dataclass(frozen=True)
class Frame:
    property: str
    subject: str
    target: str
    time: str
    purpose: str
    negated: bool
    language: str
    measure: Measure
    grammar: str

    def scope(self):
        return (self.property, self.subject, self.target, self.time, self.purpose, self.measure.dimension)

    def payload(self):
        return {
            "property": self.property, "subject": self.subject, "target": self.target or None,
            "time": self.time or None, "purpose": self.purpose or None, "negated": self.negated,
            "language": self.language, "measurement": self.measure.payload(), "grammar": self.grammar,
        }


def _term(value: str):
    match = TERM.fullmatch(value.strip())
    if not match:
        return None
    raw, unit = match.group("number", "unit")
    amount = Decimal(raw.replace(",", ""))
    dimension, factor = UNITS[unit]
    return amount, unit, dimension, Decimal(factor)


def _absolute_measure(value: str) -> Measure | None:
    one = _term(value)
    if one:
        amount, _, dim, factor = one
        return Measure(value, dim, (amount * factor,))
    # Sum decreasing duration components; refuse unrelated quantities or ranges.
    parts = value.split(" and ")
    if not 2 <= len(parts) <= 4:
        return None
    terms = [_term(part) for part in parts]
    if any(t is None or t[2] != "duration_seconds" for t in terms):
        return None
    factors = [t[3] for t in terms]
    if any(x <= y for x, y in zip(factors, factors[1:])):
        return None
    for index, (amount, _, _, factor) in enumerate(terms):
        if index < len(terms)-1 and amount != amount.to_integral_value():
            return None
        if index and amount >= SUBUNIT_MAX.get(factor, Decimal(0)):
            return None
    return Measure(value, "duration_seconds", (sum(t[0]*t[3] for t in terms),))


def _near(a: Decimal, b: Decimal) -> bool:
    return abs(a-b) <= max(abs(a), abs(b)) * ROUND_TOLERANCE


def parse_measure(value: str) -> Measure | None:
    value = value.strip()
    # A parenthetical unit is allowed only when it is the same unit; a second
    # quantity must explicitly restate the first in a different representation.
    match = re.fullmatch(r"([^()]+) \(([^()]+)\)", value)
    if not match:
        return _absolute_measure(value)
    primary, alternate = map(str.strip, match.groups())
    a = _absolute_measure(primary)
    if not a:
        return None
    t = _term(primary)
    if alternate in UNITS and t and UNITS[alternate] == UNITS[t[1]]:
        return Measure(value, a.dimension, a.values)
    approximate = bool(re.match(r"^(?:approximately|about) ", alternate))
    alternate = re.sub(r"^(?:approximately|about) ", "", alternate)
    b = _absolute_measure(alternate)
    if not b or a.dimension != b.dimension or not _near(a.values[0], b.values[0]):
        return None
    # The parenthesis must repeat the measure using a different unit format.
    u = _term(alternate)
    if (not t and not u) or (t and u and t[3] == u[3]):
        return None
    return Measure(value, a.dimension, tuple(dict.fromkeys(a.values + b.values)), True, approximate)


def _entity(value: str, *, closure=False) -> str | None:
    value = re.sub(r"^the ", "", value.strip())
    if value.startswith(("a ", "an ")):
        return None
    if not value or len(value) > 80 or _ENTITY_BLOCK.intersection(value.split()):
        return None
    if any(not (c.isalnum() or c in " -") and not ("\u0900" <= c <= "\u097f") for c in value):
        return None
    if not any(c.isalpha() for c in value):
        return None
    return _CLOSURE_ENTITY.get(value, value) if closure else value


def _frame(prop, subject, measure, dim, grammar, *, target="", time="", purpose="", negated=False, language="en") -> Frame | None:
    s = _entity(subject, closure=prop=="closure_duration")
    t = _entity(target) if target else ""
    m = parse_measure(measure)
    if not s or t is None or not m or m.dimension != dim:
        return None
    return Frame(prop, s, t, time, purpose, negated, language, m, grammar)


# Templates match the whole statement, preserving direction, entity and property.
# Non-assertive language, ranges, unrecognized suffixes and free-form multi-clause
# text do not pass the grammars.
def parse_frame(text: str) -> Frame | None:
    if len(text) > MAX_TEXT or any(p in text for p in ("?", "...", "…", "\n", "!", ";", "\"")):
        return None
    text = normalized(text)
    if not text:
        return None
    match = re.fullmatch(r"(?:a |the )?day on (?P<s>.+?) (?:is|lasts) (?:only )?(?P<m>.+?)(?: long)?", text)
    if match:
        return _frame("day_length", match["s"], match["m"], "duration_seconds", "day_on_subject")
    match = re.fullmatch(r"(?:a |the )?(?P<adj>\w+) day (?:is|lasts) (?:only )?(?P<m>.+?)(?: long)?", text)
    if match and match["adj"] in _DAY_ADJECTIVES:
        return _frame("day_length", _DAY_ADJECTIVES[match["adj"]], match["m"], "duration_seconds", "planetary_day_adjective")
    match = re.fullmatch(r"(?P<s>.+?) completes an orbit of (?P<t>.+?) every (?P<m>.+)", text)
    if match:
        return _frame("orbital_period", match["s"], match["m"], "duration_seconds", "orbital_period", target=match["t"])
    match = re.fullmatch(r"(?:the )?orbital period of (?P<s>.+?) (?:around|about) (?P<t>.+?) is (?P<m>.+)", text)
    if match:
        return _frame("orbital_period", match["s"], match["m"], "duration_seconds", "period_around_target", target=match["t"])
    match = re.fullmatch(r"(?P<s>.+?) is an average of (?P<m>.+?) away(?: from (?P<t>.+))?", text)
    if match:
        return _frame("mean_distance", match["s"], match["m"], "distance_meters", "mean_distance_away", target=match["t"] or "")
    match = re.fullmatch(r"(?:the )?average distance from (?P<s>.+?) to (?P<t>.+?) is (?P<m>.+)", text)
    if match:
        return _frame("mean_distance", match["s"], match["m"], "distance_meters", "mean_distance_between", target=match["t"])
    for pattern, grammar in (
        (r"(?P<s>.+?) has an? (?P<p>maximum|minimum|average) (?P<d>depth|height|length|width) of (?P<m>.+)", "dimension_has"),
        (r"(?:the )?(?P<p>maximum|minimum|average) (?P<d>depth|height|length|width) of (?P<s>.+?) is (?P<m>.+)", "dimension_of"),
    ):
        match = re.fullmatch(pattern, text)
        if match:
            return _frame(match["p"]+"_"+match["d"], match["s"], match["m"], "distance_meters", grammar)
    for pattern, grammar in (
        (r"(?P<s>.+?) weighs (?P<m>.+)", "weight_statement"),
        (r"(?P<s>.+?) has a mass of (?P<m>.+)", "mass_statement"),
    ):
        match = re.fullmatch(pattern, text)
        if match:
            # Distinguish colloquial weight and explicitly stated mass; do not
            # assume the former is a physical force or convert to it.
            return _frame("mass_quantity", match["s"], match["m"], "mass_grams", grammar)
    for pattern, grammar in (
        (r"(?P<s>.+?) lasts (?P<m>.+)", "duration_lasts"),
        (r"(?:the )?duration of (?P<s>.+?) is (?P<m>.+)", "duration_of"),
    ):
        match = re.fullmatch(pattern, text)
        if match:
            return _frame("duration", match["s"], match["m"], "duration_seconds", grammar)
    # Same scope across languages only for controlled entities and fixed closure
    # forms, explicit future action, optional day and maintenance purpose.
    en = re.fullmatch(r"(?P<s>.+?) will (?P<neg>not )?(?:be closed|close|be suspended) for (?P<m>.+?)(?: (?P<day>tomorrow|today))?(?: (?P<purpose>for maintenance))?", text)
    if en:
        return _frame("closure_duration", en["s"], en["m"], "duration_seconds", "future_closure_en",
                      time=en["day"] or "", purpose="maintenance" if en["purpose"] else "", negated=bool(en["neg"]))
    hi = re.fullmatch(r"(?:(?P<purpose>रखरखाव के लिए) )?(?:(?P<early>कल|आज) )?(?P<s>.+?)(?: (?P<day>कल|आज))? (?P<m>[0-9].*?) बंद (?P<neg>नहीं |नही )?रहेग[ीाे]", text)
    if hi and not (hi["early"] and hi["day"]):
        day = hi["early"] or hi["day"]
        return _frame("closure_duration", hi["s"], hi["m"], "duration_seconds", "future_closure_hi", language="hi",
                      time={"कल":"tomorrow","आज":"today"}.get(day,""), purpose="maintenance" if hi["purpose"] else "", negated=bool(hi["neg"]))
    mr = re.fullmatch(r"(?:(?P<purpose>देखभालीसाठी) )?(?:(?P<early>उद्या|आज) )?(?P<s>.+?)(?: (?P<day>उद्या|आज))? (?P<m>[0-9].*?) बंद राहणार (?P<polarity>आहे|नाही)", text)
    if mr and not (mr["early"] and mr["day"]):
        day = mr["early"] or mr["day"]
        return _frame("closure_duration", mr["s"], mr["m"], "duration_seconds", "future_closure_mr", language="mr",
                      time={"उद्या":"tomorrow","आज":"today"}.get(day,""), purpose="maintenance" if mr["purpose"] else "", negated=mr["polarity"]=="नाही")
    return None


def contextual_pair(claim: str, passage: str) -> dict[str, Any]:
    base = reason_pair(claim, passage)
    comparison = {"label": base["label"], "rule": base["rule"]}
    a, b = parse_frame(claim), parse_frame(passage)
    # Never transfer a bare number to unrelated topic/entity or a partially
    # parsed statement. Keep the old rule output when no typed pair exists.
    if not a or not b:
        return {**base, "baseline": comparison, "contextual_alignment": None}
    same_scope = a.scope() == b.scope()
    # Only explicitly controlled entity aliases may link different languages.
    if a.language != b.language and (a.property != "closure_duration" or a.subject not in set(_CLOSURE_ENTITY.values())):
        same_scope = False
    alignment = {"claim": a.payload(), "passage": b.payload(),
                 "scope_matches": same_scope, "measurement_match": None}
    if not same_scope:
        label, rule, explanation = "insufficient", "context_scope_mismatch", "The typed subject, property, unit dimension, time, reference target or purpose does not match."
    else:
        equal = bool(set(a.measure.exact_values) & set(b.measure.exact_values))
        alignment["measurement_match"] = equal
        if not equal and (a.measure.alternative or b.measure.alternative) and any(_near(x,y) for x in a.measure.values for y in b.measure.values):
            label,rule,explanation = "insufficient","rounded_measurement_overlap","The explicitly reported alternate units are close but not exactly aligned; review rounding."
        elif not equal and (a.negated or b.negated):
            label,rule,explanation = "insufficient","negated_quantity_scope","Different quantities with negation do not establish a contradiction."
        else:
            label = "support_candidate" if equal and a.negated==b.negated else "contradiction_candidate"
            if equal and a.negated!=b.negated:
                rule,explanation = "contextual_polarity_flip","The typed scope and normalized measurements match, but explicit future closure polarity differs."
            elif equal:
                rule,explanation = "contextual_equivalent_measurement","The typed subject, property, scope and an explicitly stated normalized measurement match."
            else:
                rule,explanation = "contextual_changed_measurement","The typed subject, property and scope match, but their normalized measurements differ."
    # Retain established rule names/quantities when both engines agree on an
    # existing directional result; never overwrite an explicit model prediction.
    if label == base["label"] and label != "insufficient":
        result = base
    else:
        result = {"label": label, "rule": rule, "explanation": explanation, "reporting":"unattributed", "quantity_comparison": None}
    return {**result, "baseline": comparison, "contextual_alignment": alignment}


def contextual_passages(claim: str, passages: list[str]) -> dict[str, Any]:
    rows = [{"text": passage, **contextual_pair(claim, passage)} for passage in passages]
    counts = Counter(r["label"] for r in rows)
    baselines = Counter(r["baseline"]["label"] for r in rows)
    return {"version": VERSION, "method": METHOD, "claim": claim, "rows": rows,
            "counts": {label: counts[label] for label in LABELS},
            "baseline_counts": {label: baselines[label] for label in LABELS},
            "limitations": LIMITATIONS}


def review_model_comparison(rows: list[dict], model_rows: list[dict]) -> list[str]:
    if len(rows) != len(model_rows):
        raise ValueError("NLI row count mismatch")
    outcomes = []
    directions = {"entailment":"support_candidate", "contradiction":"contradiction_candidate"}
    for rule, model in zip(rows, model_rows):
        candidate = directions.get(model.get("prediction"))
        direction = rule["label"] if rule["label"] != "insufficient" else None
        if model.get("prediction") == "neutral":
            outcomes.append("model_neutral_review" if direction else "model_neutral_rule_unresolved")
        elif candidate and direction:
            outcomes.append("agreement" if candidate==direction else "disagreement_review")
        elif candidate:
            outcomes.append("model_only_review")
        elif direction:
            outcomes.append("rule_only_model_unresolved")
        else:
            outcomes.append("both_unresolved")
    return outcomes
