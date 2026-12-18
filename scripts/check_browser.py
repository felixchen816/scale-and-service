"""Exercise the local release in a fresh Chromium profile. No remote page loads."""

import argparse
import json
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def serve():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "factory_twin.web:app",
            "--app-dir",
            "src",
            "--port",
            str(port),
            "--no-access-log",
        ],
        cwd=ROOT,
    )
    try:
        for _ in range(100):
            try:
                with urlopen(url + "/health", timeout=1) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("Server did not start")
        yield url
    finally:
        server.terminate()
        server.wait(timeout=10)


def check(browser, url, output, folder, layout_only):
    page = browser.new_page(reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(7000)
    page.goto(url+"/lab")
    expect(page).to_have_title("Scale & Service · Production & shipping")
    expect(page.locator(".brand")).to_have_text("Scale & Service")
    print("Browser", browser.version, flush=True)

    def shot(name, full=False):
        if output:
            output.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=output / f"{name}.png", full_page=full)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name

    def action(name):
        page.locator(f'[data-action="{name}"]').click()

    def done():
        expect(page.locator("#results")).to_have_attribute("aria-busy", "false")

    def get_file(kind):
        action("export")
        with page.expect_download() as downloading:
            page.locator(f'[data-download="{kind}"]').click()
        dest = folder / downloading.value.suggested_filename
        downloading.value.save_as(dest)
        done()
        return dest

    for name, w, h in [("wide", 1680, 1050), ("mobile", 375, 812), ("laptop", 1366, 850)]:
        page.set_viewport_size({"width": w, "height": h})
        shot(name, name == "mobile")
    expect(page.locator("h1")).to_have_text("2 presses + Standard")
    assert page.locator("[data-plan]").count() == 4
    if layout_only:
        return
    page.locator('[data-plan="P01"] button').focus()
    page.keyboard.press("Enter")
    expect(page.locator("#inspection")).to_have_attribute("data-id", "P01")
    expect(page.locator(".verdict")).to_contain_text("10 min late")
    expect(page.locator(".trace tbody tr").last).to_contain_text("12")
    page.locator("#pickup").fill("9")
    expect(page.locator("#status")).to_contain_text("stale")
    shot("stale")
    action("run")
    expect(page.locator("h1")).to_have_text("1 press + Express")
    expect(page.locator(".hero")).to_contain_text("missing the Standard pickup at 9")
    expect(page.locator(".total strong")).to_have_text("$100")
    shot("earlier")
    scenario = get_file("scenario")
    assert json.loads(scenario.read_text())["services"][0]["pickups"][0] == 9
    results = json.loads(get_file("results").read_text())
    assert results["best_id"] == "P02"
    assert "P02" in get_file("orders").read_text()
    assert "10000" in get_file("costs").read_text()
    page.reload()
    expect(page.locator("h1")).to_have_text("2 presses + Standard")
    page.locator("#file").set_input_files(scenario)
    expect(page.locator("h1")).to_have_text("1 press + Express")
    assert json.loads(get_file("results").read_text()) == results
    action("reset")
    expect(page.locator("#pickup")).to_have_value("10")
    page.locator("#charge").fill("60")
    action("run")
    expect(page.locator(".delta")).to_contain_text("Tied")
    action("undo")
    expect(page.locator("#charge")).to_have_value("35")
    action("earlier")
    expect(page.locator("h1")).to_have_text("1 press + Express")
    action("clone")
    expect(page.locator("#example")).to_have_value("custom")
    action("edit")
    field = page.get_by_label("Shift minutes")
    field.fill("0")
    action("apply")
    expect(page.locator("#editor-error")).to_contain_text("minutes")
    expect(field).to_have_value("0")
    shot("error")
    field.fill("30")
    action("apply")
    expect(page.locator("#editor")).not_to_be_visible()

    def memo_test():
        action("export")
        with page.expect_popup() as popup:
            page.locator('[data-download="memo"]').click()
        memo = popup.value
        expect(memo.locator("h1")).to_be_visible()
        dest = folder / "memo.pdf"
        memo.pdf(path=dest, prefer_css_page_size=True)
        expect(memo).to_have_title("Scale & Service · Decision memo")
        pages = PdfReader(dest).pages
        assert len(pages) == 1
        assert "Scale & Service" in " ".join(pages[0].extract_text().split())
        memo.close()

    memo_test()
    page.locator("#example").select_option("shift")
    expect(page.locator("#plans tbody tr")).to_have_count(48)
    memo_test()
    page.locator('[data-plan="P01"] button').click()
    expect(page.locator("#inspection")).to_have_attribute("data-id", "P01")
    page.locator("#order").select_option("2")
    expect(page.locator(".verdict")).to_contain_text("22 min late")
    expect(page.locator(".trace-title")).to_contain_text("PO-509")
    shot("shift", True)
    page.set_viewport_size({"width": 375, "height": 812})
    page.locator("#timeline").evaluate("el => el.scrollIntoView({block:'center'})")
    shot("shift-mobile")
    page.set_viewport_size({"width": 1366, "height": 850})
    page.evaluate("window.scrollTo(0,0)")
    # Hold a real request to inspect the waiting state, then exercise HTTP 429 recovery.
    held = []
    page.route("**/view?*", lambda route: held.append(route))
    action("run")
    expect(page.locator("#status")).to_contain_text("Running")
    shot("busy")
    page.wait_for_timeout(120)
    held[0].fulfill(status=429, json={"detail": "Planner busy. Please retry."})
    expect(page.locator("#status")).to_contain_text("retry")
    page.unroute("**/view?*")

    def load_case(scenario):
        page.locator("#file").set_input_files(
            {
                "name": "variation.json",
                "mimeType": "application/json",
                "buffer": json.dumps(scenario).encode(),
            }
        )
        expect(page.locator("#editor")).not_to_be_visible()
        done()

    from benchmark import stress

    load_case(json.loads(stress()))
    expect(page.locator("#plans tbody tr")).to_have_count(96)
    memo_test()
    data = results["scenario"]
    data["services"][1]["pickups"] = []
    load_case(data)
    expect(page.locator("h1")).to_have_text("No feasible plan")
    expect(page.locator("#plans")).to_contain_text("Unserved")
    shot("infeasible")
    data["minutes"] = 8
    load_case(data)
    expect(page.locator(".verdict")).to_contain_text("Pending")
    expect(page.locator(".details")).to_contain_text("Unknown")
    data["orders"] = []
    page.locator("#file").set_input_files(
        {"name": "empty.json", "mimeType": "application/json", "buffer": json.dumps(data).encode()}
    )
    expect(page.locator("h1")).to_have_text("No orders")
    shot("empty")
    page.locator("#file").set_input_files(
        {"name": "bad.json", "mimeType": "application/json", "buffer": b"{bad"}
    )
    expect(page.locator("#editor-error")).to_contain_text("JSON")
    expect(page.locator("textarea")).to_have_value("{bad")
    page.keyboard.press("Escape")
    page.goto(url + "/factory")
    expect(page).to_have_title("Factory simulation · Scale & Service")
    expect(page.locator("body")).to_contain_text("Best Scenario (matched): baseline")
    page.get_by_text("Back to shipping planner").click()
    expect(page.locator("#workspace")).to_be_visible()
    assert not errors, errors
    print("Browser workflow passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", help="e.g. chrome to use locally installed Google Chrome")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--layout-only", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as folder, serve() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel)
        try:
            check(browser, url, args.screenshots, Path(folder), args.layout_only)
        finally:
            browser.close()
