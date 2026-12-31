"""Private, authenticated case workflow. Public analysis endpoints remain stateless."""
from contextlib import contextmanager
from typing import Annotated, Literal
from uuid import uuid4
import json

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.routes.analysis import ProvenanceDocument
from app.services import case_store as store
from app.services.evidence_graph import citation_url
from app.services.source_provenance import build_provenance

router = APIRouter(prefix="/cases", tags=["private investigations"])
Auth = Annotated[str | None, Header(alias="Authorization")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Strict):
    username: str = Field(max_length=48)
    password: str = Field(max_length=256)


class CreateCase(Strict):
    title: str = Field(min_length=1, max_length=150)
    claim: str = Field(min_length=1, max_length=2000)
    retention_days: Literal[7, 30, 90] = 30
    authorized: Literal[True]


class ChangeCase(Strict):
    title: str = Field(min_length=1, max_length=150)
    notes: str = Field(max_length=4000)
    state: Literal["open", "in_review", "closed"]
    version: int = Field(ge=1, le=1_000_000)


class Version(Strict):
    version: int = Field(ge=1, le=1_000_000)


class AddDocument(Version):
    document: ProvenanceDocument
    authorized: Literal[True]


@contextmanager
def connection(authorization=None, *, authenticated=True):
    try:
        with store.database() as db:
            user, digest = store.authenticate(db, authorization) if authenticated else (None, None)
            yield db, user, digest
    except store.CaseError as exc:
        raise HTTPException(exc.status, str(exc), headers={"WWW-Authenticate": "Bearer"} if exc.status == 401 else None) from None


def _text(value: str, *, blank=False) -> str:
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise store.CaseError(422, "Invalid text encoding.") from None
    if (not blank and not value.strip()) or "\x00" in value:
        raise store.CaseError(422, "Provide valid nonblank text.")
    return value.strip()


@router.get("/capabilities")
def capabilities():
    return {"status": "configured_not_verified" if store.configured() else "disabled",
            "max_cases": store.MAX_CASES, "max_documents_per_case": store.MAX_DOCUMENTS,
            "retention_options_days": [7, 30, 90]}


@router.post("/session/login")
def login(payload: Login):
    with connection(authenticated=False) as (db, _, __):
        return store.login(db, payload.username, payload.password)


@router.get("/session")
def session(authorization: Auth = None):
    with connection(authorization) as (_, user, __):
        return {"username": user["username"], "expires_at": user["expires_at"]}


@router.post("/session/logout")
def logout(authorization: Auth = None):
    with connection(authorization) as (db, user, digest), store.transaction(db):
        db.execute("DELETE FROM sessions WHERE token_hash=? AND user_id=?", (digest, user["id"]))
        return {"status": "signed_out"}


@router.get("")
def list_cases(authorization: Auth = None):
    with connection(authorization) as (db, user, _):
        return {"cases": store.list_cases(db, user["id"])}


@router.post("", status_code=201)
def create_case(payload: CreateCase, authorization: Auth = None):
    with connection(authorization) as (db, user, _), store.transaction(db):
        owner = user["id"]
        title, claim = _text(payload.title), _text(payload.claim)
        stamp = store.now()
        db.execute("DELETE FROM cases WHERE owner_id=? AND expires_at<=?", (owner, stamp))
        if db.execute("SELECT count(*) FROM cases WHERE owner_id=?", (owner,)).fetchone()[0] >= store.MAX_CASES:
            raise store.CaseError(409, "Investigation limit reached. Delete an existing case first.")
        case_id = uuid4().hex
        db.execute("INSERT INTO cases(id,owner_id,title,claim,state,created_at,updated_at,expires_at) VALUES(?,?,?,?,?,?,?,?)",
                   (case_id, owner, title, claim, "open", stamp, stamp, stamp + payload.retention_days * 86400))
        store.event(db, case_id, "case_created")
        return store.detail(db, owner, case_id)


@router.get("/{case_id}")
def read_case(case_id: str, authorization: Auth = None):
    with connection(authorization) as (db, user, _):
        # Consistent read snapshot: detail includes multiple tables, no torn reports.
        db.execute("BEGIN")
        return store.detail(db, user["id"], case_id)


@router.patch("/{case_id}")
def update_case(case_id: str, payload: ChangeCase, authorization: Auth = None):
    with connection(authorization) as (db, user, _), store.transaction(db):
        owner = user["id"]
        row = store.scoped_case(db, owner, case_id)
        if row["version"] != payload.version:
            raise store.CaseError(409, "Investigation changed. Refresh and retry.")
        title, notes = _text(payload.title), _text(payload.notes, blank=True)
        db.execute("UPDATE cases SET title=?,notes=?,state=?,updated_at=?,version=version+1 WHERE id=? AND owner_id=?",
                   (title, notes, payload.state, store.now(), case_id, owner))
        store.event(db, case_id, "case_metadata_updated")
        if row["state"] != payload.state:
            store.event(db, case_id, f"state_{payload.state}")
        return store.detail(db, owner, case_id)


