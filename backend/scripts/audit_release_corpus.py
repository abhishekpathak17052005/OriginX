"""Private, fail-closed intake for a new event-held-out OriginX NLI corpus.

No network, row text export, synthetic reviewer identities or model promotion.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import unicodedata

from import_averitec import canonical_url
from review_originx_dataset import load_dataset, valid_reviewer, DATA_MANIFEST_SHA, canonical
from release_gate_metrics import (
    LANGUAGES, LABELS, MIN_CAL_PER_LABEL, MIN_TEST_PER_LABEL,
    MIN_EVENT_GROUPS_PER_LANGUAGE, MIN_EVENT_GROUPS_PER_LABEL, THRESHOLDS,
)

PROTOCOL = "originx-private-release-corpus-v1"
ROOT = Path(__file__).resolve().parents[2]
SPLITS = ("calibration", "heldout")
MAX_ROWS = 4000
MAX_EXPOSURE = 20000
MAX_BYTES = 48 * 1024 * 1024
# Phase 21 pinned complete bounded AVeriTeC exposure inventory (not a holdout).
PUBLIC_EXPOSURE_ROWS = 12388
PUBLIC_EXPOSURE_DIGEST = "8d72a89d21bfcb2d90986302dd18fc83edef91a2b851623c5ed05dd1be218424"
REVIEW_FIELDS = {"reviewer_id","relation","source_fidelity","language_fidelity","independent","reviewed_date","rationale"}
ROW_FIELDS = {"id","event_id","family_id","language","split","premise","hypothesis","claim_url","evidence_urls","observed_date","rights_reference","reviews","adjudication"}
EXPOSURE_FIELDS = {"id","event_id","family_id","language","premise","hypothesis","source_urls"}
RELATIONS = (*LABELS, "cannot_determine")
QUALITY = ("verified","issue","uncertain")
MINIMA = {"calibration_pairs_per_language_label":MIN_CAL_PER_LABEL,"heldout_pairs_per_language_label":MIN_TEST_PER_LABEL,
          "calibration_event_groups_per_language":15,"calibration_event_groups_per_language_label":10,
          "heldout_event_groups_per_language":MIN_EVENT_GROUPS_PER_LANGUAGE,"heldout_event_groups_per_language_label":MIN_EVENT_GROUPS_PER_LABEL}


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def private_path(path):
    resolved=path.resolve()
    if resolved.is_relative_to(ROOT) and not (resolved.is_relative_to(ROOT/"review_work") or resolved.is_relative_to(ROOT/"research_work")):
        raise ValueError("Private corpus and release artifacts must stay under ignored review_work/ or research_work/, or outside the repository.")
    return resolved


def load_jsonl(path, limit):
    path=private_path(path)
    if not path.is_file() or path.stat().st_size>MAX_BYTES:
        raise ValueError("Missing or oversized private JSONL.")
    def unique(pairs):
        result={}
        for k,v in pairs:
            if k in result: raise ValueError("Duplicate JSON key.")
            result[k]=v
        return result
    rows=[]
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                if len(rows)>=limit or len(line)>30000:
                    raise ValueError("Private JSONL exceeds record limit.")
                rows.append(json.loads(line,object_pairs_hook=unique))
    return rows


def text(value, maximum):
    return isinstance(value,str) and bool(value.strip()) and len(value)<=maximum


def identifier(value):
    return isinstance(value,str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}",value) is not None


def iso_date(x):
    if not isinstance(x,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",x):
        return False
    try:
        return date.fromisoformat(x).isoformat()==x
    except ValueError:
        return False


def valid_opinion(r):
    return (isinstance(r,dict) and set(r)==REVIEW_FIELDS and valid_reviewer(r["reviewer_id"])
            and r["relation"] in RELATIONS and r["source_fidelity"] in QUALITY and r["language_fidelity"] in QUALITY
            and r["independent"] is True and iso_date(r["reviewed_date"]) and text(r["rationale"],1000))


def final_label(row):
    opinions=row["reviews"]; adjudication=row["adjudication"]
    if len(opinions)!=2:
        return None
    a,b=opinions
    def verified(r):
        return r["relation"] in LABELS and r["source_fidelity"]=="verified" and r["language_fidelity"]=="verified"
    if verified(a) and verified(b) and a["relation"]==b["relation"]:
        # Matching verified judgments are authoritative; gratuitous changes via adjudication are not accepted.
        if adjudication is not None:
            raise ValueError("Unexpected adjudication for verified consensus.")
        return a["relation"]
    return adjudication["relation"] if adjudication is not None and verified(adjudication) else None


def validate_row(row):
    if not isinstance(row,dict) or set(row)!=ROW_FIELDS:
        raise ValueError("Invalid private corpus record fields (no supplied gold label).")
    if not all(identifier(row[k]) for k in ("id","event_id","family_id")) or row["language"] not in LANGUAGES or row["split"] not in SPLITS:
        raise ValueError("Invalid corpus identity, language or split.")
    if not all(text(row[k],2000) for k in ("premise","hypothesis")) or not iso_date(row["observed_date"]) or not text(row["rights_reference"],500):
        raise ValueError("Missing claim/evidence, observed date or rights reference.")
    urls=row["evidence_urls"]
    if not canonical_url(row["claim_url"]) or not isinstance(urls,list) or not 1<=len(urls)<=5 or not all(canonical_url(u) for u in urls):
        raise ValueError("Require valid observed-claim and evidence URLs.")
    opinions=row["reviews"]; adjudication=row["adjudication"]
    if not isinstance(opinions,list) or len(opinions)>2 or not all(valid_opinion(r) for r in opinions):
        raise ValueError("Invalid first-pass review.")
    people={r["reviewer_id"] for r in opinions}
    if len(people)!=len(opinions):
        raise ValueError("First-pass reviewers must be distinct.")
    if adjudication is not None and (len(opinions)!=2 or not valid_opinion(adjudication) or adjudication["reviewer_id"] in people):
        raise ValueError("Adjudicator must be distinct and adjudicate two responses.")
    if any(r["reviewed_date"]<row["observed_date"] for r in opinions) or (adjudication is not None and adjudication["reviewed_date"]<max(r["reviewed_date"] for r in opinions)):
        raise ValueError("Review dates conflict with observation or first-pass dates.")
    return final_label(row)


def exposure_record(row):
    if (not isinstance(row,dict) or set(row)!=EXPOSURE_FIELDS or not all(identifier(row[k]) for k in ("id","event_id","family_id"))
        or row["language"] not in LANGUAGES or not all(text(row[k],2000) for k in ("premise","hypothesis"))
        or not isinstance(row["source_urls"],list) or not 1<=len(row["source_urls"])<=6 or not all(canonical_url(u) for u in row["source_urls"])):
        raise ValueError("Invalid declared exposure record.")
    return row


def known_v1():
    _,rows,sources=load_dataset()
    return [{"id":r["id"],"event_id":r["group_id"],"family_id":r["family_id"],"language":r["language"],
             "premise":r["premise"],"hypothesis":r["hypothesis"],
             "source_urls":[u for u in (sources[r["group_id"]]["source_url"],sources[r["group_id"]]["secondary_url"]) if u]}
            for r in rows.values()]


def words(s):
    s=unicodedata.normalize("NFKC",s).casefold()
    return tuple("".join(c if c.isalnum() or unicodedata.category(c).startswith("M") else " " for c in s).split())


def normalized(s):
    return " ".join(words(s))


def trigrams(s):
    w=words(s)
    return frozenset(zip(w,w[1:],w[2:]))


def overlap_audit(rows, exposure):
    # Compare only across partitions or with known exposure. Same-partition
    # evidence reuse is allowed, but translated family identity is audited.
    exact=defaultdict(set)
    postings=defaultdict(set)
    shingles=[]
    shingle_split=[]
    affected=defaultdict(set)
    def add(row,split,index):
        keys=[("event",row["event_id"]),("family",row["family_id"]),("record_id",row["id"])]
        urls=row.get("source_urls") or [row["claim_url"],*row["evidence_urls"]]
        keys.extend(("source_url",canonical_url(u)) for u in urls)
        for field in ("premise","hypothesis"):
            value=normalized(row[field])
            if value: keys.append(("exact_text",value))
        for key in set(keys):
            previous=exact[key]
            if any(other!=split for other in previous) and index is not None:
                affected[key[0]].add(index)
            previous.add(split)
        # A conservative local near-duplicate audit; not semantic linking.
        for field in ("premise","hypothesis"):
            s=trigrams(row[field])
            if len(s)<3: continue
            lang=row["language"]
            if index is not None:
                counts=Counter(j for gram in s for j in postings[(lang,gram)] if shingle_split[j]!=split)
                for j,intersection in counts.items():
                    union=len(s)+len(shingles[j])-intersection
                    if intersection/union>=.8:
                        affected["near_duplicate_text"].add(index)
                        break
            j=len(shingles); shingles.append(s); shingle_split.append(split)
            for gram in s: postings[(lang,gram)].add(j)
    for row in exposure: add(row,"exposure",None)
    for i,row in enumerate(sorted(rows,key=lambda r:(r["split"],r["id"]))): add(row,row["split"],i)
    return {key:len(values) for key,values in sorted(affected.items())}


def public_exposure_complete(rows):
    known = sorted((r for r in rows if r["id"].startswith("averitec-")), key=lambda r: r["id"])
    return len(known) == PUBLIC_EXPOSURE_ROWS and digest(known) == PUBLIC_EXPOSURE_DIGEST


def audit(rows, declared_exposure, *, include_v1=True):
    labels={}
    ids=set(); family_keys=set(); event_by_family={}; pairs=set(); event_by_claim_url={}
    for row in rows:
        label=validate_row(row)
        if row["id"] in ids or (row["family_id"],row["language"]) in family_keys:
            raise ValueError("Duplicate corpus ID or translated family language.")
        pair=(row["language"],normalized(row["premise"]),normalized(row["hypothesis"]))
        observed=canonical_url(row["claim_url"])
        if pair in pairs:
            raise ValueError("Duplicate normalized claim/evidence pair.")
        if observed in event_by_claim_url and event_by_claim_url[observed]!=row["event_id"]:
            raise ValueError("One observed-claim URL cannot inflate distinct event groups.")
        pairs.add(pair);event_by_claim_url[observed]=row["event_id"]
        ids.add(row["id"]);family_keys.add((row["family_id"],row["language"]))
        if row["family_id"] in event_by_family and event_by_family[row["family_id"]]!=row["event_id"]:
            raise ValueError("Claim family spans incompatible events.")
        event_by_family[row["family_id"]]=row["event_id"]
        labels[row["id"]]=label
    exposure=[exposure_record(r) for r in declared_exposure]
    if len({r["id"] for r in exposure})!=len(exposure):
        raise ValueError("Duplicate declared exposure ID.")
    builtin=known_v1() if include_v1 else []
    public_complete=public_exposure_complete(exposure) if include_v1 else None
    overlap=overlap_audit(rows,builtin+exposure) if rows else {}
    family_labels=defaultdict(set)
    for row in rows:
        label=labels[row["id"]]
        if label is not None: family_labels[row["family_id"]].add(label)
    conflicting_families=sum(len(x)>1 for x in family_labels.values())
    metrics={}
    deficits=[]
    for split in SPLITS:
        metrics[split]={}
        minimum=MIN_CAL_PER_LABEL if split=="calibration" else MIN_TEST_PER_LABEL
        for lang in LANGUAGES:
            accepted=[r for r in rows if r["split"]==split and r["language"]==lang and labels[r["id"]] is not None]
            counts=Counter(labels[r["id"]] for r in accepted)
            events={r["event_id"] for r in accepted}
            by_label={label:len({r["event_id"] for r in accepted if labels[r["id"]]==label}) for label in LABELS}
            metrics[split][lang]={"reviewed_rows":len(accepted),"label_counts":{label:counts[label] for label in LABELS},
                                  "event_groups":len(events),"event_groups_by_label":by_label}
            for label in LABELS:
                if counts[label]<minimum: deficits.append(f"{split}.{lang}.{label}.minimum_pairs")
                if by_label[label]<(MIN_EVENT_GROUPS_PER_LABEL if split=="heldout" else MINIMA["calibration_event_groups_per_language_label"]): deficits.append(f"{split}.{lang}.{label}.minimum_events")
            if len(events)<(MIN_EVENT_GROUPS_PER_LANGUAGE if split=="heldout" else MINIMA["calibration_event_groups_per_language"]): deficits.append(f"{split}.{lang}.minimum_events")
    blockers=[]
    unresolved=sum(label is None for label in labels.values())
    if not rows: blockers.append("no_fresh_corpus_records")
    if public_complete is False: blockers.append("missing_or_modified_pinned_averitec_exposure")
    if unresolved: blockers.append("unresolved_review_records")
    if overlap: blockers.append("detected_cross_split_or_exposure_overlap")
    if conflicting_families: blockers.append("inconsistent_translation_family_labels")
    if deficits: blockers.append("insufficient_language_label_event_coverage")
    return {"protocol":PROTOCOL,"status":"ready_to_seal" if not blockers else "blocked",
            "input_rows":len(rows),"self_attested_reviewed_rows":len(rows)-unresolved,"unresolved_rows":unresolved,
            "known_v1_exposure_rows":len(builtin),"declared_exposure_rows":len(exposure),
            "pinned_averitec_exposure_complete":public_complete,
            "overlap_affected_records_by_reason":overlap,"conflicting_translation_families":conflicting_families,
            "minima":MINIMA,"coverage":metrics,"deficits":deficits,"blockers":blockers,
            "limitations":["Distinct reviewer IDs, rights references and self-attestations are not identity, license or independence verification.",
                           "Exact and near-text, source URL, event/family and declared exposure audits cannot prove unseen events, all pretraining exposure or semantic independence.",
                           "No model fitting, labeling, source retrieval or promotion occurs during audit."]}, labels


def write_new(path,value):
    path=private_path(path)
    if path.exists(): raise ValueError("Refusing to overwrite prior artifact.")
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as out: json.dump(value,out,ensure_ascii=False,indent=2);out.write("\n")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus",type=Path,required=True);p.add_argument("--exposure",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    try:
        rows=load_jsonl(a.corpus,MAX_ROWS); exposure=load_jsonl(a.exposure,MAX_EXPOSURE)
        report,_=audit(rows,exposure)
        report["corpus_sha256"]=sha(a.corpus);report["declared_exposure_sha256"]=sha(a.exposure)
        report["known_v1_manifest_sha256"]=DATA_MANIFEST_SHA
        write_new(a.out,report)
        print(json.dumps({"status":report["status"],"input_rows":report["input_rows"],"reviewed_rows":report["self_attested_reviewed_rows"],"blockers":report["blockers"]}))
    except (ValueError,KeyError,TypeError,OSError) as exc:
        p.exit(2,f"Corpus audit stopped: {type(exc).__name__}; {exc}\n")

if __name__=="__main__":main()
