"""Phase 20: actual local comparison on newly selected public NLI diagnostics.

Known pinned XNLI and IndicXNLI corpus versions; no new independent domain data
or model training, no raw cases/scores exported, no automatic promotion.
"""
from __future__ import annotations
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import unicodedata

import validate_nli as prior
import train_originx_nli as training
from benchmark_nli_regression import validate_artifact, infer, ADAPTER_SHA
from release_gate_metrics import evaluate_slice, no_regression, THRESHOLDS

PROTOCOL = "originx-release-public-diagnostic-v1"
CAL_PER_LABEL = 30
TEST_PER_LABEL = 60


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC",text).casefold().split())


def digest(value):
    return hashlib.sha256((PROTOCOL+"\0"+str(value)).encode()).hexdigest()


def identities(rows):
    return {(r["language"], normalized(r[field])) for r in rows for field in ("premise","hypothesis")}


def choose_new(candidates, previous):
    # Candidates are indivisible translation families; whole prompt/premise
    # groups belong to one partition via a fixed hash. Exact text from prior
    # selections and the opposite new partition is excluded in either role.
    prior_groups = {r["group"] for r in previous}
    prior_text = identities(previous)
    selected = {"calibration": [], "heldout": []}
    previous_ids = {r["id"] for r in previous}
    buckets = defaultdict(list)
    for family in candidates:
        ref=family[0]
        if ref["group"] in prior_groups or ref["id"] in previous_ids or identities(family) & prior_text:
            continue
        partition = "calibration" if int(digest("group:"+ref["group"])[:8],16)%10 < 4 else "heldout"
        buckets[partition,ref["label"]].append((digest("family:"+ref["id"]),family))
    cross=set(prior_text)
    for partition,n in (("calibration",CAL_PER_LABEL),("heldout",TEST_PER_LABEL)):
        for label in prior.LABELS:
            count=0
            for _,family in sorted(buckets[partition,label],key=lambda item:item[0]):
                if identities(family)&cross:
                    continue
                selected[partition].extend(family)
                count+=1
                if count==n:
                    break
            if count != n:
                raise ValueError("Insufficient disjoint diagnostic sample.")
        cross.update(identities(selected[partition]))
    if identities(selected["calibration"]) & identities(selected["heldout"]) or {r["group"] for r in selected["calibration"]}&{r["group"] for r in selected["heldout"]}:
        raise ValueError("New split overlap.")
    return selected


def select_xnli(path):
    old_cal,old_test,_=prior.select_xnli(path)
    translations=defaultdict(dict)
    for _,r in prior.read_csv(path,"\t"):
        if r["language"] not in {"en","hi"}:
            continue
        row=prior.make_pair(r["pairID"],r["promptID"],r["language"],r["gold_label"],r["sentence1"],r["sentence2"])
        if row["language"] in translations[row["id"]]: raise ValueError("Duplicate translation.")
        translations[row["id"]][row["language"]]=row
    pairs=[]
    for family in translations.values():
        if set(family)!={"en","hi"} or len({(r["group"],r["label"]) for r in family.values()})!=1:
            raise ValueError("Invalid translation family.")
        pairs.append([family["en"],family["hi"]])
    split=choose_new(pairs,old_cal+old_test)
    return split


