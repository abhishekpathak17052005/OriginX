"""Fixed lexical retrieval diagnostic on the isolated public AVeriTeC dev pool.

Uses curator-supplied QA observations as an oracle corpus, NOT web retrieval,
case-verdict accuracy, independent relevance annotation, or an NLI benchmark.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import statistics

from import_averitec import PROTOCOL as IMPORT_PROTOCOL, REVISION, LICENSE, digest, sha, tokens, usable_answers

PROTOCOL = "originx-averitec-qa-retrieval-v1"
K = (1, 3, 5, 10)
K1, B = 1.2, .75


def load_development(directory):
    report = json.loads((directory / "import_report.json").read_text(encoding="utf-8"))
    file = directory / "development_diagnostic.jsonl"
    if (report.get("protocol") != IMPORT_PROTOCOL or report["dataset"]["revision"] != REVISION
            or report["dataset"]["license"] != LICENSE or sha(file) != report["local_artifact_sha256"][file.name]):
        raise ValueError("Missing or altered imported development partition.")
    if file.stat().st_size > 20 * 1024 * 1024:
        raise ValueError("Development partition exceeds expected bounds.")
    rows = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
    if (not rows or len(rows) != report["research_partitions"]["development_diagnostic"]["cases"]
            or len({r["case_id"] for r in rows}) != len(rows)
            or any(r["research_partition"] != "development_diagnostic" or r["upstream_split"] != "dev"
                   or r["upstream_revision"] != REVISION or r["label_scope"] != "whole_case_verdict_not_pairwise_nli"
                   for r in rows)):
        raise ValueError("Invalid development partition.")
    return rows, report


def build_pool(rows):
    docs = {}
    gold = defaultdict(set)
    for row in rows:
        for question, answer in usable_answers(row):
            # Only supplied evidence QA text; never verdict, justification, case ID, URL, split or publisher.
            evidence_text = " ".join(x for x in (answer["answer"], answer.get("boolean_explanation")) if x)
            question_text = question["question"]
            # Deduplicate normalized content, while retaining all associated gold case IDs.
            normalized = (tokens(question_text), tokens(evidence_text))
            identifier = digest(normalized)
            if not normalized[1]:
                continue
            docs.setdefault(identifier, {"answer_only": normalized[1], "question_and_answer": normalized[0] + normalized[1]})
            gold[row["case_id"]].add(identifier)
    if not docs or any(not gold[r["case_id"]] for r in rows):
        raise ValueError("Development case lacks a usable lexical QA document.")
    return docs, gold


class BM25:
    def __init__(self, documents):
        self.count = len(documents)
        if not self.count:
            raise ValueError("Empty document pool.")
        self.lengths = {i: len(d) for i, d in documents.items()}
        self.average = statistics.mean(self.lengths.values())
        if self.average <= 0:
            raise ValueError("Empty lexical document pool.")
        self.postings = defaultdict(dict)
        for identifier, doc in documents.items():
            for term, count in Counter(doc).items():
                self.postings[term][identifier] = count

    def rank(self, query, limit=10):
        scores = defaultdict(float)
        for term in sorted(set(query)):
            posting = self.postings.get(term)
            if not posting:
                continue
            df = len(posting)
            idf = math.log1p((self.count - df + .5) / (df + .5))
            for identifier, tf in posting.items():
                denominator = tf + K1 * (1 - B + B * self.lengths[identifier] / self.average)
                scores[identifier] += idf * tf * (K1 + 1) / denominator
        # Stable content-hash tie-break independent of the case label or gold owners.
        return sorted(scores, key=lambda identifier: (-scores[identifier], identifier))[:limit]


def per_query(ranked, gold):
    if not gold:
        raise ValueError("Missing annotated evidence.")
    return {"hit": {str(k): float(any(i in gold for i in ranked[:k])) for k in K},
            "recall": {str(k): len(set(ranked[:k]) & gold) / len(gold) for k in K},
            "rr_at_10": next((1 / (i + 1) for i, doc in enumerate(ranked[:10]) if doc in gold), 0.0),
            "no_lexical_match": not ranked}


def aggregate(results):
    if not results:
        return None
    return {"queries": len(results), "hit_at_k": {str(k): statistics.mean(r["hit"][str(k)] for r in results) for k in K},
            "macro_recall_at_k": {str(k): statistics.mean(r["recall"][str(k)] for r in results) for k in K},
            "mrr_at_10": statistics.mean(r["rr_at_10"] for r in results),
            "no_lexical_match_queries": sum(r["no_lexical_match"] for r in results)}


def evaluate(rows):
    docs, gold = build_pool(rows)
    metrics = {}
    for mode in ("answer_only", "question_and_answer"):
        index = BM25({i: d[mode] for i, d in docs.items()})
        results = [(r, per_query(index.rank(tokens(r["claim"])), gold[r["case_id"]])) for r in rows]
        metrics[mode] = {"overall": aggregate([x for _, x in results]),
                         "location_IN_as_supplied": aggregate([x for row, x in results if row["location_iso_as_supplied"] == "IN"])}
    return {"queries": len(rows), "unique_qa_documents": len(docs),
            "total_annotated_case_document_links": sum(len(gold[r["case_id"]]) for r in rows),
            "metrics": metrics}


def benchmark(directory):
    rows, import_report = load_development(directory)
    return {"protocol": PROTOCOL, "status": "completed_real_public_development_qa_diagnostic",
            "dataset_revision": REVISION, "development_sha256": import_report["local_artifact_sha256"]["development_diagnostic.jsonl"],
            "method": {"ranker": "BM25", "k1": K1, "b": B, "cutoffs": list(K),
                       "query": "claim text", "pool": "deduplicated sourced QA observations in eligible public development cases",
                       "relevance": "upstream QA attached to the query's own claim; other QA is unlabeled",
                       "question_mode": "fixed answer-only and question+answer presentations of same pool",
                       "tie_break": "deterministic content hash", "fitted_on_dev": False},
            **evaluate(rows),
            "limitations": ["Uses curator-created questions and answers; not open-web evidence retrieval.",
                            "Other cases may contain relevant evidence not labeled for the query.",
                            "Public dev cases are not blind; results are a retrieval diagnostic, not misinformation or NLI accuracy.",
                            "No training, no model checkpoint selection, no runtime change.",
                            "India slice uses supplied location metadata, not Hindi/Marathi coverage."],
            "production_model_changed": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--research-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--acknowledge-noncommercial", action="store_true", required=True)
    args = p.parse_args()
    if args.out.exists():
        p.error("Refusing to overwrite a prior report.")
    try:
        report = benchmark(args.research_dir)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (KeyError, TypeError, ValueError, OSError) as exc:
        p.exit(2, f"Benchmark stopped: {exc}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
