"""Build a reviewer practice packet from the pinned, unreviewed public pilot.

Practice answers are deliberately incompatible with release-review collection.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import secrets

from audit_release_corpus import MAX_ROWS, load_jsonl, private_path, sha, valid_reviewer, write_new

FORMAT = "originx-public-practice-v1"
PILOT_SHA = "b39530f1226e1f7e8133a28cb66a7b0ee7828c793b768ae39bc1c6f6c7f35f1f"


def build_packet(rows, reviewer, offset, limit):
    if not valid_reviewer(reviewer) or not 1 <= limit <= 100 or not 0 <= offset < len(rows):
        raise ValueError("Use a real pseudonymous reviewer ID, valid offset and 1–100 task limit.")
    session = secrets.token_hex(16)
    tasks = []
    for r in rows[offset:offset+limit]:
        if (r.get("review_status") != "unreviewed_public_research_only" or
                r.get("eligible_for_private_release") is not False or r.get("pair_relation") is not None):
            raise ValueError("Only unreviewed public practice candidates are accepted.")
        tasks.append({"task_id": hashlib.sha256((session+"\0"+r["id"]).encode()).hexdigest()[:32],
                      "language": r["language"], "premise": r["candidate_passage"], "hypothesis": r["claim"],
                      "claim_url": r["original_claim_url"], "evidence_urls": [r["evidence_url"]],
                      "observed_date_as_supplied": r["claim_date_as_supplied"]})
    return {"format": FORMAT, "session_id": session, "reviewer_id": reviewer,
            "stage": "practice", "tasks": tasks, "responses": {}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot", type=Path, required=True)
    p.add_argument("--reviewer", required=True)
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--acknowledge-noncommercial", action="store_true", required=True)
    a = p.parse_args()
    try:
        source = private_path(a.pilot)
        if sha(source) != PILOT_SHA:
            raise ValueError("Pilot differs from pinned public research artifact.")
        packet = build_packet(load_jsonl(source, MAX_ROWS), a.reviewer, a.offset, a.limit)
        write_new(a.out, packet)
        print(f"Public practice packet prepared: {len(packet['tasks'])} tasks. Not eligible for release collection.")
    except (ValueError, OSError, KeyError, TypeError) as exc:
        p.exit(2, f"Practice packet stopped: {type(exc).__name__}; {exc}\n")


if __name__ == "__main__":
    main()
