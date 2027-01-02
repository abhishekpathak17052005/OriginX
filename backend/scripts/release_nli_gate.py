"""Seal a reviewed private holdout and evaluate local candidate weights, never deploy.

The seal binds files and policy, not the truth of attestations or custody.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re

from audit_release_corpus import (
    audit, load_jsonl, private_path, write_new, sha, digest, MAX_ROWS,
    MAX_EXPOSURE, DATA_MANIFEST_SHA, MINIMA, PROTOCOL as CORPUS_PROTOCOL,
)
from release_gate_metrics import LANGUAGES, THRESHOLDS, evaluate_slice, no_regression, external_raw_screen
from benchmark_nli_regression import external_cases, EXTERNAL
import validate_nli as prior
import train_originx_nli as training
from app.services.local_nli import verify_manifest_files, score_pairs, NliUnavailable

PROTOCOL = "originx-nli-release-gate-v1"
ATTESTATIONS = ("rights_and_distinct_independent_reviewers", "complete_known_exposure_inventory",
                "candidate_and_policy_frozen_before_holdout_inference")


def model_identity(directory, *, frozen=False):
    directory=directory.resolve()
    path=directory/"originx-nli.json"
    if not path.is_file() or path.is_symlink() or path.stat().st_size>128*1024:
        raise ValueError("Invalid local model manifest.")
    m=json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(m,dict) or not isinstance(m.get("model"),str) or not 1<=len(m["model"])<=200
        or not isinstance(m.get("revision"),str) or not re.fullmatch(r"[0-9a-f]{40}",m["revision"])
        or not isinstance(m.get("files"),dict) or not m["files"]
        or set(m.get("id2label",{}))!={"0","1","2"} or set(m["id2label"].values())!=set(prior.LABELS)):
        raise ValueError("A full inventoried local three-label safetensors model is required.")
    verify_manifest_files(directory,m)
    if frozen:
        training.verify_base(directory)
    return {"model":m["model"],"revision":m["revision"],"manifest_sha256":sha(path),
            "inventory_sha256":digest(m["files"])}


def get_corpus(corpus,exposure):
    rows=load_jsonl(corpus,MAX_ROWS); known=load_jsonl(exposure,MAX_EXPOSURE)
    report,labels=audit(rows,known)
    return rows,labels,report


def build_seal(corpus,exposure,base,candidate,attestations):
    if attestations!={k:True for k in ATTESTATIONS}:
        raise ValueError("Explicit coordinator attestations required.")
    rows,labels,report=get_corpus(corpus,exposure)
    # Never inspect or infer model predictions until the data audit clears.
    if report["status"]!="ready_to_seal":
        raise ValueError("Private domain release corpus is blocked; run its audit and resolve all deficits.")
    return {"protocol":PROTOCOL,"corpus_protocol":CORPUS_PROTOCOL,
            "corpus_sha256":sha(corpus),"exposure_sha256":sha(exposure),"known_v1_manifest_sha256":DATA_MANIFEST_SHA,
            "audit_sha256":digest(report),"thresholds":THRESHOLDS,"data_minima":MINIMA,
            "external_input_sha256":prior.DATASET_SHA256,
            "baseline":model_identity(base,frozen=True),"candidate":model_identity(candidate),
            "attestations":attestations,"state":"sealed_for_research_evaluation_not_deployment"}


def infer_rows(directory,identity,rows,*,frozen=False):
    os.environ["EVIDENCE_NLI_MODEL_DIR"]=str(directory.resolve())
    os.environ["HF_HUB_OFFLINE"]="1";os.environ["TRANSFORMERS_OFFLINE"]="1"
    scores=[]
    for row in rows:
        result=score_pairs(row["hypothesis"],[row["premise"]],require_frozen=frozen)
        if (result.get("model"),result.get("revision"))!=(identity["model"],identity["revision"]) or len(result.get("rows",[]))!=1:
            raise ValueError("Model identity or prediction count differs from the seal.")
        score=result["rows"][0]["scores"]
        scores.append(score)
    return scores


def evaluate(corpus,exposure,base,candidate,seal_path,xnli,nan,mr):
    seal_path=private_path(seal_path)
    if not seal_path.is_file() or seal_path.stat().st_size>128*1024:
        raise ValueError("Invalid private seal file.")
    seal=json.loads(seal_path.read_text(encoding="utf-8"))
    expected=build_seal(corpus,exposure,base,candidate,seal.get("attestations"))
    if seal!=expected:
        raise ValueError("Seal differs from current corpus, inventory or gate policy.")
    external=external_cases(xnli,nan,mr)
    rows,labels,audited=get_corpus(corpus,exposure)
    rows=[{"label":labels[r["id"]],**r} for r in rows]
    grouped={f"{lang}_{split}":[r for r in rows if r["language"]==lang and r["split"]==split]
             for lang in LANGUAGES for split in ("calibration","heldout")}
    import torch
    torch.set_num_threads(2)
    all_scores={}
    results={}
    for name,directory in (("baseline",base),("candidate",candidate)):
        score_sets={k:infer_rows(directory,seal[name],v,frozen=name=="baseline") for k,v in grouped.items()}
        results[name]={lang:evaluate_slice(grouped[f"{lang}_calibration"],score_sets[f"{lang}_calibration"],grouped[f"{lang}_heldout"],score_sets[f"{lang}_heldout"]) for lang in LANGUAGES}
        all_scores[name]={k:infer_rows(directory,seal[name],external[k],frozen=name=="baseline") for k in EXTERNAL}
    regression={lang:no_regression(results["baseline"][lang],results["candidate"][lang]) for lang in LANGUAGES}
    external_screen={k:external_raw_screen(external[k],all_scores["baseline"][k],all_scores["candidate"][k]) for k in EXTERNAL}
    passed=(all(r["passes_metrics"] for r in results["candidate"].values())
            and all(all(checks.values()) for checks in regression.values())
            and all(all(result["checks"].values()) for result in external_screen.values()))
    # Reconfirm sealed inputs after inference, before generating an eligible result.
    if seal!=build_seal(corpus,exposure,base,candidate,seal["attestations"]):
        raise ValueError("Sealed inputs changed during evaluation.")
    return {"protocol":PROTOCOL,"seal_sha256":sha(seal_path),"candidate":seal["candidate"],
            "baseline":seal["baseline"],"corpus_audit":audited,"thresholds":THRESHOLDS,
            "domain_results":results,"domain_regression":regression,"external_regression":external_screen,
            "status":"eligible_for_manual_release_review" if passed else "blocked_by_model_metrics",
            "production_model_changed":False,
            "limitations":["Eligibility is a research screen, not proof of truthful fact-checking or independent review.",
                           "The custodian must verify source rights, reviewer identities, heldout custody, deployment safety and external provider quality.",
                           "No auto-promote operation exists; semantic review remains pinned to the reviewed frozen artifact."]}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    for command in ("seal","evaluate"):
        s=sub.add_parser(command)
        for field in ("corpus","exposure","base","candidate","out"):
            s.add_argument("--"+field,type=Path,required=True)
        if command=="seal":
            for key in ATTESTATIONS:
                s.add_argument("--acknowledge-"+key.replace("_","-"),action="store_true",required=True)
        else:
            for field in ("seal","xnli-test","nan","indic-mr"):
                s.add_argument("--"+field,type=Path,required=True)
    a=p.parse_args()
    try:
        out=private_path(a.out)
        if out.exists(): raise ValueError("New output path required.")
        if a.command=="seal":
            attested={k:getattr(a,"acknowledge_"+k) for k in ATTESTATIONS}
            report=build_seal(a.corpus,a.exposure,a.base,a.candidate,attested)
        else:
            report=evaluate(a.corpus,a.exposure,a.base,a.candidate,a.seal,a.xnli_test,a.nan,a.indic_mr)
        write_new(out,report)
        print(json.dumps({"status":report.get("status",report.get("state")),"production_model_changed":False}))
    except (ValueError,TypeError,KeyError,OSError,NliUnavailable) as exc:
        p.exit(2,f"Release gate blocked: {type(exc).__name__}; {exc}\n")

if __name__=="__main__":main()
