"""Private custodian workflow: prepare, adjudicate and collect fresh release reviews.

Packets omit internal IDs, labels, split, other reviewers, and model outputs.
Use the standalone offline reviewer HTML; never upload private packets to a hosted app.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets

from audit_release_corpus import (
    MAX_ROWS, MAX_EXPOSURE, MAX_BYTES, LANGUAGES, audit, digest, final_label,
    load_jsonl, private_path, sha, validate_row, valid_opinion, valid_reviewer, write_new,
)
from prepare_domain_candidates import write_jsonl

FORMAT = "originx-release-review-v1"
SESSION_FIELDS = {"format", "session_id", "secret", "corpus_sha256", "exposure_sha256", "assignments"}


def read_json(path):
    path = private_path(path)
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("Missing or oversized private JSON.")
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON key.")
            result[key] = value
        return result
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs)


def validate_assignments(assigned):
    if not isinstance(assigned, dict) or set(assigned) != set(LANGUAGES):
        raise ValueError("Assign reviewers for en, hi and mr.")
    for lang, reviewers in assigned.items():
        if (not isinstance(reviewers, list) or len(reviewers) != 3 or
                not all(valid_reviewer(r) for r in reviewers) or len(set(reviewers)) != 3):
            raise ValueError(f"{lang}: two distinct reviewers and a distinct adjudicator required.")


def load_inputs(corpus, exposure):
    rows = load_jsonl(corpus, MAX_ROWS)
    exposures = load_jsonl(exposure, MAX_EXPOSURE)
    if not rows or any(not isinstance(r, dict) or r.get("reviews") != [] or r.get("adjudication") is not None for r in rows):
        raise ValueError("Start with a nonempty, completely unreviewed private corpus.")
    report, _ = audit(rows, exposures)
    allowed = {"unresolved_review_records", "insufficient_language_label_event_coverage"}
    if set(report["blockers"]) - allowed:
        raise ValueError("Corpus intake blocked by known exposure, leakage or identity checks. Run audit_release_corpus.py.")
    return rows, exposures


def new_session(corpus, exposure, assignments):
    validate_assignments(assignments)
    return {"format": FORMAT, "session_id": secrets.token_hex(16), "secret": secrets.token_hex(32),
            "corpus_sha256": sha(corpus), "exposure_sha256": sha(exposure), "assignments": assignments}


def verify_session(session, corpus, exposure):
    if (not isinstance(session, dict) or set(session) != SESSION_FIELDS or session["format"] != FORMAT or
            not isinstance(session["session_id"], str) or not re.fullmatch("[0-9a-f]{32}", session["session_id"]) or
            not isinstance(session["secret"], str) or not re.fullmatch("[0-9a-f]{64}", session["secret"]) or
            session["corpus_sha256"] != sha(corpus) or session["exposure_sha256"] != sha(exposure)):
        raise ValueError("Session or sealed inputs differ.")
    validate_assignments(session["assignments"])


def packets(session, rows, *, first_pass=None):
    stage = "review" if first_pass is None else "adjudication"
    grouped, index = defaultdict(list), {}
    english = {r["family_id"]: r for r in rows if r["language"] == "en"}
    for row in rows:
        reviewers = session["assignments"][row["language"]]
        if first_pass is not None and row["id"] not in first_pass:
            continue
        for reviewer in reviewers[:2] if first_pass is None else reviewers[2:]:
            opinions = None if first_pass is None else first_pass[row["id"]]
            token = hmac.new(bytes.fromhex(session["secret"]),
                             json.dumps([stage, reviewer, row["id"], digest(opinions)], separators=(",", ":")).encode(),
                             hashlib.sha256).hexdigest()[:32]
            if token in index:
                raise ValueError("Task token collision.")
            task = {"task_id": token, "language": row["language"], "premise": row["premise"],
                    "hypothesis": row["hypothesis"], "claim_url": row["claim_url"],
                    "evidence_urls": row["evidence_urls"], "observed_date": row["observed_date"]}
            reference = english.get(row["family_id"])
            if reference and row["language"] != "en":
                task["english_reference"] = {k: reference[k] for k in ("premise", "hypothesis")}
            if opinions is not None:
                # Do not expose reviewer IDs to the adjudicator.
                task["first_pass"] = [{k: v for k, v in opinion.items() if k != "reviewer_id"} for opinion in opinions]
            grouped[reviewer].append(task)
            index[token] = (row["id"], reviewer)
    return {reviewer: {"format": FORMAT, "session_id": session["session_id"],
                       "reviewer_id": reviewer, "stage": stage,
                       "tasks": sorted(tasks, key=lambda t: t["task_id"]), "responses": {}}
            for reviewer, tasks in grouped.items()}, index


def ingest(submissions, expected, index):
    result, seen = defaultdict(dict), set()
    for packet in submissions:
        if not isinstance(packet, dict):
            raise ValueError("Malformed reviewer packet.")
        reviewer = packet.get("reviewer_id")
        if not valid_reviewer(reviewer) or reviewer not in expected or reviewer in seen:
            raise ValueError("Unknown or duplicate reviewer packet.")
        seen.add(reviewer)
        baseline = expected[reviewer]
        if set(packet) != set(baseline) or any(packet[k] != baseline[k] for k in baseline if k != "responses"):
            raise ValueError("Packet assignment, prompt, stage or session was changed.")
        if not isinstance(packet["responses"], dict):
            raise ValueError("Responses must be keyed by assigned task token.")
        task_map = {t["task_id"]: t for t in baseline["tasks"]}
        for token, response in packet["responses"].items():
            if (token not in task_map or not valid_opinion(response) or response["reviewer_id"] != reviewer
                    or len(response["rationale"].strip()) < 10):
                raise ValueError("Invalid or unassigned reviewer opinion.")
            if response["reviewed_date"] < task_map[token]["observed_date"]:
                raise ValueError("Review predates observation.")
            record_id, _ = index[token]
            result[record_id][reviewer] = response
    return result


def completed_first_pass(rows, session, submissions):
    expected, index = packets(session, rows)
    result = ingest(submissions, expected, index)
    completed, contested = [], {}
    for row in rows:
        opinions = result[row["id"]]
        ordered = [opinions[r] for r in session["assignments"][row["language"]][:2] if r in opinions]
        updated = {**row, "reviews": ordered}
        completed.append(updated)
        if len(ordered) == 2 and final_label(updated) is None:
            contested[row["id"]] = ordered
    missing = 2 * len(rows) - sum(len(r["reviews"]) for r in completed)
    return completed, contested, missing


def assemble(rows, session, review_submissions, adjudication_submissions):
    completed, contested, missing = completed_first_pass(rows, session, review_submissions)
    if missing:
        raise ValueError(f"First-pass judgments missing: {missing}.")
    expected, index = packets(session, rows, first_pass=contested)
    judgments = ingest(adjudication_submissions, expected, index)
    for row in completed:
        received = judgments.get(row["id"], {})
        if received:
            row["adjudication"] = next(iter(received.values()))
        validate_row(row)
    unresolved = sum(final_label(row) is None for row in completed)
    return completed, {"rows": len(rows), "first_pass_judgments": 2 * len(rows),
                       "contested_rows": len(contested), "adjudications_received": sum(len(v) for v in judgments.values()),
                       "unresolved_rows": unresolved, "resolved_rows": len(rows) - unresolved}


def write_packets(directory, expected):
    directory = private_path(directory)
    if directory.exists():
        raise ValueError("New packet directory required.")
    directory.mkdir(parents=True, mode=0o700)
    for reviewer, packet in expected.items():
        write_new(directory / (reviewer + ".json"), packet)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("prepare", "adjudicate", "collect"):
        p = sub.add_parser(command)
        for field in ("corpus", "exposure", "session"):
            p.add_argument("--" + field, type=Path, required=True)
        if command == "prepare":
            p.add_argument("--assignments", type=Path, required=True)
            p.add_argument("--packets", type=Path, required=True)
        else:
            p.add_argument("--reviews", type=Path, nargs="+", required=True)
            if command == "adjudicate":
                p.add_argument("--packets", type=Path, required=True)
            else:
                p.add_argument("--adjudications", type=Path, nargs="*", default=[])
                p.add_argument("--out", type=Path, required=True)
                p.add_argument("--report", type=Path, required=True)
    a = parser.parse_args()
    try:
        corpus, exposure, session_path = map(private_path, (a.corpus, a.exposure, a.session))
        rows, exposures = load_inputs(corpus, exposure)
        if a.command == "prepare":
            session = new_session(corpus, exposure, read_json(a.assignments))
            if session_path.exists() or private_path(a.packets).exists():
                raise ValueError("Session and packet destinations must be new.")
            expected, _ = packets(session, rows)
            write_new(session_path, session)
            write_packets(a.packets, expected)
            summary = {"status": "private_first_pass_packets_prepared", "reviewers": len(expected),
                       "rows": len(rows), "required_judgments": 2 * len(rows)}
        else:
            session = read_json(session_path)
            verify_session(session, corpus, exposure)
            submissions = [read_json(p) for p in a.reviews]
            if a.command == "adjudicate":
                _, contested, missing = completed_first_pass(rows, session, submissions)
                if missing:
                    raise ValueError(f"First-pass judgments missing: {missing}.")
                expected, _ = packets(session, rows, first_pass=contested)
                write_packets(a.packets, expected)
                summary = {"status": "adjudication_packets_prepared", "contested_rows": len(contested)}
            else:
                if private_path(a.out) == private_path(a.report) or private_path(a.out).exists() or private_path(a.report).exists():
                    raise ValueError("New output and report paths required.")
                completed, summary = assemble(rows, session, submissions, [read_json(p) for p in a.adjudications])
                report, _ = audit(completed, exposures)
                summary.update(status="collected_for_custodian_review" if not summary["unresolved_rows"] else "blocked_unresolved_reviews",
                               release_audit=report, production_model_changed=False)
                # Partial/uncertain opinions never become a release corpus.
                if not summary["unresolved_rows"]:
                    write_jsonl(a.out, completed)
                write_new(a.report, summary)
        print(json.dumps({k: v for k, v in summary.items() if k != "release_audit"}))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.exit(2, f"Review stopped: {type(exc).__name__}; {exc}\n")


if __name__ == "__main__":
    main()