@router.post("/{case_id}/documents", status_code=201)
def add_document(case_id: str, payload: AddDocument, authorization: Auth = None):
    with connection(authorization) as (db, user, _), store.transaction(db):
        owner = user["id"]
        row = store.scoped_case(db, owner, case_id)
        store.ensure_editable(row, payload.version)
        doc = payload.document.model_dump()
        if not doc["body"].strip() or any(len(link) > 2000 for link in doc["links"]):
            raise store.CaseError(422, "Provide nonblank document text and bounded reference URLs.")
        for key in ("url",):
            if doc[key] and not citation_url(doc[key]):
                raise store.CaseError(422, "Source URL must be a public-looking HTTP(S) citation.")
        if any(not citation_url(link) for link in doc["links"]):
            raise store.CaseError(422, "References must be public-looking HTTP(S) citations.")
        try:
            encoded = store.dump(doc)
            encoded.encode("utf-8")
            digest = store.text_hash(doc["body"])
        except (ValueError, UnicodeError):
            raise store.CaseError(422, "Invalid document text.") from None
        if db.execute("SELECT count(*) FROM documents WHERE case_id=?", (case_id,)).fetchone()[0] >= store.MAX_DOCUMENTS:
            raise store.CaseError(409, "Document limit reached.")
        if db.execute("SELECT 1 FROM documents WHERE case_id=? AND data=?", (case_id, encoded)).fetchone():
            raise store.CaseError(409, "This exact document snapshot is already saved.")
        document_id = uuid4().hex
        db.execute("INSERT INTO documents VALUES(?,?,?,?,?)", (document_id, case_id, encoded, digest, store.now()))
        store.invalidate(db, case_id, owner)
        store.event(db, case_id, "document_added", document_id)
        return store.detail(db, owner, case_id)


@router.delete("/{case_id}/documents/{document_id}")
def delete_document(case_id: str, document_id: str, payload: Version, authorization: Auth = None):
    with connection(authorization) as (db, user, _), store.transaction(db):
        owner = user["id"]
        store.ensure_editable(store.scoped_case(db, owner, case_id), payload.version)
        if not db.execute("DELETE FROM documents WHERE case_id=? AND id=?", (case_id, document_id)).rowcount:
            raise store.CaseError(404, "Document not found.")
        store.invalidate(db, case_id, owner)
        store.event(db, case_id, "document_deleted", document_id)
        return store.detail(db, owner, case_id)


@router.post("/{case_id}/analyze")
def analyze(case_id: str, payload: Version, authorization: Auth = None):
    with connection(authorization) as (db, user, _):
        owner = user["id"]
        db.execute("BEGIN")
        row = store.scoped_case(db, owner, case_id)
        store.ensure_editable(row, payload.version)
        docs = db.execute("SELECT data,body_sha256 FROM documents WHERE case_id=? ORDER BY created_at,id", (case_id,)).fetchall()
        db.commit()
        if not docs:
            raise store.CaseError(422, "Save at least one document first.")
        records = [json.loads(d["data"]) for d in docs]
        if any(store.text_hash(r["body"]) != d["body_sha256"] for r,d in zip(records,docs)):
            raise store.CaseError(409, "Stored document fingerprint mismatch. Review the evidence.")
        try:
            report = build_provenance(row["claim"], records, mode="submitted")
            encoded = store.dump(report)
        except ValueError:
            raise store.CaseError(422, "Stored evidence could not be analyzed.") from None
        # Compute outside the write lock, then recheck ownership, state and version.
        with store.transaction(db):
            store.ensure_editable(store.scoped_case(db, owner, case_id), payload.version)
            stamp = store.now()
            db.execute("UPDATE cases SET report=?, report_sha256=?, report_at=?, updated_at=?,version=version+1 WHERE id=? AND owner_id=?",
                       (encoded, store.text_hash(encoded), stamp, stamp, case_id, owner))
            store.event(db, case_id, "provenance_analyzed")
            return store.detail(db, owner, case_id)


@router.delete("/{case_id}")
def delete_case(case_id: str, payload: Version, authorization: Auth = None):
    with connection(authorization) as (db, user, _), store.transaction(db):
        row = store.scoped_case(db, user["id"], case_id)
        if row["version"] != payload.version:
            raise store.CaseError(409, "Investigation changed. Refresh and retry.")
        db.execute("DELETE FROM cases WHERE id=? AND owner_id=?", (case_id, user["id"]))
        return {"status": "deleted"}
