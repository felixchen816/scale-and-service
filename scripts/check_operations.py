"""Exercise multi-store decisions, dispatch, calibration and shipment audit locally."""

import argparse
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_browser import serve
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader


def check(browser, url, output, folder):
    page = browser.new_page(reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    responses = []
    page.on("response", lambda r: responses.append((r.status, r.url)) if r.status >= 400 else None)
    page.set_default_timeout(5500)
    el = page.locator

    def shot(name):
        assert not errors, errors
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
        if output:
            output.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=output / f"{name}.png")

    def get_file(kind):
        el("#export").click()
        with page.expect_download() as downloading:
            el(f'[data-file="{kind}"]').click()
        file = folder / downloading.value.suggested_filename
        downloading.value.save_as(file)
        return file

    page.set_viewport_size({"width": 1366, "height": 875})
    page.goto(url)
    assert not errors, errors
    expect(page).to_have_title("Supply chain · Scale & Service")
    expect(el(".brand")).to_have_text("Scale & Service")
    expect(el(".netHero")).to_contain_text("Pooled every 3 days")
    expect(el(".netHero")).to_contain_text("54 cases short")
    shot("network")
    page.pdf(prefer_css_page_size=True, path=folder / "network.pdf")
    assert len(PdfReader(folder / "network.pdf").pages) == 1
    el("[data-store]").first.click()
    expect(el("#stockCard tbody tr")).to_have_count(21)
    shot("stock-card")
    page.keyboard.press("Escape")
    page.evaluate("window.scrollTo(0,0)")
    page.set_viewport_size({"width": 375, "height": 812})
    shot("network-mobile")
    page.set_viewport_size({"width": 1560, "height": 950})
    el("#dStores").fill("180")
    el("#assumptions .primary").click()
    expect(el(".netHero")).to_contain_text("5,484 cases short")
    el("#netUndo").click()
    expect(el("#dStores")).to_have_value("120")
    el("#dTarget").fill("100")
    expect(el("#netStale")).to_be_visible()
    el("#assumptions .primary").click()
    expect(el(".netHero")).to_contain_text("Pooled every 2 days")
    expect(el(".netHero")).to_contain_text("No unfilled")
    el("#stress").click()
    expect(el(".netHero")).to_contain_text("No policy meets target")
    shot("capacity-risk")
    el("#growth").click()
    el("#growthTest button").click()
    expect(el("#growthResult")).to_contain_text("$14.31")
    expect(el("#growthResult")).to_contain_text("6,229")
    shot("expansion")
    page.keyboard.press("Escape")
    el("#netUndo").click()
    el("#netExport").click()
    with page.expect_download() as downloading:
        el("[data-nfile='excel']").click()
    net = folder / "network.xlsx"
    downloading.value.save_as(net)
    el("#netEdit").click()
    el("#emptyNet").click()
    el("#networkFile").set_input_files(net)
    expect(el("#n_target_pct")).to_have_value("100")
    el("#netRun").click()
    expect(el("#networkEditor")).not_to_be_visible()
    expect(el(".netHero")).to_contain_text("Pooled every 2 days")
    el("#profile").select_option("retail")
    expect(el("#network .heading")).to_contain_text("500 stores")
    el("#profile").select_option("sales")
    expect(el("#network .heading")).to_contain_text("40 stores")
    expect(el(".netHero")).to_contain_text("833 cases")
    shot("retail")
    el("#netEdit").click()
    el("[data-ntab='depots']").click()
    el("#nImport").click()
    el("#paste").fill("warehouse,daily_cost,holding\nCentral,120,0.05")
    el("#parse").click()
    expect(el("#col_dc")).to_have_value("0")
    el("#accept").click()
    el("#netRun").click()
    expect(el("#networkEditor")).not_to_be_visible()
    el('[data-rows="manifest"]').click()
    el("[data-store]").first.click()
    expect(el("#detailBody")).to_contain_text("Store deliveries")
    expect(el("#stockCard tbody tr")).to_have_count(14)
    page.keyboard.press("Escape")
    el('[data-view="dispatch"]').click()
    page.set_viewport_size({"width": 1366, "height": 875})
    assert not errors, errors
    expect(el("#decision")).to_contain_text("$1,036")
    shot("dispatch")
    page.set_viewport_size({"width": 375, "height": 812})
    shot("dispatch-mobile")
    page.set_viewport_size({"width": 1560, "height": 950})
    el("[data-order='5']").click()
    expect(el("#offers")).to_contain_text("4s")
    shot("offer")
    page.keyboard.press("Escape")
    el("#buffer").fill("9")
    expect(el("#banner")).to_contain_text("Unapplied")
    el("#quick button").click()
    expect(el("#decision")).to_contain_text("$921")
    expect(el("#decision")).to_contain_text("14 / 14")
    manifest = get_file("manifest")
    with manifest.open(encoding="utf-8-sig") as file:
        orders = list(csv.DictReader(file))
    assert len(orders) == 14 and sum(int(o["freight_cents"]) for o in orders) == 92100
    book = get_file("workbook")
    replay = get_file("json")
    assert str(json.loads(replay.read_bytes())["buffer_min"]) == "9"
    for path in (book, replay):
        el("#undo").click()
        el("#edit").click()
        el("#planFile").set_input_files(path)
        expect(el("#setting_buffer_min")).to_have_value("9")
        el("#run").click()
        expect(el("#editor")).not_to_be_visible()
        expect(el("#decision")).to_contain_text("$921")
    el("[data-plan='requested']").click()
    expect(el("#decision")).to_contain_text("11 / 14")
    el("#gantt").scroll_into_view_if_needed()
    shot("schedule")
    page.goto(url + "#dispatch")
    pdf = page.pdf(prefer_css_page_size=True, path=folder / "memo.pdf")
    assert pdf and len(PdfReader(folder / "memo.pdf").pages) == 1
    el("#edit").click()
    el("#new").click()
    el("#setting_as_of").fill("2026-03-10 08:00")
    el("#setting_horizon").fill("2026-03-10 20:00")
    el("#setting_timezone").fill("Asia/Shanghai")
    el("#import").click()
    el("#paste").fill(
        "Order Number,Qty,Destination,Packed At,Due Date,Service\n"
        '00032,4,"West, Zone",2026-03-10 09:00,2026-03-10 18:00,Local'
    )
    el("#parse").click()
    expect(el("#col_id")).to_have_value("0")
    el("#accept").click()
    el("[data-tab='quotes']").click()
    el("#import").click()
    el("#paste").fill(
        "lane\tservice\tcutoff\tdeparture\ttransit_min\tprice\n"
        "West, Zone\tLocal\t2026-03-10 09:00\t2026-03-10 10:00\t120\t-30"
    )
    el("#parse").click()
    el("#accept").click()
    el("#run").click()
    expect(el("#editor .failure")).to_contain_text("price")
    expect(el("[data-field='price']")).to_have_value("-30")
    el("[data-field='price']").fill("30")
    el("#run").click()
    expect(el("#decision")).to_contain_text("$30")
    expect(el("#orders")).to_contain_text("00032")
    expect(el("#orders")).to_contain_text("Protect pickup")
    el("#edit").click()
    el("#demo").click()
    el("#run").click()
    expect(el("#decision")).to_contain_text("$1,036")
    el('[data-view="production"]').click()
    expect(el("#h-results")).to_contain_text("11.873")
    shot("production")
    el("#h-preview").click()
    el("#h-quantile").select_option("p90")
    el("#h-apply").click()
    expect(el("#dispatch")).to_be_visible()
    expect(el("#decision")).not_to_contain_text("$1,036")
    el('[data-view="deliveries"]').click()
    expect(page).to_have_title("Delivery history · Scale & Service")
    expect(el("#h-results")).to_contain_text("798")
    shot("deliveries")
    el("#h-query").fill("DN-1580")
    expect(el("#h-results")).to_contain_text("Mozambique")
    assert not errors, errors
    # The sole expected failure is the deliberate negative quote test.
    assert responses == [(422, url + "/api/ops/dispatch?compact=true")], responses
    print("Operations browser passed", browser.version, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as folder, serve() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel)
        try:
            check(browser, url, args.screenshots, Path(folder))
        finally:
            browser.close()
