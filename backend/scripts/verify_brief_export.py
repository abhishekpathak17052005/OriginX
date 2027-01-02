"""Check a downloaded investigation brief's content digest without a server."""
import argparse
import hashlib
import hmac
import json
from pathlib import Path
import re


def verify(report):
    if not isinstance(report, dict) or report.get("version") != "investigation-brief-v1":
        return False
    claimed = report.get("report_sha256")
    if not isinstance(claimed, str) or not re.fullmatch(r"[a-f0-9]{64}", claimed):
        return False
    payload = {k: v for k, v in report.items() if k != "report_sha256"}
    try:
        actual = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                             separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
    except (ValueError, UnicodeError, TypeError, RecursionError):
        return False
    return hmac.compare_digest(claimed, actual)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        if args.report.stat().st_size > 10*1024*1024:
            raise ValueError("Report too large")
        report = json.loads(args.report.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    except (OSError, ValueError, UnicodeError, RecursionError):
        parser.exit(1, "Invalid or unreadable report.\n")
    if not verify(report):
        parser.exit(1, "FAIL: content digest does not match, or report format is invalid.\n")
    print("PASS: canonical content digest matches. This is not a signature or source authentication.")


if __name__ == "__main__":
    main()
