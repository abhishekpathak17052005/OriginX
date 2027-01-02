"""Operator-only case storage management; passwords are prompted, never CLI arguments."""
import argparse
import getpass
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import case_store as store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    commands.add_parser("purge-expired")
    commands.add_parser("migrate-reviews")
    for action in ("create-user","reset-password","delete-user"):
        commands.add_parser(action).add_argument("username")
    args = parser.parse_args()
    try:
        if args.command == "init":
            store.initialize()
            print("Private case database initialized.")
        elif args.command == "migrate-reviews":
            print(store.migrate_reviews())
        elif args.command == "purge-expired":
            print(json.dumps(store.purge_expired()))
        elif args.command == "delete-user":
            if input("Permanently delete this analyst, their stored cases, and assigned review tasks? Type DELETE: ") != "DELETE":
                print("Cancelled.")
                return
            store.delete_user(args.username)
            print("Analyst and active database records deleted.")
        else:
            password = getpass.getpass("Password (12–256 UTF-8 bytes): ")
            if password != getpass.getpass("Confirm password: "):
                parser.exit(1, "Passwords do not match.\n")
            (store.provision_user if args.command == "create-user" else store.reset_password)(args.username, password)
            print("Analyst credentials saved.")
    except store.CaseError as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
