"""Small public-source excerpt challenge; authored relations, not independent accuracy."""
import json
from pathlib import Path

from benchmark_evidence_reasoning import evaluate, LABELS


def load_cases():
    dataset = json.loads((Path(__file__).resolve().parents[1] / "benchmarks/public_source_reasoning.json").read_text(encoding="utf-8"))
    sources = {row["id"]: row for row in dataset["sources"]}
    assert len(sources) == len(dataset["sources"])
    assert all(row["url"].startswith("https://") and row["excerpt"] and len(row["excerpt"].split()) <= 25 for row in sources.values())
    assert len(dataset["cases"]) == len({c["id"] for c in dataset["cases"]})
    assert all(c["expected"] in LABELS for c in dataset["cases"])
    cases = [{**c, "passage": sources[c["source_id"]]["excerpt"]} for c in dataset["cases"]]
    return dataset, cases


if __name__ == "__main__":
    dataset, cases = load_cases()
    report = evaluate(cases)
    print(json.dumps({"scope": dataset["scope"], "source_count": len(dataset["sources"]), "overall": report}, indent=2))
    # Mismatches (including abstention) remain visible, rather than re-labeling
    # missed semantic cases as neutral. This is a diagnostic, not an accuracy gate.
