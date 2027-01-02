"""Authenticated, assignment-scoped human review endpoints."""
from typing import Literal
from fastapi import APIRouter, Query
from pydantic import Field, StrictBool

from app.routes.cases import Auth, connection, Strict
from app.services import case_store as store
from app.services import human_review as review

router=APIRouter(prefix="/cases/reviews",tags=["private human review"])


class Assignment(Strict):
    case_id: str = Field(min_length=32,max_length=32,pattern=r"^[a-f0-9]+$")
    document_id: str = Field(min_length=32,max_length=32,pattern=r"^[a-f0-9]+$")
    case_version: int = Field(ge=1,le=1_000_000,strict=True)
    start: int = Field(ge=0,le=25000,strict=True)
    end: int = Field(ge=1,le=25000,strict=True)
    language: Literal["en","hi","mr","other"]
    reviewer_a: str = Field(min_length=3,max_length=48)
    reviewer_b: str = Field(min_length=3,max_length=48)
    adjudicator: str = Field(min_length=3,max_length=48)
    authorized: StrictBool


class FirstPass(Strict):
    snapshot_sha256: str=Field(pattern=r"^[a-f0-9]{64}$")
    judgment: review.Judgment


class FinalPass(Strict):
    snapshot_sha256: str=Field(pattern=r"^[a-f0-9]{64}$")
    judgment: review.Adjudication


@router.get("/capabilities")
def capabilities(authorization: Auth=None):
    with connection(authorization) as (db,_,__):
        return {"status":"ready" if db.execute("PRAGMA user_version").fetchone()[0]==store.SCHEMA_VERSION else "migration_required",
                "max_tasks_per_case":review.MAX_TASKS_PER_CASE,"page_size":review.PAGE_SIZE}


@router.get("/tasks")
def tasks(authorization: Auth=None,offset: int=Query(0,ge=0,le=5000),case_id: str|None=Query(None,max_length=32)):
    with connection(authorization) as (db,user,_):
        db.execute("BEGIN")
        return review.queue(db,user["id"],offset,case_id)


@router.post("/tasks",status_code=201)
def create(payload: Assignment, authorization: Auth=None):
    with connection(authorization) as (db,user,_),store.transaction(db):
        if not payload.authorized:
            raise store.CaseError(422,"Explicit authorization to share the frozen excerpt is required.")
        return review.assign(db,user["id"],payload)


@router.get("/tasks/{task_id}")
def read(task_id: str,authorization: Auth=None):
    with connection(authorization) as (db,user,_):
        db.execute("BEGIN")
        return review.detail(db,user["id"],task_id)


@router.post("/tasks/{task_id}/first-pass")
def first_pass(task_id: str,payload: FirstPass,authorization: Auth=None):
    with connection(authorization) as (db,user,_),store.transaction(db):
        return review.submit(db,user["id"],task_id,payload.snapshot_sha256,payload.judgment.model_dump())


@router.post("/tasks/{task_id}/adjudicate")
def adjudicate(task_id: str,payload: FinalPass,authorization: Auth=None):
    with connection(authorization) as (db,user,_),store.transaction(db):
        return review.submit(db,user["id"],task_id,payload.snapshot_sha256,payload.judgment.model_dump(),adjudicate=True)


@router.delete("/tasks/{task_id}")
def revoke(task_id: str,authorization: Auth=None):
    with connection(authorization) as (db,user,_),store.transaction(db):
        return review.revoke(db,user["id"],task_id)


@router.get("/metrics/{case_id}")
def metrics(case_id: str,authorization: Auth=None):
    with connection(authorization) as (db,user,_):
        db.execute("BEGIN")
        return review.case_report(db,user["id"],case_id)


@router.get("/export/{case_id}")
def export(case_id: str,authorization: Auth=None):
    with connection(authorization) as (db,user,_):
        db.execute("BEGIN")
        return review.case_report(db,user["id"],case_id,export=True)
