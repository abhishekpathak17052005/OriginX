"""Offline dual-review and adjudication for the pinned OriginX v1 dataset.

Creates private, blind-by-default packets, imports attested human judgments, and
exports reviewed candidates only after the full review batch is resolved. It does
not verify reviewer identity, change v1 labels, or create a new blind benchmark.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets

from build_originx_dataset import DATA, LANGS, LABELS, SPLITS, SOURCE_FIELDS, read_tsv, sha_bytes

FORMAT = "originx-review-v1"
DATA_MANIFEST_SHA = "29bce58d4da606f3388201d28b87c0bed052f83e7cfff1017e478b4e3f97b6ab"
RELATIONS = (*LABELS, "cannot_determine")
QUALITY = ("verified", "issue", "uncertain")
CLARITY = ("clear", "ambiguous", "uncertain")
RESPONSE_FIELDS = {"relation", "source_fidelity", "translation_fidelity", "clarity", "rationale",
                   "reviewed_date", "attested"}
MAX_BYTES = 8 * 1024 * 1024


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def bounded_json(path):
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError(f"Missing or oversized JSON file: {path.name}")
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("Duplicate JSON key.")
            obj[key] = value
        return obj
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_dataset(directory=DATA):
    manifest_path = directory / "manifest.json"
    if sha_bytes(manifest_path.read_bytes()) != DATA_MANIFEST_SHA:
        raise ValueError("Dataset differs from the pinned v1 manifest.")
    meta = bounded_json(manifest_path)
    for filename, digest in meta["file_sha256"].items():
        if sha_bytes((directory / filename).read_bytes()) != digest:
            raise ValueError(f"Dataset fingerprint mismatch: {filename}")
    rows = {}
    for split in SPLITS:
        for line in (directory / f"{split}.jsonl").read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["id"] in rows or row["split"] != split:
                raise ValueError("Duplicate record or unexpected split.")
            rows[row["id"]] = row
    if len(rows) != meta["rows"]:
        raise ValueError("Dataset row count mismatch.")
    sources = {r["group_id"]: r for r in read_tsv(directory / "sources.tsv", SOURCE_FIELDS,
                                                   optional=("secondary_url",))}
    return meta, rows, sources


def valid_reviewer(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_-]{2,31}", value) is not None


def validate_session(session):
    if (not isinstance(session, dict)
            or set(session) != {"format", "session_id", "secret", "dataset_sha256", "assignments"}
            or session["format"] != FORMAT or session["dataset_sha256"] != DATA_MANIFEST_SHA
            or not re.fullmatch(r"[0-9a-f]{32}", str(session["session_id"]))
            or not re.fullmatch(r"[0-9a-f]{64}", str(session["secret"]))
            or not isinstance(session["assignments"], dict)
            or set(session["assignments"]) != set(LANGS)):
        raise ValueError("Invalid private review session.")
    for lang, assigned in session["assignments"].items():
        if not isinstance(assigned, list) or len(assigned) != 3 or not all(valid_reviewer(x) for x in assigned) or len(set(assigned)) != 3:
            raise ValueError(f"{lang}: supply two distinct reviewers and a third distinct adjudicator.")


def new_session(assignments):
    session = dict(format=FORMAT, session_id=secrets.token_hex(16), secret=secrets.token_hex(32),
                   dataset_sha256=DATA_MANIFEST_SHA, assignments=assignments)
    validate_session(session)
    return session


def token(session, stage, reviewer, record_id, context=""):
    return hmac.new(bytes.fromhex(session["secret"]),
                    canonical([stage, reviewer, record_id, context]), hashlib.sha256).hexdigest()[:32]


def prompt(row, rows, sources):
    source = sources[row["group_id"]]
    value = {"language": row["language"], "premise": row["premise"], "hypothesis": row["hypothesis"],
             "source_urls": [url for url in (source["source_url"], source["secondary_url"]) if url]}
    if row["language"] != "en":
        english = rows[row["family_id"] + "-en"]
        value["english_reference"] = {"premise": english["premise"], "hypothesis": english["hypothesis"]}
    return value


def packets(session, rows, sources, stage="review", escalations=None):
    """Return expected packets plus private token-to-row index. No author labels or split."""
    validate_session(session)
    if stage not in ("review", "adjudication"):
        raise ValueError("Unknown stage.")
    grouped, index = defaultdict(list), {}
    for row_id, row in rows.items():
        reviewers = session["assignments"][row["language"]]
        context = ""
        if stage == "adjudication":
            if row_id not in (escalations or {}):
                continue
            # Bind the task to exactly the first-pass responses that triggered escalation.
            context = sha_bytes(canonical(escalations[row_id]))
            reviewers = reviewers[2:]
        else:
            reviewers = reviewers[:2]
        for reviewer in reviewers:
            task_id = token(session, stage, reviewer, row_id, context)
            task = {"task_id": task_id, **prompt(row, rows, sources)}
            if stage == "adjudication":
                task["first_pass"] = escalations[row_id]
            if task_id in index:
                raise ValueError("Task token collision.")
            index[task_id] = (row_id, reviewer)
            grouped[reviewer].append(task)
    result = {reviewer: {"format": FORMAT, "dataset_sha256": DATA_MANIFEST_SHA,
                         "session_id": session["session_id"], "stage": stage,
                         "reviewer_id": reviewer, "tasks": sorted(tasks, key=lambda t: t["task_id"]),
                         "responses": {}}
              for reviewer, tasks in grouped.items()}
    return result, index


def validated_response(response, language, stage):
    fields = RESPONSE_FIELDS | ({"decision"} if stage == "adjudication" else set())
    if not isinstance(response, dict) or set(response) != fields:
        raise ValueError("Incomplete or unknown response fields.")
    if (response["relation"] not in RELATIONS or response["source_fidelity"] not in QUALITY
            or response["translation_fidelity"] not in (("not_applicable",) if language == "en" else QUALITY)
            or response["clarity"] not in CLARITY or response["attested"] is not True):
        raise ValueError("Invalid judgment or missing independence attestation.")
    rationale = response["rationale"]
    if (not isinstance(rationale, str) or not 10 <= len(rationale.strip()) <= 1000
            or any(ord(c) < 32 and c not in "\n\t" for c in rationale)):
        raise ValueError("Provide a 10–1000 character judgment rationale.")
    try:
        if date.fromisoformat(response["reviewed_date"]).isoformat() != response["reviewed_date"]:
            raise ValueError("Date is not ISO YYYY-MM-DD.")
    except (ValueError, TypeError):
        raise ValueError("Invalid reviewed date.") from None
    if stage == "adjudication":
        if response["decision"] not in ("retain", "exclude"):
            raise ValueError("Invalid adjudication decision.")
        if response["decision"] == "retain" and not clear_verified(response):
            raise ValueError("Retained adjudications require clear verified source/translation and a gold relation.")
    return response


def clear_verified(response):
    return (response["relation"] in LABELS and response["source_fidelity"] == "verified"
            and response["translation_fidelity"] in ("verified", "not_applicable")
            and response["clarity"] == "clear")


def ingest(submissions, expected, index, stage):
    result = defaultdict(dict)
    seen = set()
    for submission in submissions:
        if not isinstance(submission, dict):
            raise ValueError("Invalid packet.")
        reviewer = submission.get("reviewer_id")
        if not valid_reviewer(reviewer) or reviewer not in expected or reviewer in seen:
            raise ValueError("Unknown or duplicate reviewer packet for this stage.")
        seen.add(reviewer)
        baseline = expected[reviewer]
        if set(submission) != set(baseline) or any(submission[k] != baseline[k] for k in baseline if k != "responses"):
            raise ValueError("Packet prompt, session, stage, or assignment differs from expected.")
        responses = submission["responses"]
        if not isinstance(responses, dict):
            raise ValueError("Responses must be an object keyed by task ID.")
        tasks = {task["task_id"]: task for task in baseline["tasks"]}
        for task_id, value in responses.items():
            if task_id not in tasks:
                raise ValueError("Unassigned task response.")
            row_id, owner = index[task_id]
            if owner != reviewer or reviewer in result[row_id]:
                raise ValueError("Duplicate or incorrectly assigned judgment.")
            result[row_id][reviewer] = validated_response(value, tasks[task_id]["language"], stage)
    return result


def agreement(pairs):
    """Four-outcome agreement; 'cannot_determine' is a reviewer outcome, not a gold label."""
    n = len(pairs)
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    matched = sum(a == b for a, b in pairs)
    observed = matched / n if n else None
    expected = sum(left[x] * right[x] for x in RELATIONS) / (n * n) if n else None
    return {"paired": n, "same_relation": matched, "raw_agreement": observed,
            "cohen_kappa": ((observed - expected) / (1 - expected)
                            if n and expected < 1 else None),
            "matrix": {a: {b: sum(x == a and y == b for x, y in pairs) for b in RELATIONS}
                       for a in RELATIONS}}


def compile_review(session, rows, sources, submissions):
    first_packets, first_index = packets(session, rows, sources)
    if any(not isinstance(p, dict) or p.get("stage") not in ("review", "adjudication") for p in submissions):
        raise ValueError("Invalid packet stage.")
    first = ingest([p for p in submissions if p["stage"] == "review"], first_packets, first_index, "review")
    consensus, pending, escalations, paired, by_lang = {}, set(), {}, [], defaultdict(list)
    for row_id, row in rows.items():
        a, b = session["assignments"][row["language"]][:2]
        judgments = first.get(row_id, {})
        if len(judgments) != 2:
            pending.add(row_id)
            continue
        x, y = judgments[a], judgments[b]
        pair = (x["relation"], y["relation"])
        paired.append(pair)
        by_lang[row["language"]].append(pair)
        if x["relation"] == y["relation"] and clear_verified(x) and clear_verified(y):
            consensus[row_id] = (x["relation"], "dual_review_attested_consensus")
        else:
            # Exclude reviewer IDs and original author label; third reviewer sees both rationales.
            escalations[row_id] = [x, y]
    second_packets, second_index = packets(session, rows, sources, "adjudication", escalations)
    second = ingest([p for p in submissions if p["stage"] == "adjudication"],
                    second_packets, second_index, "adjudication")
    accepted = dict(consensus)
    excluded = set()
    for row_id, judgments in second.items():
        value = next(iter(judgments.values()))
        if value["decision"] == "exclude":
            excluded.add(row_id)
        else:
            accepted[row_id] = (value["relation"], "dual_review_attested_adjudicated")

    # A family is only publishable as a multilingual unit if all three unchanged
    # localized rows are accepted and agree on the relation.
    families = defaultdict(list)
    for row_id, row in rows.items():
        families[row["family_id"]].append(row_id)
    held_families = set()
    candidates = []
    for family, ids in families.items():
        if len(ids) != len(LANGS) or any(i not in accepted for i in ids) or len({accepted[i][0] for i in ids}) != 1:
            held_families.add(family)
            continue
        for row_id in ids:
            label, status = accepted[row_id]
            candidates.append({**rows[row_id], "label": label, "annotation_status": status,
                               "review_protocol": FORMAT, "evaluation_role": "previously_public_not_new_blind_test"})
    all_resolved = not pending and len(second) == len(escalations)
    report = {
        "protocol": FORMAT, "dataset_manifest_sha256": DATA_MANIFEST_SHA,
        "status": "resolved_attested_batch" if all_resolved else "review_pending",
        "scope": "Human self-attested judgments if submitted; identities, independence and source checks are not independently verified.",
        "previously_public_dataset": True, "new_blind_test": False, "production_model_changed": False,
        "rows": len(rows), "expected_first_pass_judgments": 2 * len(rows),
        "received_first_pass_judgments": sum(len(r) for r in first.values()),
        "paired_rows": len(paired), "awaiting_second_or_first_review": len(pending),
        "clear_consensus_rows": len(consensus), "escalated_rows": len(escalations),
        "adjudicated_rows": len(second), "awaiting_adjudication": len(escalations) - len(second),
        "adjudicator_excluded_rows": len(excluded), "held_families": len(held_families),
        "eligible_candidate_rows": len(candidates), "exported_rows": len(candidates) if all_resolved else 0,
        "candidate_label_changes_from_author": sum(r["label"] != rows[r["id"]]["label"] for r in candidates) if all_resolved else None,
        "agreement": agreement(paired), "by_language": {
            lang: {"rows": sum(r["language"] == lang for r in rows.values()), **agreement(by_lang[lang])}
            for lang in LANGS},
        "retention_rule": "Only complete accepted families with aligned multilingual labels. No edits to input text; excluded/unaligned families need a new version.",
        "limitation": "Neither packet blinding nor distinct pseudonyms proves independent people; v1 labels are public. This is not a new evaluation holdout.",
    }
    return report, second_packets, candidates if all_resolved else None


def create_directory(path):
    if path.exists():
        raise ValueError("Output directory already exists; use a new directory.")
    path.mkdir(parents=True, mode=0o700)


def prepare(output, assignments):
    _, rows, sources = load_dataset()
    session = new_session(assignments)
    generated, _ = packets(session, rows, sources)
    create_directory(output)
    write_json(output / "private_session.json", session)
    (output / "review_packets").mkdir(mode=0o700)
    for reviewer, packet in generated.items():
        write_json(output / "review_packets" / f"{reviewer}.json", packet)
    return {"rows": len(rows), "assignments": sum(len(p["tasks"]) for p in generated.values()),
            "packets": len(generated)}


def collect(session_path, responses, output):
    session = bounded_json(session_path)
    validate_session(session)
    _, rows, sources = load_dataset()
    submissions = [bounded_json(p) for p in responses]
    report, adjudication, candidates = compile_review(session, rows, sources, submissions)
    create_directory(output)
    write_json(output / "review_report.json", report)
    (output / "adjudication_packets").mkdir(mode=0o700)
    for reviewer, packet in adjudication.items():
        write_json(output / "adjudication_packets" / f"{reviewer}.json", packet)
    if candidates is not None:
        candidate_path = output / "reviewed_candidates.jsonl"
        candidate_path.write_bytes(b"".join(canonical(row) + b"\n" for row in candidates))
        write_json(output / "candidate_manifest.json", {
            "protocol": FORMAT, "dataset_manifest_sha256": DATA_MANIFEST_SHA,
            "candidate_sha256": sha_bytes(candidate_path.read_bytes()), "rows": len(candidates),
            "status": "self_attested_reviewed_candidates_not_promoted",
            "previously_public_dataset": True, "new_blind_test": False,
            "production_model_changed": False})
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("prepare", help="Create private session and blind reviewer packets.")
    create.add_argument("--out", type=Path, required=True)
    for lang in LANGS:
        create.add_argument("--" + lang, nargs=3, required=True, metavar=("REVIEWER_A", "REVIEWER_B", "ADJUDICATOR"))
    ingest_cmd = sub.add_parser("collect", help="Collect partial/full packets and generate adjudication tasks.")
    ingest_cmd.add_argument("--session", type=Path, required=True)
    ingest_cmd.add_argument("--responses", nargs="*", type=Path, default=[])
    ingest_cmd.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            result = prepare(args.out, {lang: getattr(args, lang) for lang in LANGS})
        else:
            result = collect(args.session, args.responses, args.out)
        print(json.dumps(result, indent=2))
    except (ValueError, OSError, TypeError, KeyError) as exc:
        parser.exit(2, f"Review workflow stopped: {exc}\n")


if __name__ == "__main__":
    main()
