"""Exercise the standalone sample and capture before/after evidence in Chromium."""
import argparse
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from scripts.serve import make_handler

TIMESTAMP = "2026-11-30T20:00:00+08:00"
NOTE = {
    "title": "窗边工作室",
    "category": "life",
    "processed_at": TIMESTAMP,
    "path": "/ai_notes/life/daily/sample.md",
}
SAMPLE_DATA = {
    "/data/config.json": {"dashboard_title": "Mindraft · 示例数据"},
    "/data/summaries.json": {
        "generated_at": TIMESTAMP,
        "daily_insight": "写几行笔记，再给自己泡一杯茶。",
        "domain_summaries": {
            "work": "把一件复杂的任务拆成几步。",
            "life": "在窗边留出一块能安静阅读的地方。",
            "growth": "写下实验结果，方便下次接着做。",
            "wellbeing": "写作结束后散步十分钟。",
            "identity": "喜欢安静、有规律的日常。",
        },
    },
    "/data/stats.json": {"generated_at": TIMESTAMP, "total_notes": 1},
    "/data/recent_notes.json": {"notes": [NOTE]},
    "/data/profile.json": {"mbti_description": "倾向于从独处和写作中整理思路。"},
    "/data/roadmap.json": {
        "nodes": [{
            "iso_week": "2026-W48",
            "trigger": "weekly",
            "note_count_at_time": 1,
            "description": "记录下一个可重复使用的晚间写作习惯。",
            "archived_at": TIMESTAMP,
            "tags": [],
        }],
    },
}


@contextmanager
def sample_server():
    dashboard = Path(__file__).resolve().parents[2] / "dashboard"
    with TemporaryDirectory() as vault:
        handler = make_handler({"notes_vault_path": vault}, dashboard)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}"
            finally:
                server.shutdown()
                thread.join()


def check_preview(base_url, output):
    origin = urlsplit(base_url).netloc

    def local_sample_only(route):
        url = urlsplit(route.request.url)
        if url.netloc != origin:
            raise AssertionError(f"Unexpected external request: {url.netloc}")
        if url.path in SAMPLE_DATA:
            route.fulfill(json=SAMPLE_DATA[url.path])
        else:
            route.continue_()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for width in (800, 1200):
            page = browser.new_page(viewport={"width": width, "height": 960})
            page.route("**/*", local_sample_only)
            page.goto(base_url)
            expect(page.get_by_text(SAMPLE_DATA["/data/summaries.json"]["daily_insight"])).to_be_visible()
            page.screenshot(path=output / f"before-dashboard-{width}.png", full_page=True)

            page.goto(f"{base_url}/world-preview.html")
            expect(page.get_by_text("离线示例", exact=True)).to_be_visible()
            expect(page.locator("#status")).to_have_text("示例场景循环播放中")
            expect(page.locator("#room canvas")).to_be_visible()
            expect(page.locator(".world-bubble")).to_be_visible(timeout=15_000)
            page.screenshot(path=output / f"after-world-preview-{width}.png", full_page=True)
            expect(page.locator(".world-bubble")).to_be_hidden(timeout=5000)
            expect(page.locator(".world-bubble")).to_be_visible(timeout=15_000)

            page.route("**/assets/resident.png", lambda route: route.abort())
            page.reload()
            expect(page.locator("#status")).to_contain_text("已保留静态预览")
            expect(page.locator("#room img")).to_be_visible()
            page.close()
        browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", help="Use an existing Dashboard server")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.url:
        check_preview(args.url.rstrip("/"), args.output)
    else:
        with sample_server() as base_url:
            check_preview(base_url, args.output)
    print("Browser smoke passed at 800px and 1200px")


if __name__ == "__main__":
    main()
