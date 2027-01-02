"""Opt-in, single-instance investigator workspace. Never used by public analysis routes."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from uuid import uuid4

from app.config import settings

APPLICATION_ID = 0x4F585843
SCHEMA_VERSION = 2
LEGACY_SCHEMA_VERSION = 1
MAX_USERS = 20
MAX_CASES = 10
MAX_DOCUMENTS = 12
MAX_AUDIT = 200
SESSION_SECONDS = 8 * 3600
MAX_SESSIONS = 5
USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{2,47}")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
SCHEMA = """
CREATE TABLE users (
 id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, salt BLOB NOT NULL,
 password_hash BLOB NOT NULL, created_at INTEGER NOT NULL
);
CREATE TABLE sessions (
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL
);
CREATE INDEX sessions_user ON sessions(user_id, expires_at);
CREATE TABLE cases (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 title TEXT NOT NULL, claim TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
 state TEXT NOT NULL CHECK(state IN ('open','in_review','closed')),
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
 version INTEGER NOT NULL DEFAULT 1, report TEXT, report_sha256 TEXT, report_at INTEGER
);
CREATE INDEX cases_owner ON cases(owner_id, expires_at);
CREATE TABLE documents (
 id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
 data TEXT NOT NULL, body_sha256 TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE INDEX documents_case ON documents(case_id, created_at);
CREATE TABLE audit (
 seq INTEGER NOT NULL, case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
 event TEXT NOT NULL, document_id TEXT, created_at INTEGER NOT NULL, PRIMARY KEY(case_id,seq)
);
"""


# Operator-migrated extension; no public or implicit schema writes.
REVIEW_SCHEMA = """
CREATE TABLE review_tasks (
 id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
 document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
 reviewer_a TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 reviewer_b TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 adjudicator TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 snapshot TEXT NOT NULL, snapshot_sha256 TEXT NOT NULL, created_at INTEGER NOT NULL,
 CHECK(reviewer_a<>reviewer_b AND reviewer_a<>adjudicator AND reviewer_b<>adjudicator),
 UNIQUE(case_id,document_id,snapshot_sha256)
);
CREATE INDEX review_tasks_case ON review_tasks(case_id);
CREATE INDEX review_tasks_first_a ON review_tasks(reviewer_a);
CREATE INDEX review_tasks_first_b ON review_tasks(reviewer_b);
CREATE INDEX review_tasks_adjudicator ON review_tasks(adjudicator);
CREATE TABLE review_judgments (
 task_id TEXT NOT NULL REFERENCES review_tasks(id) ON DELETE CASCADE,
 role TEXT NOT NULL CHECK(role IN ('reviewer_a','reviewer_b','adjudicator')),
 reviewer_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 data TEXT NOT NULL, data_sha256 TEXT NOT NULL, created_at INTEGER NOT NULL,
 PRIMARY KEY(task_id,role)
);
"""


class CaseError(RuntimeError):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


def now() -> int:
    return int(time.time())


def configured() -> bool:
    return bool(settings.CASE_DB_PATH.strip())


def path() -> Path:
    if not configured():
        raise CaseError(503, "Private investigation storage is disabled. Ask the operator to configure it.")
    dest = Path(settings.CASE_DB_PATH).expanduser()
    if not dest.is_absolute() or dest.is_symlink():
        raise CaseError(503, "Private investigation storage configuration is invalid.")
    return dest


def _connect(dest: Path) -> sqlite3.Connection:
    # mode=rw never creates a database as a side effect of a request.
    db = sqlite3.connect(dest.as_uri() + "?mode=rw", uri=True, timeout=3, check_same_thread=False)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA secure_delete = ON")
        return db
    except BaseException:
        db.close()
        raise


@contextmanager
def database():
    db = None
    try:
        db = _connect(path())
        if (db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID
                or db.execute("PRAGMA user_version").fetchone()[0] not in {LEGACY_SCHEMA_VERSION, SCHEMA_VERSION}):
            raise CaseError(503, "Private investigation storage requires operator initialization.")
        yield db
    except sqlite3.Error:
        # No DB paths, SQL, text, credentials, or underlying exception details in HTTP.
        raise CaseError(503, "Private investigation storage is unavailable. Try again or contact the operator.") from None
    finally:
        if db is not None:
            db.close()


def initialize() -> None:
    dest = path()
    # Never overwrite an existing file; put this database in a dedicated private directory.
    try:
        fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
    except OSError:
        raise CaseError(409, "Could not create a new database; check directory and ensure the file does not already exist.") from None
    db = None
    try:
        db = _connect(dest)
        db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA + REVIEW_SCHEMA + f"\nPRAGMA application_id={APPLICATION_ID};\nPRAGMA user_version={SCHEMA_VERSION};\nCOMMIT;")
    except sqlite3.Error:
        raise CaseError(503, "Database initialization failed; inspect the new file before retrying.") from None
    finally:
        if db is not None:
            db.close()

def migrate_reviews() -> str:
    """Explicit operator migration; v1 case data is preserved transactionally."""
    with database() as db, transaction(db):
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == SCHEMA_VERSION:
            return "already_current"
        if version != LEGACY_SCHEMA_VERSION:
            raise CaseError(503, "Unsupported investigation schema.")
        for statement in REVIEW_SCHEMA.split(";"):
            if statement.strip():
                db.execute(statement)
        db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        return "migrated"


@contextmanager
def transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def username(value: str) -> str:
    value = value.strip().casefold()
    if not USERNAME.fullmatch(value):
        raise CaseError(422, "Use a 3–48 character analyst name with letters, digits, dots, underscores or hyphens.")
    return value


def _password_bytes(password: str) -> bytes:
    try:
        data = password.encode("utf-8")
    except UnicodeError:
        raise CaseError(422, "Invalid password.") from None
    if not 12 <= len(data) <= 256:
        raise CaseError(422, "Use a password of 12–256 UTF-8 bytes.")
    return data


def _derive(data: bytes, salt: bytes) -> bytes:
    # ~32 MiB memory per attempt. HTTP peer rate limits and request concurrency also apply.
    return hashlib.scrypt(data, salt=salt, n=32768, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32)


def provision_user(name: str, password: str) -> None:
    name = username(name)
    salt = secrets.token_bytes(16)
    digest = _derive(_password_bytes(password), salt)
    with database() as db, transaction(db):
        if db.execute("SELECT 1 FROM users WHERE username=?", (name,)).fetchone():
            raise CaseError(409, "Analyst already exists; use reset-password.")
        if db.execute("SELECT count(*) FROM users").fetchone()[0] >= MAX_USERS:
            raise CaseError(409, "Analyst account limit reached.")
        db.execute("INSERT INTO users VALUES(?,?,?,?,?)", (uuid4().hex, name, salt, digest, now()))


def reset_password(name: str, password: str) -> None:
    name = username(name)
    salt = secrets.token_bytes(16)
    digest = _derive(_password_bytes(password), salt)
    with database() as db, transaction(db):
        row = db.execute("SELECT id FROM users WHERE username=?", (name,)).fetchone()
        if row is None:
            raise CaseError(404, "Analyst not found.")
        db.execute("UPDATE users SET salt=?, password_hash=? WHERE id=?", (salt, digest, row["id"]))
        db.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))


def delete_user(name: str) -> None:
    with database() as db, transaction(db):
        if not db.execute("DELETE FROM users WHERE username=?", (username(name),)).rowcount:
            raise CaseError(404, "Analyst not found.")


def purge_expired() -> dict:
    with database() as db, transaction(db):
        cases = db.execute("DELETE FROM cases WHERE expires_at<=?", (now(),)).rowcount
        sessions = db.execute("DELETE FROM sessions WHERE expires_at<=?", (now(),)).rowcount
        return {"expired_cases": cases, "expired_sessions": sessions}


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def login(db, name: str, password: str) -> dict:
    try:
        name = username(name)
        data = _password_bytes(password)
    except CaseError:
        raise CaseError(401, "Invalid analyst name or password.") from None
    user = db.execute("SELECT * FROM users WHERE username=?", (name,)).fetchone()
    # Run the same KDF for an absent account; no password or raw token is stored.
    digest = _derive(data, user["salt"] if user else b"\x00" * 16)
    matches = hmac.compare_digest(digest, user["password_hash"] if user else b"\x00" * 32)
    if user is None or not matches:
        raise CaseError(401, "Invalid analyst name or password.")
    token = secrets.token_urlsafe(32)
    stamp = now()
    expires = stamp + SESSION_SECONDS
    with transaction(db):
        # Password resets/account deletion during KDF must not create a fresh session.
        current = db.execute("SELECT password_hash FROM users WHERE id=?", (user["id"],)).fetchone()
        if current is None or not hmac.compare_digest(current["password_hash"], digest):
            raise CaseError(401, "Invalid analyst name or password.")
        db.execute("DELETE FROM sessions WHERE expires_at<=?", (stamp,))
        db.execute("DELETE FROM sessions WHERE user_id=? AND token_hash NOT IN (SELECT token_hash FROM sessions WHERE user_id=? ORDER BY created_at DESC, rowid DESC LIMIT ?)", (user["id"], user["id"], MAX_SESSIONS - 1))
        db.execute("INSERT INTO sessions VALUES(?,?,?,?)", (token_hash(token), user["id"], stamp, expires))
    return {"access_token": token, "token_type": "bearer", "expires_at": expires, "username": user["username"]}


def authenticate(db, authorization: str | None):
    token = (authorization or "").split(" ")
    if len(token) != 2 or token[0].lower() != "bearer" or not TOKEN.fullmatch(token[1]):
        raise CaseError(401, "Sign in to the private investigation workspace.")
    digest = token_hash(token[1])
    user = db.execute("SELECT users.id, users.username, sessions.expires_at FROM sessions JOIN users ON users.id=sessions.user_id WHERE token_hash=? AND expires_at>?", (digest, now())).fetchone()
    if user is None:
        raise CaseError(401, "Session expired or invalid. Sign in again.")
    # Expired cases can never be read, even before maintenance. Purge on owner's next request.
    if db.execute("SELECT 1 FROM cases WHERE owner_id=? AND expires_at<=? LIMIT 1", (user["id"], now())).fetchone():
        with transaction(db):
            db.execute("DELETE FROM cases WHERE owner_id=? AND expires_at<=?", (user["id"], now()))
    return user, digest


def dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def text_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def scoped_case(db, owner: str, case_id: str):
    row = db.execute("SELECT * FROM cases WHERE id=? AND owner_id=? AND expires_at>?", (case_id, owner, now())).fetchone()
    if row is None:
        raise CaseError(404, "Investigation not found.")
    return row


def ensure_editable(row, version: int):
    if row["version"] != version:
        raise CaseError(409, "Investigation changed. Refresh and retry.")
    if row["state"] == "closed":
        raise CaseError(409, "Reopen the investigation before changing evidence.")


def event(db, case_id: str, name: str, document_id: str | None = None):
    db.execute("INSERT INTO audit(case_id,seq,event,document_id,created_at) VALUES(?,(SELECT coalesce(max(seq),0)+1 FROM audit WHERE case_id=?),?,?,?)", (case_id, case_id, name, document_id, now()))
    db.execute("DELETE FROM audit WHERE case_id=? AND seq NOT IN (SELECT seq FROM audit WHERE case_id=? ORDER BY seq DESC LIMIT ?)", (case_id, case_id, MAX_AUDIT))


def invalidate(db, case_id: str, owner: str):
    db.execute("UPDATE cases SET version=version+1, updated_at=?, report=NULL, report_sha256=NULL, report_at=NULL WHERE id=? AND owner_id=?", (now(), case_id, owner))


def summary(row, count: int) -> dict:
    fields = ("id","title","claim","state","created_at","updated_at","expires_at","version","report_at","report_sha256")
    return {**{key: row[key] for key in fields}, "document_count": count}


def list_cases(db, owner: str) -> list[dict]:
    rows = db.execute("SELECT c.id,c.title,c.claim,c.state,c.created_at,c.updated_at,c.expires_at,c.version,c.report_at,c.report_sha256, (SELECT count(*) FROM documents WHERE case_id=c.id) AS document_count FROM cases c WHERE owner_id=? AND expires_at>? ORDER BY updated_at DESC,id LIMIT ?", (owner, now(), MAX_CASES)).fetchall()
    return [summary(row, row["document_count"]) for row in rows]


def verified_document(row) -> dict:
    """Check the stored JSON and exact body fingerprint on reads and analysis."""
    try:
        record = json.loads(row["data"])
        if not isinstance(record, dict) or not isinstance(record.get("body"), str):
            raise ValueError("Invalid document snapshot")
        if text_hash(record["body"]) != row["body_sha256"]:
            raise ValueError("Body fingerprint differs")
        # Reject malformed persisted metadata before serializing or using it.
        fields = {"url", "title", "publisher", "author", "published_at", "modified_at", "role", "body", "links"}
        if (set(record) != fields or record["role"] not in ("primary", "secondary", "unknown")
                or any(not isinstance(record[k], str) for k in ("title", "publisher"))
                or any(record[k] is not None and not isinstance(record[k], str)
                       for k in ("url", "author", "published_at", "modified_at"))
                or not isinstance(record["links"], list)
                or not all(isinstance(link, str) for link in record["links"])):
            raise ValueError("Invalid document metadata")
        dump(record).encode("utf-8")
        return record
    except (ValueError, TypeError, KeyError, UnicodeError):
        raise CaseError(409, "Stored document snapshot or fingerprint mismatch. Review the evidence.") from None


def verified_report(row):
    if row["report"] is None:
        if row["report_sha256"] is not None or row["report_at"] is not None:
            raise CaseError(409, "Saved report metadata mismatch. Review the investigation.")
        return None
    try:
        if text_hash(row["report"]) != row["report_sha256"]:
            raise ValueError("Report fingerprint differs")
        report = json.loads(row["report"])
        if not isinstance(report, dict):
            raise ValueError("Invalid report")
        dump(report).encode("utf-8")
        return report
    except (ValueError, TypeError, UnicodeError):
        raise CaseError(409, "Saved report snapshot or fingerprint mismatch. Review the investigation.") from None


def detail(db, owner: str, case_id: str) -> dict:
    row = scoped_case(db, owner, case_id)
    report = verified_report(row)
    docs = db.execute("SELECT id,data,body_sha256,created_at FROM documents WHERE case_id=? ORDER BY created_at,id", (case_id,)).fetchall()
    audit = db.execute("SELECT seq,event,document_id,created_at FROM audit WHERE case_id=? ORDER BY seq DESC", (case_id,)).fetchall()
    return {**summary(row, len(docs)), "notes": row["notes"],
            "documents": [{"id": d["id"], "document": verified_document(d), "body_sha256": d["body_sha256"], "created_at": d["created_at"]} for d in docs],
            "audit": [dict(a) for a in audit], "report": report}