def select_marathi(path):
    old,_,_=prior.select_indic_mr(path)
    # The translated corpus does not carry XNLI prompt IDs. Use exact
    # normalized Marathi premise fingerprints as conservative local groups.
    def group(row):
        return hashlib.sha256(normalized(row["premise"]).encode()).hexdigest()
    old=[{**r,"group":group(r)} for r in old]
    raw=json.loads(path.read_text(encoding="utf-8"))["test"]
    families=[]
    seen=set()
    for i,item in enumerate(raw,1):
        row=prior.make_pair(str(i),str(i),"mr",("entailment","neutral","contradiction")[item["label"]],item["premise"],item["hypothesis"])
        key=(normalized(row["premise"]),normalized(row["hypothesis"]))
        if key in seen:
            continue
        seen.add(key)
        families.append([{**row,"group":group(row)}])
    return choose_new(families,old)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--xnli-test",type=Path,required=True)
    p.add_argument("--indic-mr",type=Path,required=True)
    p.add_argument("--base",type=Path,required=True)
    p.add_argument("--adapter",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.out.exists(): p.error("New output path required.")
    if prior.file_sha(a.xnli_test)!=prior.DATASET_SHA256["xnli_test"] or prior.file_sha(a.indic_mr)!=prior.DATASET_SHA256["indic_mr"]:
        p.error("Pinned input fingerprint mismatch.")
    os.environ["HF_HUB_OFFLINE"]="1"
    os.environ["TRANSFORMERS_OFFLINE"]="1"
    import torch
    from transformers import AutoTokenizer,AutoModelForSequenceClassification
    from safetensors.torch import load_file
    torch.set_num_threads(2)
    torch.manual_seed(42)
    torch.use_deterministic_algorithms(True)
    training.verify_base(a.base)
    artifact=validate_artifact(a.adapter)
    x=select_xnli(a.xnli_test); m=select_marathi(a.indic_mr)
    groups={f"{language}_{part}":[r for r in (x[part] if language!="mr" else m[part]) if r["language"]==language]
            for language in ("en","hi","mr") for part in ("calibration","heldout")}
    tokenizer=AutoTokenizer.from_pretrained(str(a.base),local_files_only=True,trust_remote_code=False)
    model=AutoModelForSequenceClassification.from_pretrained(str(a.base),local_files_only=True,trust_remote_code=False,use_safetensors=True).to("cpu").eval()
    results={}
    for name in ("frozen","adapted"):
        if name=="adapted":
            params=training.attach(model,torch)
            training.restore_adapter(params,load_file(str(artifact)),torch)
        scores={k:infer(model,tokenizer,rows,torch) for k,rows in groups.items()}
        results[name]={lang:evaluate_slice(groups[f"{lang}_calibration"],scores[f"{lang}_calibration"],groups[f"{lang}_heldout"],scores[f"{lang}_heldout"])
                       for lang in ("en","hi","mr")}
        print("Completed",name,{k:v["passes_metrics"] for k,v in results[name].items()},flush=True)
    regressions={lang:no_regression(results["frozen"][lang],results["adapted"][lang]) for lang in ("en","hi","mr")}
    report={
        "protocol":PROTOCOL,"status":"completed_actual_public_diagnostic",
        "input_sha256":{k:prior.DATASET_SHA256[k] for k in ("xnli_test","indic_mr")},
        "selection_sha256":{k:digest(json.dumps([(r["group"],r["id"],r["language"]) for r in v])) for k,v in groups.items()},
        "rows":{k:len(v) for k,v in groups.items()},
        "model":{"id":prior.MODEL,"revision":prior.REVISION,"weights_sha256":training.WEIGHTS_SHA,"adapter_sha256":ADAPTER_SHA},
        "method":{"new_selection":"Prior selected groups, IDs and normalized sentences excluded within each language/corpus; new calibration and heldout groups isolated.",
                  "calibration":"Fixed per-language temperature grid using disjoint calibration groups; heldout not used for calibration.",
                  "marathi":"Machine-translated local normalized-premise group; cross-language overlap cannot be ruled out.",
                  "gate":{"top_score":.85,"margin":.20},"thresholds":THRESHOLDS},
        "models":results,"adapted_vs_frozen":regressions,
        "decision":"research_only_no_promotion","production_model_changed":False,
        "limitations":["Public NLI labels are upstream sentence-pair labels, not independently reviewed misinformation evidence.",
                       "Within-corpus prior sample/group and exact-text exclusion is not a proof of pretraining independence or event isolation.",
                       "Marathi translations are not independently annotated Marathi and may overlap XNLI across languages.",
                       "Both artifacts are unchanged. Model calibration temperatures are research diagnostics only; no production threshold or model switch."],
    }
    a.out.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")

if __name__=="__main__":main()
