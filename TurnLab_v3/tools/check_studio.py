"""Optional browser regression. Install Playwright in a separate tools environment."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.check_journey import follow_reference


def verify(page, guide):
    errors, requests = [], []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("request", lambda req: requests.append(req.url) if req.url.startswith(("https:", "http:")) else None)
    page.set_default_timeout(8000)
    page.goto(guide.as_uri())
    loc = page.locator
    expect(loc("#s-lab")).to_be_visible()
    loc("#s-toggle button").last.click()
    expect(loc("#s-plot")).to_have_attribute("aria-label", "513 个位置，共 17 页，末页 1 个有效位置")
    loc("#s-options button").first.click()
    expect(loc("#s-answer")).to_contain_text("512 B")
    loc("#s-options button").nth(1).click()
    expect(loc("#s-answer")).to_contain_text("判断正确")
    loc("#s-log").fill("测试记录 α")
    loc("#s-evidence button").first.click()
    expect(loc("#s-evidence table")).to_have_count(2)
    loc("#s-clear").click()
    records = ROOT / "examples/boundary"
    for order in ("asc","desc"):
        loc("#s-file").set_input_files(records/order/"summary.json")
        expect(loc("#s-evidence")).to_contain_text(order)
    expect(loc("#s-evidence")).to_contain_text("差异项")
    loc("#s-clear").click()
    broken = json.loads((records/"asc/summary.json").read_text(encoding="utf-8"))
    broken["rows"][0]["median_ms"] = 1e9
    loc("#s-file").set_input_files(dict(name="bad.json", mimeType="application/json",
                                          buffer=json.dumps(broken).encode()))
    expect(loc("#s-error")).to_contain_text("失败")
    loc("#s-links button").last.click()
    expect(loc("#hits pre")).to_contain_text("_paged_gqa")
    loc("#close").click()
    loc('.s-switch a[href="#trim"]').click()
    expect(loc(".s-seeds button")).to_have_count(32)
    expect(loc(".s-sample")).to_contain_text("1.893")
    loc(".s-seeds button").first.click()
    expect(loc(".s-sample")).to_contain_text("SEED 101")
    assert loc(".s-sample select option").count() >= 2
    loc(".s-sample select").select_option(index=1)
    expect(loc(".s-duration")).to_have_count(2)
    loc("#s-file").set_input_files(ROOT/"examples/retention.json")
    expect(loc("#s-evidence")).to_contain_text("载入的仿真")
    loc("#s-read").click()
    expect(loc("#c18 h1")).to_be_in_viewport()
    loc("#c18 .finish").click()
    loc("#c18 .exercise summary").first.click()
    loc("#c18 [data-action=again]").first.click()
    loc("#c18 .outcome [href='#talk-18']").click()
    expect(loc("#s-question")).to_have_value("18")
    loc("#s-start").click()
    expect(loc("#s-start")).to_have_text("暂停")
    loc("#s-reset").click()
    loc("#s-draft").fill("我的证据")
    loc("#s-reveal").click()
    loc("#s-rubric input").first.check()
    expect(loc("#s-grade")).to_contain_text("1 / 3")
    loc(".s-nav a[href='#paths']").click()
    loc("#s-tracks button").last.click()
    expect(loc(".s-lesson")).to_have_count(loc("article").count())
    expect(loc(".s-lesson").last).to_contain_text("已标记完成")
    expect(loc(".s-lesson").last).to_contain_text("自评 1/3")
    with page.expect_download() as event:
        loc("#s-export").click()
    with TemporaryDirectory() as folder:
        md = Path(folder)/"review.md"
        event.value.save_as(md)
        answer = md.read_text(encoding="utf-8")
        assert all(s in answer for s in ("我的证据", "测试记录 α", "首次判断　512 B", "最近判断　16 KiB", "再练　"))
    loc(".s-nav a[href='#home']").click()
    page.reload()
    expect(loc("#s-log")).to_have_value("测试记录 α")
    loc(".s-tools a[href='#top']").click()
    expect(loc(".hero")).to_be_in_viewport()
    loc("#quiz").click()
    expect(loc("#hits button")).to_have_count(loc("details.exercise").count())
    loc("#close").click()
    loc("#upload").set_input_files(ROOT/"examples/reference/results.json")
    loc("#tabs button").last.click()
    expect(loc("#panel")).to_contain_text("在线")
    page.set_viewport_size(dict(width=390,height=844))
    for key in ("home","trim","paths","talk-17","design","c17","c18","top"):
        page.goto(guide.as_uri()+"#"+key)
        expect(loc("#studio") if not key.startswith("c") and key!="top" else loc("main")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), key
    assert not errors, errors
    assert not requests, requests
    print("OK: predictions, diagrams, CPU samples, imports, invalid data, lesson/quiz, interview, progress, export, V2 replay and mobile. Offline.")


def verify_reading(page, guide):
    errors, requests = [], []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("request", lambda req: requests.append(req.url) if req.url.startswith(("https:", "http:")) else None)
    page.set_default_timeout(10000)
    url, loc = guide.as_uri(), page.locator
    page.goto(url)
    loc('.s-nav a[href="#reading"]').click()
    expect(loc("#r-pick option")).to_have_count(loc("article .r-bridge").count()+2)
    loc("#r-hours").fill("5")
    expect(loc("#r-ranges b")).to_have_text(["2 周","18 周","24 周"])
    loc("#r-guide").click()
    expect(loc("#r-manual")).to_contain_text("共 120 小时")
    embedded = loc('#r-manual a[data-source]')
    paths = embedded.evaluate_all("xs=>xs.map(a=>a.dataset.source)")
    assert 'docs/面试自测.md' in paths and 'practice/gemm_starter.py' in paths
    for i, path in enumerate(paths):
        embedded.nth(i).click()
        expect(loc('#hits pre')).to_be_visible()
        assert loc('#hits pre').text_content() == (ROOT/path).read_text(encoding='utf-8')
        loc('#close').click()
        expect(loc('#r-manual')).to_be_visible()
    print(f"OK: {len(paths)} guide links open the embedded documents and code.")
    loc("#r-guide").click()
    loc("#r-index").click()
    expect(loc("#r-shelf a")).to_have_count(27)
    loc("#r-index").click()
    loc('.r-ref[href="#read-ch7-3"]').click()
    book = page.frame_locator("#r-frame").locator
    expect(book("#ch7-3")).to_be_in_viewport()
    expect(book(".chapter")).to_have_count(27)
    expect(book(".quiz")).to_have_count(123)
    expect(book(".lab")).to_have_count(27)
    toggle = book("#lab-pages .modes button").last
    toggle.click()
    expect(toggle).to_have_attribute("aria-pressed","true")
    book("#ch7 .quiz summary").first.click()
    book("#ch7 .quiz [data-rate=again]").first.click()
    book("#ch7 .done").click()
    expect(book("#bookcount")).to_have_text("1 / 27")
    book('#ch7-3 + .turnlab-links [data-join="17"]').click()
    # 17 is also the default selection before the message from the book.
    expect(page).to_have_url(url + "#join-17")
    expect(loc("#r-frame")).to_be_hidden()
    expect(loc("#r-pick")).to_have_value("17")
    loc("#r-note").fill("用反序核对跨页假设")
    # A hidden frame can still receive the first pointer move in Chrome.
    # Confirm the real hit target before one click, then check the transition.
    checkbox = loc("#r-checks input").first
    expect(checkbox).not_to_be_checked()
    follow_reference(checkbox, mobile=False)
    expect(checkbox).to_be_checked()
    expect(loc("#r-state")).to_contain_text("原书已读 1 / 27")
    with page.expect_download() as data:
        loc("#s-export").click()
    with TemporaryDirectory() as folder:
        md = Path(folder)/"review.md"
        data.value.save_as(md)
        report = md.read_text(encoding="utf-8")
        assert all(t in report for t in ("用反序核对跨页假设","历史状态与显存管理","[x] 不看书"))
    page.reload()
    expect(loc("#r-hours")).to_have_value("5")
    expect(loc("#r-note")).to_have_value("用反序核对跨页假设")
    expect(loc("#r-checks input").first).to_be_checked()
    loc('#r-topic a[href="#c17"]').click()
    loc("#c17 .r-bridge summary").click()
    loc('#c17 .r-bridge a[href="#read-ch7-3"]').click()
    expect(book("#ch7-3")).to_be_in_viewport()
    expect(book("#ch7 .quiz").first).to_have_attribute("data-status", "again")
    expect(book("#ch7 .done")).to_have_attribute("aria-pressed", "true")
    loc("#r-return").click()
    expect(loc("#c17 h1")).to_be_in_viewport()
    # While the iframe is hidden change the viewport. A stale desktop scroll
    # offset used to land in chapter 18 even though the selector showed 24.
    page.set_viewport_size(dict(width=390,height=844))
    page.goto(url+"#read-ch24-2")
    expect(book("#ch24-2")).to_be_in_viewport()
    expect(book("#curr")).to_contain_text("24")
    book('#ch24-2 + .turnlab-links [data-join="coding"]').click()
    expect(page).to_have_url(url + "#join-coding")
    expect(loc("#r-frame")).to_be_hidden()
    expect(loc("#r-extra")).to_contain_text("practice.book_check --task A")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    follow_reference(loc("#r-topic button"), mobile=False)
    expect(loc("#hits pre")).to_contain_text("def audit(")
    loc("#close").click()
    loc('.r-quick a[href="#join-recovery"]').click()
    loc("#r-bw").fill("16")
    for value in ("90.5","70.5","--bw 16"):
        expect(loc("#r-extra")).to_contain_text(value)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    assert not requests, requests
    print("OK: companion textbook, two-way links, progress, diagrams, exercises, export, narrow viewport and both labs. Offline.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", help="e.g. chrome to use a locally installed Chrome")
    parser.add_argument("--guide", type=Path, default=ROOT/"TurnLab_v3_实验课.html")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        try:
            verify(browser.new_page(viewport={"width":1440,"height":900}), args.guide.resolve())
            verify_reading(browser.new_page(viewport={"width":1380,"height":970}), args.guide.resolve())
        finally:
            browser.close()
