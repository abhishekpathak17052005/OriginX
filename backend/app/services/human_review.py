"""Private, account-separated, blind first-pass review over frozen case excerpts."""
from collections import Counter
from typing import Literal
import json
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.services import case_store as store
from app.services.contextual_reasoning import contextual_pair
from app.services.investigation_agent import valid_text
from app.services.evidence_context import fingerprint

MAX_TASKS_PER_CASE = 12
PAGE_SIZE = 40
VERSION = "private-human-review-v1"
RELATIONS = ("entailment","contradiction","neutral","cannot_determine")
FINAL_STATES = {"consensus_retain","adjudicated_retain","adjudicated_exclude"}
RETAIN_STATES = {"consensus_retain","adjudicated_retain"}
LIMITATIONS = [
    "Distinct authenticated accounts and self-attestations do not prove distinct qualified humans or genuine independence.",
    "First-pass reviewers see only the assigned excerpt and source metadata, not peer answers or automatic outputs. The adjudicator sees both locked judgments only, never an automatic suggestion.",
    "A text-relation judgment is not the truth of the claim. Source and language fidelity are self-attested; ambiguous or unverified records cannot be retained.",
    "Rule comparison treats insufficient as abstention, never as human neutral. Agreement and conditional directional accuracy are not a factual accuracy estimate.",
    "Exports are private self-attested candidates, not a sealed fresh corpus, training permission, or model promotion. Independent rights, event/split leakage, custody and expert qualification checks remain required.",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Dimensions(Strict):
    entity: Literal["aligned","mismatch","uncertain","not_applicable"]
    date: Literal["aligned","mismatch","uncertain","not_applicable"]
    number: Literal["aligned","mismatch","uncertain","not_applicable"]
    quotation: Literal["aligned","mismatch","uncertain","not_applicable"]


class Judgment(Strict):
    relation: Literal["entailment","contradiction","neutral","cannot_determine"]
    source_fidelity: Literal["verified","issue","uncertain"]
    language_fidelity: Literal["verified","issue","uncertain"]
    clarity: Literal["clear","ambiguous"]
    dimensions: Dimensions
    rationale: str = Field(min_length=10,max_length=2000)
    independent: Literal[True]

    @model_validator(mode="before")
    @classmethod
    def strict_attestation(cls, data):
        if not isinstance(data,dict) or data.get("independent") is not True:
            raise ValueError("Explicit independent-review attestation is required.")
        return data


class Adjudication(Judgment):
    decision: Literal["retain","exclude"]


def require_schema(db):
    if db.execute("PRAGMA user_version").fetchone()[0] != store.SCHEMA_VERSION:
        raise store.CaseError(503,"Human review requires operator migration. Existing private cases remain available.")


def _verified_json(raw,digest):
    try:
        if store.text_hash(raw)!=digest:
            raise ValueError("hash")
        return json.loads(raw)
    except (ValueError,TypeError,UnicodeError):
        raise store.CaseError(409,"Review snapshot or judgment fingerprint mismatch.") from None


def _snapshot(case,doc,record,start,end,language):
    body=record["body"]
    if not 0<=start<end<=len(body) or end-start>2000 or not body[start:end].strip() or not valid_text(body[start:end]) or not valid_text(case["claim"]):
        raise store.CaseError(422,"Choose a nonblank exact excerpt of at most 2,000 Unicode code points.")
    return {"case_id":case["id"],"document_id":doc["id"],"claim":case["claim"],"passage":body[start:end],
            "start":start,"end":end,"body_sha256":doc["body_sha256"],"language":language,
            "source":{k:record[k] for k in ("url","title","publisher","author","published_at","modified_at","role")}}


def _load_snapshot(db,task):
    saved=_verified_json(task["snapshot"],task["snapshot_sha256"])
    case=db.execute("SELECT id,claim FROM cases WHERE id=?",(task["case_id"],)).fetchone()
    doc=db.execute("SELECT id,data,body_sha256 FROM documents WHERE id=? AND case_id=?",(task["document_id"],task["case_id"])).fetchone()
    if not case or not doc or not isinstance(saved,dict):
        raise store.CaseError(409,"Review source no longer available.")
    try:
        if saved["language"] not in {"en","hi","mr","other"}:
            raise ValueError("language")
        expected=_snapshot(case,doc,store.verified_document(doc),saved["start"],saved["end"],saved["language"])
        if expected!=saved:
            raise ValueError("snapshot")
    except (KeyError,TypeError,ValueError,store.CaseError):
        raise store.CaseError(409,"Review snapshot no longer matches the saved source.") from None
    return saved


def assign(db,owner,payload):
    require_schema(db)
    case=store.scoped_case(db,owner,payload.case_id)
    store.ensure_editable(case,payload.case_version)
    doc=db.execute("SELECT id,data,body_sha256 FROM documents WHERE id=? AND case_id=?",(payload.document_id,payload.case_id)).fetchone()
    if not doc:
        raise store.CaseError(404,"Document not found.")
    names=[store.username(n) for n in (payload.reviewer_a,payload.reviewer_b,payload.adjudicator)]
    accounts=[db.execute("SELECT id FROM users WHERE username=?",(name,)).fetchone() for name in names]
    if any(a is None for a in accounts) or len(set(names))!=3 or any(a["id"]==owner for a in accounts):
        raise store.CaseError(422,"Assign three distinct existing analyst accounts other than the owner.")
    if db.execute("SELECT count(*) FROM review_tasks WHERE case_id=?",(case["id"],)).fetchone()[0]>=MAX_TASKS_PER_CASE:
        raise store.CaseError(409,"Review assignment limit reached.")
    snapshot=_snapshot(case,doc,store.verified_document(doc),payload.start,payload.end,payload.language)
    raw=store.dump(snapshot)
    digest=store.text_hash(raw)
    for existing in db.execute("SELECT snapshot,snapshot_sha256 FROM review_tasks WHERE case_id=?",(case["id"],)):
        prior=_verified_json(existing["snapshot"],existing["snapshot_sha256"])
        if fingerprint(prior["passage"])==fingerprint(snapshot["passage"]):
            raise store.CaseError(409,"This normalized claim–passage pair is already assigned in this case.")
    tid=uuid4().hex
    db.execute("INSERT INTO review_tasks VALUES(?,?,?,?,?,?,?,?,?)",
               (tid,case["id"],doc["id"],*(a["id"] for a in accounts),raw,digest,store.now()))
    store.event(db,case["id"],"review_assigned",doc["id"])
    return detail(db,owner,tid)


def _role(task,user):
    if task["owner_id"]==user:
        return "owner"
    if task["reviewer_a"]==user:
        return "reviewer_a"
    if task["reviewer_b"]==user:
        return "reviewer_b"
    if task["adjudicator"]==user:
        return "adjudicator"
    return None


def _task(db,user,tid):
    require_schema(db)
    task=db.execute("""SELECT t.*,c.owner_id,c.state AS case_state,c.expires_at FROM review_tasks t
      JOIN cases c ON c.id=t.case_id WHERE t.id=? AND c.expires_at>?""",(tid,store.now())).fetchone()
    if not task or not _role(task,user):
        raise store.CaseError(404,"Review assignment not found.")
    return task,_role(task,user)


def _judgments(db,task):
    found={}
    for record in db.execute("SELECT * FROM review_judgments WHERE task_id=?",(task["id"],)):
        role=record["role"]
        raw=_verified_json(record["data"],record["data_sha256"])
        if record["reviewer_id"]!=task[role]:
            raise store.CaseError(409,"Review assignment integrity mismatch.")
        try:
            parsed=(Adjudication if role=="adjudicator" else Judgment).model_validate(raw).model_dump()
        except ValidationError:
            raise store.CaseError(409,"Invalid saved review judgment.") from None
        found[role]={"judgment":parsed,"submitted_at":record["created_at"],"reviewer_id":record["reviewer_id"]}
    return found


def retainable(j):
    return j["relation"]!="cannot_determine" and j["source_fidelity"]==j["language_fidelity"]=="verified" and j["clarity"]=="clear" and "uncertain" not in j["dimensions"].values()


def outcome(rows):
    a=rows.get("reviewer_a")
    b=rows.get("reviewer_b")
    adjud=rows.get("adjudicator")
    if not a or not b:
        if adjud:
            raise store.CaseError(409,"Invalid adjudication sequence.")
        return "waiting_first_pass",None
    x,y=a["judgment"],b["judgment"]
    agreed=retainable(x) and retainable(y) and x["relation"]==y["relation"] and x["dimensions"]==y["dimensions"]
    if agreed:
        if adjud:
            raise store.CaseError(409,"Consensus must not be overwritten.")
        return "consensus_retain",x
    if adjud:
        j=adjud["judgment"]
        if j["decision"]=="retain":
            if not retainable(j):
                raise store.CaseError(409,"Adjudication does not meet retention criteria.")
            return "adjudicated_retain",j
        return "adjudicated_exclude",None
    return "needs_adjudication",None


def _blind(rows):
    return [{"role":key,"judgment":rows[key]["judgment"],"submitted_at":rows[key]["submitted_at"]}
            for key in ("reviewer_a","reviewer_b","adjudicator") if key in rows]


def detail(db,user,tid):
    task,role=_task(db,user,tid)
    rows=_judgments(db,task)
    state,final=outcome(rows)
    # Third account cannot access claim or source before both first passes lock.
    visible=role!="adjudicator" or state=="needs_adjudication" or "adjudicator" in rows
    value={"id":tid,"role":role,"state":state,"case_state":task["case_state"],"expires_at":task["expires_at"],
           "created_at":task["created_at"],"submitted_count":int("reviewer_a" in rows)+int("reviewer_b" in rows),
           "snapshot":_load_snapshot(db,task) if visible else None,
           "snapshot_sha256":task["snapshot_sha256"] if visible else None,
           "own_judgment":rows[role]["judgment"] if role in rows else None,
           "first_pass":[], "final":None, "assignments":None, "case_id":task["case_id"] if role=="owner" else None}
    if role=="owner":
        value["assignments"]={k:db.execute("SELECT username FROM users WHERE id=?",(task[k],)).fetchone()[0]
                              for k in ("reviewer_a","reviewer_b","adjudicator")}
        if state in FINAL_STATES:
            value["first_pass"]=_blind(rows)
            value["final"]=final
    elif role=="adjudicator" and visible:
        value["first_pass"]=_blind(rows)
        value["final"]=final if "adjudicator" in rows else None
    return value


def queue(db,user,offset=0,case_id=None):
    require_schema(db)
    if case_id:
        store.scoped_case(db,user,case_id)
    conditions="c.expires_at>? AND (c.owner_id=? OR t.reviewer_a=? OR t.reviewer_b=? OR t.adjudicator=?)"
    values=[store.now(),user,user,user,user]
    if case_id:
        conditions+=" AND c.id=? AND c.owner_id=?"
        values.extend([case_id,user])
    tasks=db.execute(f"""SELECT t.*,c.owner_id,c.state AS case_state,c.expires_at FROM review_tasks t JOIN cases c ON c.id=t.case_id
      WHERE {conditions} ORDER BY t.created_at DESC,t.id DESC LIMIT ? OFFSET ?""",(*values,PAGE_SIZE+1,offset)).fetchall()
    items=[]
    for t in tasks[:PAGE_SIZE]:
        rows=_judgments(db,t)
        state,_=outcome(rows)
        role=_role(t,user)
        items.append({"id":t["id"],"role":role,"state":state,"case_id":t["case_id"] if role=="owner" else None,
                      "case_state":t["case_state"],"created_at":t["created_at"],"expires_at":t["expires_at"],
                      "submitted_count":int("reviewer_a" in rows)+int("reviewer_b" in rows),
                      "own_submitted":role in rows})
    return {"items":items,"next_offset":offset+PAGE_SIZE if len(tasks)>PAGE_SIZE else None}


def submit(db,user,tid,digest,judgment,adjudicate=False):
    task,role=_task(db,user,tid)
    if task["case_state"]=="closed":
        raise store.CaseError(409,"Case closed; the owner must reopen it before new reviews.")
    rows=_judgments(db,task)
    state,_=outcome(rows)
    if digest!=task["snapshot_sha256"]:
        raise store.CaseError(409,"Review snapshot changed. Refresh the assignment.")
    _load_snapshot(db,task)
    if adjudicate:
        if role!="adjudicator" or state!="needs_adjudication":
            raise store.CaseError(409,"Adjudication is not available for this account or state.")
        if judgment["decision"]=="retain" and not retainable(judgment):
            raise store.CaseError(422,"Retain requires a clear relation, verified source and language fidelity and no uncertain scope dimensions.")
    elif role not in {"reviewer_a","reviewer_b"} or state!="waiting_first_pass":
        raise store.CaseError(409,"First-pass submission is not available for this account or state.")
    if role in rows:
        raise store.CaseError(409,"Review already submitted and locked.")
    rationale=judgment["rationale"]
    if not valid_text(rationale) or len(rationale.strip())<10:
        raise store.CaseError(422,"Provide an independent rationale of at least 10 characters.")
    judgment={**judgment,"rationale":rationale.strip()}
    raw=store.dump(judgment)
    db.execute("INSERT INTO review_judgments VALUES(?,?,?,?,?,?)",
               (tid,role,user,raw,store.text_hash(raw),store.now()))
    store.event(db,task["case_id"],"review_adjudicated" if adjudicate else "review_first_pass_locked",task["document_id"])
    return detail(db,user,tid)


def revoke(db,user,tid):
    task,role=_task(db,user,tid)
    if role!="owner":
        raise store.CaseError(404,"Review assignment not found.")
    db.execute("DELETE FROM review_tasks WHERE id=?",(tid,))
    store.event(db,task["case_id"],"review_revoked",task["document_id"])
    return {"status":"deleted"}


def case_report(db,owner,case_id,export=False):
    require_schema(db)
    store.scoped_case(db,owner,case_id)
    tasks=db.execute("SELECT * FROM review_tasks WHERE case_id=? ORDER BY created_at,id",(case_id,)).fetchall()
    states=Counter()
    matrix=Counter()
    pair_counts=Counter()
    candidates=[]
    dimensions=Counter()
    for t in tasks:
        snapshot=_load_snapshot(db,t)
        rows=_judgments(db,t)
        state,final=outcome(rows)
        states[state]+=1
        if "reviewer_a" in rows and "reviewer_b" in rows:
            a,b=(rows[k]["judgment"] for k in ("reviewer_a","reviewer_b"))
            pair_counts[(a["relation"],b["relation"])]+=1
            for k in a["dimensions"]:
                dimensions[k+"_paired"]+=1
                dimensions[k+"_agreement"]+=a["dimensions"][k]==b["dimensions"][k]
        if state not in RETAIN_STATES:
            continue
        rule=contextual_pair(snapshot["claim"],snapshot["passage"])
        matrix[(final["relation"],rule["label"])]+=1
        candidates.append({"id":t["id"],"snapshot":snapshot,"snapshot_sha256":t["snapshot_sha256"],
                           "outcome":state,"final_judgment":final,"reviews":[{"role":k,**rows[k]} for k in ("reviewer_a","reviewer_b","adjudicator") if k in rows],
                           "rule_candidate":rule["label"]})
    n=sum(pair_counts.values())
    agreed=sum(v for (a,b),v in pair_counts.items() if a==b)
    expected=sum(sum(v for (a,_),v in pair_counts.items() if a==x)*sum(v for (_,b),v in pair_counts.items() if b==x) for x in RELATIONS)/(n*n) if n else None
    raw=agreed/n if n else None
    kappa=(raw-expected)/(1-expected) if n and expected<1 else None
    directional=sum(v for (_,rule),v in matrix.items() if rule!="insufficient")
    correct=matrix[("entailment","support_candidate")]+matrix[("contradiction","contradiction_candidate")]
    metrics={"version":VERSION,"tasks":len(tasks),"states":dict(states),"paired":n,"relation_agreement":raw,"cohen_kappa":kappa,
             "dimension_agreement":dict(dimensions),"retained":len(candidates),
             "rule_comparison":{"directional":directional,"correct_directional":correct,"wrong_directional":directional-correct,
                                "abstained":len(candidates)-directional,
                                "missed_directional":matrix[("entailment","insufficient")]+matrix[("contradiction","insufficient")],
                                "directional_on_neutral":matrix[("neutral","support_candidate")]+matrix[("neutral","contradiction_candidate")],
                                "opposite_directional":matrix[("entailment","contradiction_candidate")]+matrix[("contradiction","support_candidate")],
                                "matrix":[{"human_relation":a,"rule_candidate":b,"count":v} for (a,b),v in sorted(matrix.items()) if v]},
             "export_ready":bool(candidates) and all(s in FINAL_STATES for s in states),"limitations":LIMITATIONS}
    if export:
        if not metrics["export_ready"]:
            raise store.CaseError(409,"Resolve every active assignment and retain at least one candidate before export.")
        return {"format":VERSION,"status":"self_attested_candidates_not_promoted","case_id":case_id,"metrics":metrics,"candidates":candidates}
    return metrics
