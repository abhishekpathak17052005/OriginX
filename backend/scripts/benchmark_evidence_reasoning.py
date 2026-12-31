"""Authored fictional rule-contract cases; not independent accuracy validation."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.evidence_reasoning import LABELS, reason_pair


def evaluate(cases, predictor=reason_pair):
    predictions = [(case, predictor(case["claim"], case["passage"])["label"]) for case in cases]
    matrix = {label: Counter(pred for case, pred in predictions if case["expected"] == label) for label in LABELS}
    stats = {}
    for label in LABELS:
        tp = matrix[label][label]
        actual = sum(matrix[label].values())
        predicted = sum(matrix[other][label] for other in LABELS)
        stats[label] = {"actual": actual, "predicted": predicted, "correct": tp,
                        "precision": tp / predicted if predicted else None,
                        "recall": tp / actual if actual else None}
    mismatches = [{"id": case["id"], "expected": case["expected"], "actual": pred} for case, pred in predictions if case["expected"] != pred]
    return {"total": len(cases), "correct": len(cases) - len(mismatches),
            "directional_coverage": sum(pred != "insufficient" for _, pred in predictions) / len(cases),
            "per_label": stats, "confusion_matrix": {label: {other: matrix[label][other] for other in LABELS} for label in LABELS},
            "mismatches": mismatches}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail on a fixture-contract regression.")
    args = parser.parse_args()
    cases = json.loads((Path(__file__).resolve().parents[1] / "benchmarks/evidence_reasoning_cases.json").read_text(encoding="utf-8"))
    assert len(cases) == len({c["id"] for c in cases})
    report = {"scope": "developer-authored fictional rule-contract fixtures, not independent validation",
              "overall": evaluate(cases), "by_language": {language: evaluate([c for c in cases if c["language"] == language]) for language in ("en", "hi", "mr")}}
    print(json.dumps(report, indent=2))
    if args.check and report["overall"]["mismatches"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
