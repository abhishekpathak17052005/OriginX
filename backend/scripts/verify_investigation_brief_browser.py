"""Real Chromium smoke against a production frontend and isolated local backend.

Requires frontend npm ci, backend dependencies and Playwright + Chromium.
The existing optional web font is blocked so the test exercises offline fallback.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
from time import monotonic, sleep
from urllib.parse import urlsplit

import httpx

from verify_investigation_http import ORIGIN, ROOT, local_server
from verify_brief_export import verify

FRONTEND = ROOT / "frontend"


def main():
    from playwright.sync_api import sync_playwright, expect

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", help="Optional local Chromium executable")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, local_server(Path(tmp)/"qa.db") as (client, _, _):
        temp = Path(tmp)
        env = dict(os.environ, VITE_API_BASE_URL=str(client.base_url).rstrip("/"))
        vite = FRONTEND / "node_modules" / "vite" / "bin" / "vite.js"
        dist = temp/"frontend"
        subprocess.run(["node", str(vite), "build", "--outDir", str(dist), "--emptyOutDir"],
                       cwd=FRONTEND, env=env, check=True)
        with (temp/"preview.log").open("w") as log:
            server = subprocess.Popen(["node", str(vite), "preview", "--host", "127.0.0.1", "--port", "5173",
                                       "--strictPort", "--outDir", str(dist)], cwd=FRONTEND, env=env, stdout=log, stderr=log)
            try:
                deadline = monotonic()+15
                while True:
                    if server.poll() is not None or monotonic()>deadline:
                        raise RuntimeError("Isolated frontend preview failed to start. Port 5173 must be free.")
                    try:
                        if httpx.get(ORIGIN, timeout=1, trust_env=False).status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    sleep(.1)
                with sync_playwright() as playwright:
                    options = {"headless": True}
                    if args.chromium:
                        options["executable_path"] = args.chromium
                    browser = playwright.chromium.launch(**options)
                    try:
                        page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
                        errors, blocked = [], []
                        page.on("pageerror", lambda error: errors.append(str(error)))

                        def local_only(route):
                            u = urlsplit(route.request.url)
                            if u.scheme in {"blob", "data"} or (u.hostname == "127.0.0.1" and u.port in (5173, client.base_url.port)):
                                route.continue_()
                            else:
                                blocked.append(u.hostname)
                                route.abort()
                        page.route("**/*", local_only)
                        page.goto(ORIGIN, wait_until="domcontentloaded")
                        page.get_by_role("link", name="Try the demo").click()
                        page.get_by_role("button", name="Run fictional investigation").click()
                        results = page.get_by_role("region", name="Investigation results")
                        expect(results.get_by_text("Conflicting candidates", exact=True)).to_be_visible()
                        expect(results.get_by_text("Insufficient alignment", exact=True)).to_be_visible()
                        results.get_by_role("button", name="E1 · Support candidate").click()
                        selected = page.get_by_role("article", name="Selected evidence")
                        expect(selected.get_by_text("Original observations (2)")).to_be_visible()
                        expect(selected.get_by_text("Fictional repost", exact=False)).to_be_visible()
                        results.get_by_role("button", name="Discovery trace").click()
                        expect(results.get_by_text("Bounded local discovery")).to_be_visible()
                        results.get_by_role("button", name="Inspect E2", exact=True).click()
                        expect(selected.get_by_text("E2 · Prioritized from pool")).to_be_visible()
                        results.get_by_role("button", name="Review & export").click()
                        with page.expect_download() as event:
                            results.get_by_role("button", name="Export investigation brief").click()
                        file = temp/"fictional.json"
                        event.value.save_as(file)
                        exported = json.loads(file.read_text(encoding="utf-8"))
                        assert verify(exported) and exported["coverage"]["audited_pairs"] == 15
                        expected = client.post("/analysis/investigation-brief", json={"mode":"demo"}).json()
                        assert exported == expected

                        # Exercise real submitted flow, editing, error/retry and stale-report invalidation.
                        page.get_by_role("button", name="My evidence").click()
                        expect(results).to_have_count(0)
                        run = page.get_by_role("button", name="Investigate my evidence")
                        expect(run).to_be_disabled()
                        claim = "The training lasts 150 minutes."
                        page.get_by_label("Claim or claim parts").fill(claim)
                        page.get_by_label("Exact passage 1").fill(claim)
                        page.get_by_text("Source metadata (optional, unverified)").click()
                        url = page.get_by_label("Source URL (not fetched)")
                        url.fill("file:///invalid")
                        run.click()
                        expect(page.get_by_role("alert")).to_contain_text("Source URLs must be valid HTTP(S)")
                        url.fill("https://example.invalid/notice")
                        run.click()
                        expect(results.get_by_text("Support wording only",exact=True)).to_be_visible()
                        page.get_by_label("Exact passage 1").fill("Unrelated flowers.")
                        expect(results).to_have_count(0)
                        run.click()
                        expect(results.get_by_text("Insufficient alignment",exact=True)).to_be_visible()

                        page.set_viewport_size({"width": 390, "height": 844})
                        page.get_by_role("button", name="Fictional demo").click()
                        page.get_by_role("button", name="Run fictional investigation").click()
                        expect(results.get_by_text("Conflicting candidates", exact=True)).to_be_visible()
                        results.get_by_role("button", name="Evidence registry").click()
                        expect(selected).to_be_visible()
                        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
                        assert not errors, errors
                        assert set(blocked) <= {"fonts.googleapis.com", "fonts.gstatic.com"}, blocked
                        print("PASS: real browser landing, demo, shared evidence IDs, trace, verified JSON export, submitted validation/retry, stale-result reset and mobile width.")
                    finally:
                        browser.close()
            finally:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


if __name__ == "__main__":
    main()
