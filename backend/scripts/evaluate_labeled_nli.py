"""Evaluate an operator-supplied labeled XNLI TSV or reviewed JSONL pair dataset.

No downloads, no relabeling, and no private input texts in the report.
This is sentence-pair inference evaluation, not a misinformation or source-trust benchmark.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.services.contextual_reasoning import contextual_pair
from app.services.evidence_reasoning import reason_pair
from app.services.local_nli import score_pairs, NliUnavailable

LABELS = ("entailment","contradiction","neutral")
PREDICTIONS = (*LABELS,"unresolved")
RULE_MAP = {"support_candidate":"entailment","contradiction_candidate":"contradiction","insufficient":"unresolved"}
MAX_FILE_BYTES = 128 * 1024 * 1024
MAX_ROWS = 150_000


def select_cases(path: Path, fmt: str, languages: list[str], per_label: int, seed: str):
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("Dataset file exceeds 128 MiB.")
    if not 1 <= per_label <= 100 or not 1 <= len(languages) <= 4 or len(set(languages)) != len(languages):
        raise ValueError("Select 1–4 distinct languages and 1–100 samples per label.")
    buckets = defaultdict(list)
    seen = set()
    counts = Counter()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream,delimiter="\t") if fmt=="xnli" else (json.loads(x) for x in stream if x.strip())
        for index,row in enumerate(rows,1):
            if index > MAX_ROWS:
                raise ValueError("Dataset exceeds bounded row count.")
            if not isinstance(row,dict):
                raise ValueError("Malformed dataset row.")
            language = row.get("language")
            if language not in languages:
                continue
            if fmt == "xnli":
                premise,hypothesis,label = row.get("sentence1"),row.get("sentence2"),row.get("gold_label")
                ident = row.get("pairID") or str(index)
            else:
                premise,hypothesis,label = row.get("premise"),row.get("hypothesis"),row.get("label")
                ident = row.get("id")
                if not isinstance(row.get("source"),str) or not row["source"].strip():
                    raise ValueError("JSONL rows require source provenance.")
            if label not in LABELS or not isinstance(ident,str) or not ident.strip() or not isinstance(premise,str) or not isinstance(hypothesis,str) or not premise.strip() or not hypothesis.strip():
                raise ValueError("Selected language has an invalid labeled row.")
            key = (language,ident)
            if key in seen:
                raise ValueError("Duplicate pair identifier within language.")
            seen.add(key)
            counts[(language,label)] += 1
            # Do not exclude long rows from the benchmark; the engines may abstain.
            rank = hashlib.sha256(f"{seed}\0{language}\0{ident}".encode()).hexdigest()
            buckets[(language,label)].append((rank,{"language":language,"label":label,"premise":premise,"hypothesis":hypothesis}))
    for language in languages:
        for label in LABELS:
            if counts[(language,label)] < per_label:
                raise ValueError(f"Insufficient labeled rows for {language}/{label}: need {per_label}.")
    cases = [row for language in languages for label in LABELS
             for _,row in sorted(buckets[(language,label)],key=lambda v:v[0])[:per_label]]
    return cases, {language:{label:counts[(language,label)] for label in LABELS} for language in languages}


def metrics(rows):
    matrix = {label:{p:0 for p in PREDICTIONS} for label in LABELS}
    for gold,pred in rows:
        matrix[gold][pred] += 1
    total = len(rows)
    correct = sum(matrix[label][label] for label in LABELS)
    decided = total - sum(matrix[label]["unresolved"] for label in LABELS)
    by_label = {}
    for label in LABELS:
        actual=sum(matrix[label].values())
        predicted=sum(matrix[other][label] for other in LABELS)
        by_label[label]={"actual":actual,"predicted":predicted,"correct":matrix[label][label],
                         "precision":matrix[label][label]/predicted if predicted else None,
                         "recall":matrix[label][label]/actual if actual else None}
    return {"total":total,"correct":correct,"decided":decided,"unresolved":total-decided,
            "accuracy_counting_unresolved_as_incorrect":correct/total if total else None,
            "coverage":decided/total if total else None,"accuracy_when_decided":correct/decided if decided else None,
            "per_label":by_label,"confusion_matrix":matrix}


def evaluate(cases, predictor):
    start=perf_counter()
    decisions=[(row["language"],row["label"],predictor(row)) for row in cases]
    elapsed=perf_counter()-start
    return {"overall":metrics([(gold,pred) for _,gold,pred in decisions]),
            "by_language":{lang:metrics([(gold,pred) for language,gold,pred in decisions if language==lang]) for lang in sorted({r["language"] for r in cases})},
            "elapsed_seconds":round(elapsed,3)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",required=True,type=Path)
    parser.add_argument("--format",choices=("xnli","jsonl"),default="xnli")
    parser.add_argument("--languages",nargs="+",default=["en","hi"])
    parser.add_argument("--per-label",type=int,default=10)
    parser.add_argument("--seed",default="originx-phase10-v1")
    parser.add_argument("--with-nli",action="store_true")
    args=parser.parse_args()
    try:
        cases,counts=select_cases(args.input,args.format,args.languages,args.per_label,args.seed)
    except (ValueError,OSError,UnicodeError,csv.Error):
        parser.exit(2,"Dataset invalid, inaccessible, too large, or lacks enough labeled rows for the selected languages. Review the schema.\n")
    with args.input.open("rb") as stream:
        digest=hashlib.file_digest(stream,"sha256").hexdigest()
    report={"scope":"Operator-supplied labeled NLI pairs; labels and train/test independence not verified by OriginX; not misinformation accuracy.",
            "dataset_sha256":digest,"format":args.format,"available_by_language":counts,"sample_per_label":args.per_label,"seed":args.seed,
            "baseline":evaluate(cases,lambda r:RULE_MAP[reason_pair(r["hypothesis"],r["premise"])["label"]]),
            "contextual":evaluate(cases,lambda r:RULE_MAP[contextual_pair(r["hypothesis"],r["premise"])["label"]])}
    if args.with_nli:
        model_info={}
        def predict(row):
            if max(len(row["hypothesis"]),len(row["premise"]))>2000:
                return "unresolved"
            result=score_pairs(row["hypothesis"],[row["premise"]])
            model_info.update({key:result[key] for key in ("model","revision")})
            return result["rows"][0]["prediction"] or "unresolved"
        try:
            measured=evaluate(cases,predict)
            report["local_nli"]={"status":"evaluated",**measured,**model_info} if model_info else {"status":"no_eligible_pairs","message":"No pair was within the model input character bound."}
        except NliUnavailable:
            report["local_nli"]={"status":"unavailable","message":"Real NLI could not complete; no model accuracy reported."}
    print(json.dumps(report,indent=2))
    if args.with_nli and report.get("local_nli",{}).get("status")!="evaluated":
        sys.exit(2)


if __name__=="__main__":
    main()
