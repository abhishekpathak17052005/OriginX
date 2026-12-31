"""Optional browser smoke: recorded validation UX and fictional real-NLI comparison.

Start the UI and API locally first. Install Playwright and a reviewed Chromium
binary separately. No real private text or credentials are entered by this script.
"""
import argparse
import json
from pathlib import Path
import tempfile
from urllib.parse import urlsplit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend-url", default="http://127.0.0.1:5173")
    parser.add_argument("--chromium", help="Optional local Chromium executable")
    parser.add_argument("--with-live-nli", action="store_true")
    args = parser.parse_args()
    url = urlsplit(args.frontend_url)
    if url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost", "::1"} or url.username or url.password or url.path not in {"", "/"} or url.query or url.fragment:
        parser.error("Use the local HTTP frontend base URL.")
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as playwright:
        options = {"headless": True}
        if args.chromium:
            options["executable_path"] = args.chromium
        browser = playwright.chromium.launch(**options)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(args.frontend_url.rstrip("/") + "/evidence-reasoning", wait_until="networkidle")
            expect(page.get_by_role("heading", name="Recorded model evaluation")).to_be_visible()
            expect(page.get_by_text("201/300 correct", exact=True)).to_be_visible()
            page.get_by_role("button", name="NaN-NLI · negation stress test").click()
            expect(page.get_by_text("150/258 correct", exact=True)).to_be_visible()
            page.get_by_role("button", name="IndicXNLI · Marathi translation").click()
            expect(page.get_by_text("90/150 correct", exact=True)).to_be_visible()
            page.get_by_text("Confusion matrix and language breakdown", exact=True).click()
            page.locator("#validation-matrix").select_option("neural_top1")
            expect(page.get_by_text("Marathi (translated)", exact=True)).to_be_visible()
            page.get_by_text("Confidence calibration and performance", exact=True).click()
            expect(page.get_by_text("Machine-translated XNLI; underlying pair overlap", exact=False)).to_be_visible()
            with tempfile.TemporaryDirectory() as directory:
                with page.expect_download() as event:
                    page.get_by_role("button", name="Download aggregate report").click()
                file = Path(directory) / "report.json"
                event.value.save_as(file)
                report = json.loads(file.read_text(encoding="utf-8"))
                assert report["status"] == "real_local_inference_completed" and report["indic_mr"]["pairs"] == 150
                assert report["indic_mr"]["temperature_calibration"] is None
            if args.with_live_nli:
                page.get_by_role("button", name="Fill fictional multilingual example").click()
                page.locator("#reason-method").select_option("contextual_and_nli")
                with page.expect_response(lambda response: response.url.endswith("/analysis/evidence-reasoning") and response.request.method == "POST", timeout=60_000) as event:
                    page.get_by_role("button", name="Compare statements").click()
                response = event.value
                assert response.status == 200
                model = response.json()["nli"]
                assert model and model["revision"] == "0a71e92a985b6e1ad1828cf67ce9c459639c1dca"
                assert all(row["scores"] is not None for row in model["rows"])
                expect(page.get_by_text("Local NLI: MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli", exact=False).first).to_be_visible(timeout=30_000)
            assert not errors, errors
            print("PASS: validation tabs, confusion matrix, Marathi calibration limitation, report download, no page errors." +
                  (" Real model API/UI comparison also passed." if args.with_live_nli else " Live NLI not requested."))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
