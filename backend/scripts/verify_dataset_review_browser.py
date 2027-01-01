"""Local browser smoke for the reviewer UI. All responses are synthetic test data."""
import argparse
import json
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

from review_originx_dataset import prepare, collect, LANGS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend-url", default="http://127.0.0.1:5173")
    parser.add_argument("--chromium", help="Optional reviewed local Chromium executable")
    args = parser.parse_args()
    url = urlsplit(args.frontend_url)
    if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost", "::1"}
            or url.username or url.password or url.path not in {"", "/"} or url.query or url.fragment):
        parser.error("Use a local HTTP frontend base URL.")
    from playwright.sync_api import sync_playwright, expect

    with tempfile.TemporaryDirectory() as temporary, sync_playwright() as playwright:
        root = Path(temporary)
        session = root / "session"
        prepare(session, {lang: [f"{lang}-a", f"{lang}-b", f"{lang}-c"] for lang in LANGS})
        source = session / "review_packets" / "en-a.json"
        downloaded = root / "synthetic-response.json"
        options = {"headless": True}
        if args.chromium:
            options["executable_path"] = args.chromium
        browser = playwright.chromium.launch(**options)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
            errors, requests = [], []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(args.frontend_url.rstrip("/") + "/evidence-reasoning", wait_until="networkidle")
            workbench = page.get_by_role("region", name="Dataset review workbench")
            expect(workbench).to_be_visible()
            workbench.get_by_text("Open reviewer workbench", exact=True).click()
            page.on("request", lambda request: requests.append((request.method, request.url)))
            workbench.locator("input[type=file]").set_input_files(source)
            expect(workbench.get_by_text("0/108 judgments saved in this packet")).to_be_visible()
            expect(workbench.get_by_role("button", name="Save judgment")).to_be_disabled()
            workbench.get_by_label("Evidence supports, conflicts with, or does not establish the claim?").select_option("neutral")
            workbench.get_by_label("Does the evidence faithfully summarize the cited source?").select_option("uncertain")
            workbench.get_by_label("Is the claim/evidence relationship clear?").select_option("uncertain")
            workbench.get_by_label("Rationale (10–1,000 characters)").fill("Synthetic browser test; no source or human review.")
            workbench.get_by_role("checkbox").check()
            workbench.get_by_role("button", name="Save judgment").click()
            expect(workbench.get_by_text("1/108 judgments saved in this packet")).to_be_visible()
            workbench.get_by_role("button", name="Next").click()
            workbench.get_by_role("button", name="Previous").click()
            expect(workbench.get_by_label("Rationale (10–1,000 characters)")).to_have_value("Synthetic browser test; no source or human review.")
            with page.expect_download() as event:
                workbench.get_by_role("button", name="Export saved responses").click()
            event.value.save_as(downloaded)
            result = json.loads(downloaded.read_text(encoding="utf-8"))
            original = json.loads(source.read_text(encoding="utf-8"))
            assert result["tasks"] == original["tasks"] and len(result["responses"]) == 1
            report = collect(session / "private_session.json", [downloaded], root / "synthetic-report")
            assert report["received_first_pass_judgments"] == 1 and report["exported_rows"] == 0
            assert not requests, f"Reviewer workflow issued network requests: {requests}"
            assert not errors, errors
            print("PASS: local workbench import, validation, save, navigation, export, CLI re-import and zero network requests.")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
