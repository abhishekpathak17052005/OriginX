"""Compare Phase 7 baseline and Phase 10 typed-frame rules; authored fixtures only."""
from argparse import ArgumentParser
import json
from pathlib import Path

from benchmark_evidence_reasoning import evaluate, LABELS
from benchmark_public_sources import load_cases
from app.services.contextual_reasoning import contextual_pair


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="Fail on an authored contextual fixture-contract mismatch.")
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    rows=json.loads((root/"benchmarks/contextual_reasoning_cases.json").read_text(encoding="utf-8"))
    assert len(rows)==len({x["id"] for x in rows}) and all(x["expected"] in LABELS for x in rows)
    _,public=load_cases()
    report={"scope":"Developer-authored contextual fixtures and previously reviewed public-source challenge; not held-out or independent accuracy.",
            "contextual_contract":{"baseline":evaluate(rows),"contextual":evaluate(rows,contextual_pair)},
            "public_source_challenge":{"baseline":evaluate(public),"contextual":evaluate(public,contextual_pair)},
            "by_language_pair":{language:evaluate([x for x in rows if x["language"]==language],contextual_pair) for language in sorted({x["language"] for x in rows})}}
    print(json.dumps(report,indent=2))
    if args.check and report["contextual_contract"]["contextual"]["mismatches"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
