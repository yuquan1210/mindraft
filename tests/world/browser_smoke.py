"""Exercise generated scenes and offline fallbacks in Chromium."""
import argparse
import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from scripts.note_sections import read_note_frontmatter, section_href, write_section_note
from scripts.process_notes import write_ai_notes
from scripts.related_notes import generate_related_notes
from scripts.serve import make_handler

TIMESTAMP = "2026-11-30T20:00:00+08:00"
NOTE = {
    "title": "窗边工作室",
    "category": "life",
    "processed_at": TIMESTAMP,
    "path": "/ai_notes/life/daily/sample.md",
}
SLUG_NOTE = {
    **NOTE,
    "title": "productive-friday",
    "path": "/ai_notes/life/daily/productive-friday.md",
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
        "tag_candidates": {
            "晚间写作": {"status": "active", "count": 3},
            "阅读": {"status": "pending", "count": 1},
        },
    },
    "/data/stats.json": {"generated_at": TIMESTAMP, "total_notes": 1},
    "/data/recent_notes.json": {"notes": [NOTE, SLUG_NOTE]},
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
def sample_server(vault=None):
    dashboard = Path(__file__).resolve().parents[2] / "dashboard"
    with TemporaryDirectory() as empty_vault:
        handler = make_handler({"notes_vault_path": vault or empty_vault}, dashboard)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}"
            finally:
                server.shutdown()
                thread.join()


def route_sample_data(page, base_url):
    origin = urlsplit(base_url).netloc

    def local_sample_only(route):
        url = urlsplit(route.request.url)
        if url.netloc != origin:
            raise AssertionError(f"Unexpected external request: {url.netloc}")
        if url.path == "/data/scene.json":
            route.fulfill(status=404)
        elif url.path in SAMPLE_DATA:
            route.fulfill(json=SAMPLE_DATA[url.path])
        else:
            route.continue_()

    page.route("**/*", local_sample_only)


def check_dashboard(page, base_url, output, width):
    route_sample_data(page, base_url)
    now = datetime.now(timezone.utc)
    page.clock.install(time=now)
    page.clock.pause_at(now + timedelta(seconds=1))
    page.goto(base_url)
    expect(page.locator("#daily-insight-text")).to_have_text(SAMPLE_DATA["/data/summaries.json"]["daily_insight"])
    expect(page.locator("#profile-text")).to_have_text(SAMPLE_DATA["/data/profile.json"]["mbti_description"])
    expect(page.locator("#roadmap-list li")).to_have_count(1)
    expect(page.locator("#recent-notes-list a")).to_have_text([NOTE["title"], "Productive Friday"])
    expect(page.get_by_role("link", name="Productive Friday")).to_have_attribute("href", SLUG_NOTE["path"])
    expect(page.locator("#domain-list dt")).to_have_text(["工作", "生活", "成长", "身心", "自我"])
    expect(page.locator("#active-tags-list li")).to_have_count(1)
    expect(page.locator("#active-tags-list li")).to_contain_text("晚间写作")
    expect(page.locator("#active-tags-list .tag-count")).to_have_text("3 篇")
    expect(page.locator(".site-header nav a")).to_have_text(["概览", "分类笔记", "关系图"])
    expect(page.locator(".site-header time")).to_have_count(0)
    expect(page.get_by_role("heading", name="五域观察")).to_be_visible()
    expect(page.get_by_role("heading", name="记忆档案")).to_be_visible()
    expect(page.get_by_text("离线示例", exact=True)).to_be_visible()
    button = page.get_by_role("button", name="暂停", exact=True)
    expect(button).to_be_visible()
    expect(button).to_have_attribute("data-icon", "pause")
    expect(button).to_have_text("")
    canvas = page.locator("#world-room canvas")
    expect(canvas).to_have_attribute("width", "1024")
    expect(canvas).to_have_attribute("height", "768")
    room = page.locator("#world-section").bounding_box()
    insight = page.locator("#daily-insight-section").bounding_box()
    assert canvas.bounding_box()["width"] >= 560, "The desktop room should have a wide stage"
    assert insight["y"] >= room["y"] + room["height"], "The insight belongs below the room"
    assert abs(insight["width"] - room["width"]) <= 1, "The insight and room should fill the same column"
    if width == 1200:
        assert page.locator("#daily-insight-text").bounding_box()["width"] >= 940, "Use the full reading panel"
    page.clock.run_for(700)
    playing = canvas.screenshot()

    button.click(force=True)
    expect(page.locator("#world-status")).to_have_text("示例场景已暂停")
    page.clock.run_for(1200)
    assert canvas.screenshot() == playing, "The scene moved while paused"
    page.screenshot(path=output / f"dashboard-world-paused-{width}.png")

    play = page.get_by_role("button", name="播放", exact=True)
    expect(play).to_have_attribute("data-icon", "play")
    expect(play).to_have_text("")
    play.click(force=True)
    page.clock.run_for(500)
    assert canvas.screenshot() != playing, "The scene did not resume"
    page.evaluate("""() => {
        Object.defineProperty(document, 'hidden', {configurable: true, value: true});
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    backgrounded = canvas.screenshot()
    page.clock.run_for(1000)
    assert canvas.screenshot() == backgrounded, "The scene moved in the background"
    page.evaluate("""() => {
        delete document.hidden;
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    page.clock.run_for(7400)
    expect(page.locator("#world-room .world-bubble")).to_be_visible()
    page.screenshot(path=output / f"dashboard-world-{width}.png")


def check_note_browser(browser, base_url, output):
    entries = [
        {"title": "quiet-reading", "category": "life", "subcategory": "reading", "summary": "周末读完一章。",
         "journal_date": "2026-12-02", "path": "ai_notes/life/reading/晨读 café.md"},
        {"title": "working-notes", "category": "work", "subcategory": "planning", "summary": "整理交付步骤。",
         "journal_date": "2026-12-02", "path": "ai_notes/work/planning/working-notes.md"},
        {"title": "weeknight-reading", "category": "life", "subcategory": "reading", "summary": "开始读一本新书。",
         "journal_date": "2026-11-30", "path": "ai_notes/life/reading/weeknight-reading.md"},
        {"title": "window-herbs", "category": "life", "subcategory": "gardening", "summary": "给香草换盆。",
         "journal_date": None, "path": "ai_notes/life/gardening/window-herbs.md"},
    ]
    entries.extend(
        {**entries[3], "title": f"plant-observation-{index}",
         "path": f"ai_notes/life/gardening/plant-observation-{index}.md"}
        for index in range(97)
    )
    page = browser.new_page(viewport={"width": 390, "height": 860}, color_scheme="dark")
    route_sample_data(page, base_url)
    page.route("**/note-catalog.json?*", lambda route: route.fulfill(json={"notes": entries}))

    def note_body(route):
        if "caf%C3%A9" in route.request.url:
            route.fulfill(body="---\ntitle: hidden frontmatter\n---\n\n周末在窗边读了半小时。\n下次从第二章接着读。")
        elif route.request.url.endswith("/working-notes.md"):
            route.fulfill(body="<script>raw text</script>")
        else:
            route.fulfill(status=404)

    page.route("**/ai_notes/**", note_body)
    requests = []
    page.on("request", lambda request: requests.append(urlsplit(request.url).path))
    page.goto(base_url)
    expect(page.locator("#world-room canvas")).to_be_visible()
    expect(page.locator("#note-browser")).to_have_count(0)
    assert "/note-catalog.json" not in requests
    requests.clear()
    page.get_by_role("link", name="分类笔记").click()
    expect(page).to_have_url(f"{base_url.rstrip('/')}/notes.html")
    expect(page.get_by_role("heading", name="分类笔记", level=1)).to_be_visible()
    expect(page.get_by_role("link", name="分类笔记")).to_have_attribute("aria-current", "page")
    expect(page.locator(".site-header nav a")).to_have_text(["概览", "分类笔记", "关系图"])
    listing = page.locator("#note-browser-list")
    expect(listing.locator("li")).to_have_count(50)
    assert not any(path.startswith(("/fixtures/", "/assets/", "/vendor/", "/data/scene.json"))
                   for path in requests), requests
    top_pager = page.get_by_role("navigation", name="分类笔记分页")
    bottom_pager = page.get_by_role("navigation", name="列表底部分页")
    expect(top_pager).to_have_text("第 1 / 3 页")
    expect(top_pager.get_by_role("button", name="上一页")).to_be_disabled()
    next_page = bottom_pager.get_by_role("button", name="下一页")
    expect(next_page).to_have_attribute("data-icon", "next")
    expect(next_page).to_have_text("")
    first_page_titles = listing.locator("strong").all_text_contents()
    next_page.press("Enter")
    expect(top_pager).to_have_text("第 2 / 3 页")
    expect(page).to_have_url(f"{base_url}/notes.html?page=2")
    expect(listing.locator("li")).to_have_count(50)
    assert set(first_page_titles).isdisjoint(listing.locator("strong").all_text_contents())
    top_pager.get_by_role("button", name="下一页").click()
    expect(top_pager).to_have_text("第 3 / 3 页")
    expect(listing.locator("li")).to_have_count(1)
    expect(top_pager.get_by_role("button", name="下一页")).to_be_disabled()
    page.go_back()
    expect(top_pager).to_have_text("第 2 / 3 页")

    page.get_by_label("领域").select_option("life")
    page.get_by_label("子类").select_option("reading")
    expect(top_pager).to_have_text("第 1 / 1 页")
    expect(bottom_pager).to_be_hidden()
    expect(listing.locator("strong")).to_have_text(["Quiet Reading", "Weeknight Reading"])
    expect(listing.locator("time")).to_have_text(["2026-12-02", "2026-11-30"])
    listing.locator("summary").first.focus()
    page.keyboard.press("Enter")
    expect(listing.locator(".note-browser-body").first).to_have_text(
        "周末在窗边读了半小时。 下次从第二章接着读。"
    )
    expect(listing.get_by_role("link", name="打开生成笔记")).to_have_attribute(
        "href", "/ai_notes/life/reading/%E6%99%A8%E8%AF%BB%20caf%C3%A9.md"
    )
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    dark_background = page.locator("body").evaluate("body => getComputedStyle(body).backgroundColor")
    assert dark_background == "rgb(37, 40, 34)"
    assert listing.locator("details").first.evaluate("row => parseFloat(getComputedStyle(row).borderRadius)") >= 12
    page.screenshot(path=output / "category-browser-synthetic-mobile.png")
    page.emulate_media(color_scheme="light")
    expect(page.locator("body")).to_have_css("background-color", "rgb(245, 240, 229)")
    page.emulate_media(color_scheme="dark")

    listing.locator("summary").nth(1).click()
    expect(listing.locator(".note-browser-body").nth(1)).to_contain_text("无法读取正文")
    listing.locator("summary").first.click()
    page.locator("#note-browser").screenshot(path=output / "category-browser-missing-note.png")
    page.get_by_label("领域").select_option("work")
    expect(listing.locator("strong")).to_have_text(["Working Notes"])
    listing.locator("summary").click()
    expect(listing.locator(".note-browser-body")).to_have_text("<script>raw text</script>")
    expect(listing.locator("script")).to_have_count(0)
    page.get_by_label("领域").select_option("growth")
    expect(page.locator("#note-browser-status")).to_have_text("此分类下没有生成笔记。")
    page.get_by_role("link", name="概览").click()
    expect(page.get_by_role("heading", name="今日手记", level=1)).to_be_visible()
    page.goto(f"{base_url.rstrip('/')}/#note-browser")
    expect(page).to_have_url(f"{base_url.rstrip('/')}/notes.html")
    page.close()


def check_single_file_note_browser(browser, output):
    reading = {
        "title": "窗边阅读", "category": "life/reading", "summary": "整理读书记录。",
        "rewritten_content": "周末读完第二章。\n\n下次从第三章接着读。",
    }
    coding = {
        "title": "代码练习", "category": "growth/coding", "summary": "记录运行结果。",
        "rewritten_content": "```html\n<script>示例代码</script>\n```",
    }
    legacy = {
        **reading, "title": "周一晚读", "summary": "摘录开篇。",
        "rewritten_content": "晚饭后读完序言，记下了两个想回顾的段落。",
    }
    with TemporaryDirectory() as vault:
        target = write_section_note(Path(vault), "2026-12-02.md", [reading, coding],
                                    previous={"last_section_number": 5})
        write_ai_notes(Path(vault), "2026-11-30.md", [legacy])
        for index in range(1, 51):
            journal_date = datetime(2026, 12, 2) + timedelta(days=index)
            write_section_note(Path(vault), journal_date.strftime("%Y-%m-%d.md"),
                               [{**coding, "title": f"练习 {index}"}])
        with sample_server(vault) as base_url:
            page = browser.new_page(viewport={"width": 390, "height": 860}, color_scheme="dark")
            route_sample_data(page, base_url)
            page.goto(f"{base_url}/notes.html")
            page.get_by_label("领域").select_option("life")
            page.get_by_label("子类").select_option("reading")
            listing = page.locator("#note-browser-list")
            expect(listing.locator("strong")).to_have_text(["窗边阅读", "周一晚读"])
            listing.locator("summary").first.click()
            listing.locator("summary").last.click()
            expect(listing.locator(".note-browser-body").first).to_have_text(reading["rewritten_content"])
            expect(listing.locator(".note-browser-body").last).to_have_text(legacy["rewritten_content"])
            expect(listing.get_by_role("link", name="打开分类段落")).to_be_visible()
            expect(listing.get_by_role("link", name="打开生成笔记")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            page.locator("#note-browser").screenshot(path=output / "single-file-mixed-mobile.png")

            page.get_by_label("领域").select_option("growth")
            page.get_by_label("子类").select_option("coding")
            pager = page.get_by_role("navigation", name="分类笔记分页")
            pager.get_by_role("button", name="下一页").click()
            expect(pager).to_have_text("第 2 / 2 页")
            page_url = f"{base_url}/notes.html?domain=growth&subcategory=coding&page=2"
            expect(page).to_have_url(page_url)
            listing.locator("summary").click()
            expect(listing.locator(".note-browser-body")).to_have_text(coding["rewritten_content"])
            open_section = listing.get_by_role("link", name="打开分类段落")
            expect(open_section).to_have_attribute("data-icon", "forward")
            expect(open_section).to_have_text("")
            open_section.press("Enter")
            expect(page.locator("section:target h1")).to_have_text("代码练习")
            expect(page.locator("section:target pre")).to_have_text(coding["rewritten_content"])
            expect(page.locator("section script")).to_have_count(0)
            expect(page.locator("section")).to_have_count(1)
            expect(page.get_by_role("link", name="查看 Markdown 文件")).to_have_text("")
            back = page.get_by_role("link", name="返回分类笔记")
            expect(back).to_have_attribute("data-icon", "back")
            expect(back).to_have_text("")
            expect(back).to_be_in_viewport()
            page.get_by_text("同篇其他段落", exact=True).click()
            page.get_by_role("link", name="窗边阅读").click()
            expect(page.locator("section:target h1")).to_have_text("窗边阅读")
            page.get_by_role("button", name="切换到浅色").click()
            expect(page.locator("body")).to_have_css("background-color", "rgb(245, 240, 229)")
            back.press("Enter")
            expect(page).to_have_url(page_url)
            expect(page.get_by_label("领域")).to_have_value("growth")
            expect(page.get_by_label("子类")).to_have_value("coding")
            expect(pager).to_have_text("第 2 / 2 页")
            page.get_by_role("button", name="切换到深色").click()

            listing.locator("summary").click()
            page.get_by_label("领域").select_option("life")
            target.unlink()
            listing.locator("summary").first.click()
            expect(listing.locator(".note-browser-body").first).to_contain_text("无法读取正文")
            page.locator("#note-browser").screenshot(path=output / "single-file-missing-section.png")
            page.close()


def graph_point(page, title):
    """Locate a note on the unzoomed graph for real pointer interaction."""
    return page.evaluate("""async title => {
        const { layoutNoteGraph } = await import('/note-graph-layout.mjs');
        const data = await fetch('/note-graph.json').then(response => response.json());
        const { positions, width, height } = layoutNoteGraph(data.nodes, data.edges);
        const { width: w, height: h } = document.querySelector('#graph-canvas').getBoundingClientRect();
        const scale = Math.max(0.015, Math.min((w - 26) / width, (h - 46) / height, 1.8));
        const point = positions.get(data.nodes.find(note => note.title === title).id);
        return { x: point.x * scale + (w - width * scale) / 2, y: point.y * scale + (h - height * scale) / 2 + 6 };
    }""", title)


def check_related_note_browser(browser, output):
    with TemporaryDirectory() as vault:
        def section(filename, title, text):
            path = write_section_note(Path(vault), filename, [{
                "category": "work/projects", "title": title, "summary": "工具借还登记表",
                "rewritten_content": text,
            }])
            return section_href(read_note_frontmatter(path)["sections"][0]["id"])

        first = section("2026-12-01.md", "拟定工具交接表", "在维修站试填工具交接表 ATLAS-37。")
        second = section("2026-12-04.md", "工具交接表试用回顾", "根据 ATLAS-37 的试用反馈，给归还日期加了提醒。")
        third = section("2026-12-09.md", "交接表正式启用", "ATLAS-37 加入归还提醒后，维护团队开始正式使用交接表。")
        other = section("2026-12-05.md", "另一家店的工具登记", "参观了另一家店的工具架并了解其登记流程。")
        reasons = {
            ("2026-12-01", "2026-12-04"): "试填工具交接表后，团队根据反馈加入了归还提醒。",
            ("2026-12-01", "2026-12-09"): "同一份工具交接表从维修站试填推进到团队正式使用。",
            ("2026-12-04", "2026-12-09"): "试用时加入的归还提醒随交接表一起正式启用。",
        }

        def evaluate(system, user):
            payload = json.loads(user)
            links = []
            for number, ids in payload["pairs"].items():
                sections = [payload["sections"][str(key)] for key in ids]
                if all("ATLAS-37" in item["lines"]["3"] for item in sections):
                    dates = tuple(sorted(item["date"] for item in sections))
                    links.append({"pair": int(number), "reason": reasons[dates], "evidence": [3, 3]})
            return {"links": links}

        model = Mock()
        model.chat_json.side_effect = evaluate
        with patch("scripts.related_notes.get_llm", return_value=model):
            generate_related_notes({"notes_vault_path": vault})

        with sample_server(vault) as base_url:
            page = browser.new_page(viewport={"width": 390, "height": 860}, color_scheme="dark")
            page.goto(base_url + first)
            related = page.get_by_role("complementary", name="相关笔记")
            expect(related.locator("p")).to_have_text([reasons[("2026-12-01", "2026-12-09")],
                                                      reasons[("2026-12-01", "2026-12-04")]])
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            page.screenshot(path=output / "related-notes-mobile.png", full_page=True)
            related.get_by_role("link", name="工具交接表试用回顾").press("Enter")
            expect(page).to_have_url(base_url + second)
            expect(page.locator("section:target h1")).to_have_text("工具交接表试用回顾")
            expect(related.get_by_role("link", name="拟定工具交接表")).to_have_attribute("href", first)
            page.get_by_role("link", name="查看关系图").press("Enter")
            expect(page.get_by_role("heading", name="笔记关系图")).to_be_visible()
            expect(page.get_by_role("status")).to_have_text("4 篇笔记 · 3 条已核验关联")
            expect(page.get_by_role("heading", name="2026-12-04")).to_be_visible()
            detail = page.locator("#graph-detail")
            expect(detail).to_contain_text("工具借还登记表")
            detail.get_by_role("button", name="2026-12-09").press("Space")
            expect(detail.get_by_role("heading", name="关联理由")).to_be_visible()
            expect(detail).to_contain_text(reasons[("2026-12-04", "2026-12-09")])
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            page.screenshot(path=output / "global-graph-edge-mobile.png", full_page=True)
            detail.get_by_role("link", name="交接表正式启用").press("Enter")
            expect(page).to_have_url(base_url + third)
            expect(page.locator("section:target h1")).to_have_text("交接表正式启用")
            page.goto(base_url + other)
            expect(related).to_have_count(0)
            expect(page.get_by_role("link", name="返回分类笔记")).to_have_attribute("href", "/notes.html")
            page.screenshot(path=output / "related-notes-empty-mobile.png", full_page=True)
            page.close()

            desktop = browser.new_page(viewport={"width": 1200, "height": 840}, color_scheme="light")
            desktop.goto(base_url)
            desktop.get_by_role("link", name="关系图", exact=True).click()
            expect(desktop.get_by_role("status")).to_have_text("4 篇笔记 · 3 条已核验关联")
            canvas = desktop.locator("#graph-canvas")
            second_point = graph_point(desktop, "2026-12-04")
            third_point = graph_point(desktop, "2026-12-09")
            canvas.hover(position=second_point)
            inspector = desktop.locator("#graph-detail")
            expect(inspector.get_by_role("heading", name="2026-12-04")).to_be_visible()
            expect(inspector).to_contain_text("工具借还登记表")
            desktop.screenshot(path=output / "global-graph-hover-desktop.png", full_page=True)
            midpoint = {axis: (second_point[axis] + third_point[axis]) / 2 for axis in ("x", "y")}
            canvas.click(position=midpoint)
            expect(inspector).to_contain_text(reasons[("2026-12-04", "2026-12-09")])
            snapshot = canvas.evaluate("canvas => canvas.toDataURL()")
            desktop.get_by_role("button", name="放大", exact=True).click()
            assert canvas.evaluate("canvas => canvas.toDataURL()") != snapshot
            desktop.get_by_role("button", name="适应画布").click()
            desktop.get_by_label("定位笔记").select_option(label="2026-12-05")
            expect(inspector.get_by_role("link", name="另一家店的工具登记")).to_have_attribute("href", other)
            expect(inspector.get_by_text("关联笔记", exact=True)).to_have_count(0)
            snapshot = canvas.evaluate("canvas => canvas.toDataURL()")
            area = canvas.bounding_box()
            desktop.mouse.move(area["x"] + 32, area["y"] + 76)
            desktop.mouse.down()
            desktop.mouse.move(area["x"] + 72, area["y"] + 108)
            desktop.mouse.up()
            assert canvas.evaluate("canvas => canvas.toDataURL()") != snapshot
            expect(inspector.get_by_role("heading", name="2026-12-05")).to_be_visible()
            desktop.close()

            touch = browser.new_page(viewport={"width": 390, "height": 860}, has_touch=True)
            touch.goto(f"{base_url}/relationships.html")
            expect(touch.get_by_role("status")).to_have_text("4 篇笔记 · 3 条已核验关联")
            touch.locator("#graph-canvas").tap(position=graph_point(touch, "2026-12-05"))
            expect(touch.locator("#graph-detail").get_by_role("heading", name="2026-12-05")).to_be_visible()
            touch.close()

    with sample_server() as base_url:
        empty = browser.new_page(viewport={"width": 390, "height": 760}, color_scheme="dark")
        empty.goto(f"{base_url}/relationships.html")
        expect(empty.get_by_role("status")).to_have_text("暂无可显示的笔记。")
        expect(empty.locator("#graph-canvas")).to_be_hidden()
        empty.screenshot(path=output / "global-graph-empty-mobile.png", full_page=True)
        empty.close()


def check_theme_switch(browser, base_url, output):
    context = browser.new_context(viewport={"width": 390, "height": 860}, color_scheme="light")
    overview = context.new_page()
    route_sample_data(overview, base_url)
    overview.goto(base_url)
    expect(overview.locator("body")).to_have_css("background-color", "rgb(245, 240, 229)")
    moon = overview.get_by_role("button", name="切换到深色")
    expect(moon).to_have_attribute("data-icon", "moon")
    expect(moon).to_have_text("")
    moon.press("Space")
    expect(overview.locator("body")).to_have_css("background-color", "rgb(37, 40, 34)")
    assert overview.evaluate("document.documentElement.scrollWidth === innerWidth")

    notes = context.new_page()
    route_sample_data(notes, base_url)
    notes.goto(f"{base_url.rstrip('/')}/notes.html")
    notes.reload()
    expect(notes.locator("body")).to_have_css("background-color", "rgb(37, 40, 34)")
    expect(notes.locator("html")).to_have_css("color-scheme", "dark")
    sun = notes.get_by_role("button", name="切换到浅色")
    expect(sun).to_have_attribute("data-icon", "sun")
    expect(sun).to_have_text("")
    sun.click()
    expect(overview.get_by_role("button", name="切换到深色")).to_be_visible()
    expect(overview.locator("body")).to_have_css("background-color", "rgb(245, 240, 229)")
    notes.emulate_media(color_scheme="dark")
    expect(notes.locator("body")).to_have_css("background-color", "rgb(245, 240, 229)")
    expect(notes.get_by_role("button", name="切换到深色")).to_be_visible()
    overview.reload()
    expect(overview.get_by_role("button", name="切换到深色")).to_be_visible()
    expect(overview.locator("#daily-insight-section")).to_be_visible()
    overview.locator(".site-header").screenshot(path=output / "dashboard-theme-toggle-mobile.png")
    context.close()


def check_dashboard_fallbacks(browser, base_url, output):
    page = browser.new_page(viewport={"width": 800, "height": 960})
    route_sample_data(page, base_url)

    def no_analysis(route):
        route.fulfill(status=404)

    page.route("**/data/**", no_analysis)
    page.goto(base_url)
    expect(page.locator("#empty-state")).to_be_visible()
    expect(page.locator("#world-room canvas")).to_be_visible()
    expect(page.get_by_role("heading", name="五域观察")).to_be_hidden()
    page.screenshot(path=output / "dashboard-world-no-analysis.png", full_page=True)
    page.get_by_role("link", name="分类笔记").click()
    expect(page.locator("#note-browser-status")).to_have_text("还没有可浏览的生成笔记。")
    page.get_by_role("link", name="概览").click()
    page.unroute("**/data/**", no_analysis)

    fixture_routes = {
        "scene": "**/fixtures/studio-scene.json",
        "manifest": "**/assets/assets_manifest.json",
    }
    failures = [("**/assets/resident.png", None), ("**/vendor/kaplay-*/kaplay.mjs", None)]
    fixtures = json.loads(Path(__file__).with_name("invalid-fixtures.json").read_text())
    failures.extend((fixture_routes[case["document"]], case) for case in fixtures
                    if case["name"] in {"missing walk frames", "unreachable station", "unknown action"})

    for pattern, case in failures:
        def fail_asset(route):
            if case is None:
                route.abort()
                return
            data = route.fetch().json()
            owner = data
            for key in case["path"][:-1]:
                owner = owner[key]
            owner[case["path"][-1]] = case["value"]
            route.fulfill(json=data)

        page.route(pattern, fail_asset)
        page.reload()
        expect(page.locator("#world-status")).to_contain_text("已保留静态预览")
        expect(page.locator("#world-room img")).to_be_visible()
        expect(page.locator("#world-playback")).to_be_hidden()
        expect(page.locator("#daily-insight-section")).to_be_visible()
        if pattern == "**/assets/resident.png":
            page.screenshot(path=output / "dashboard-world-fallback.png")
        page.unroute(pattern, fail_asset)
    page.close()

    for runtime in (None, {"dashboard_title": "我的笔记", "pixel_world": {"enabled": False}}):
        page = browser.new_page(viewport={"width": 800, "height": 960})
        route_sample_data(page, base_url)
        requests = []
        page.on("request", lambda request: requests.append(urlsplit(request.url).path))

        def runtime_response(route):
            if runtime is None:
                route.abort()
            else:
                route.fulfill(json=runtime)

        page.route("**/runtime-config.json*", runtime_response)
        page.route("**/data/summaries.json*", lambda route: route.fulfill(json={
            **SAMPLE_DATA["/data/summaries.json"],
            "tag_candidates": {"阅读": {"status": "pending", "count": 1}},
        }))
        page.goto(base_url)
        expect(page.locator("#daily-insight-text")).to_have_text(SAMPLE_DATA["/data/summaries.json"]["daily_insight"])
        expect(page.locator("#dashboard-title")).to_have_text(
            "我的笔记" if runtime else SAMPLE_DATA["/data/config.json"]["dashboard_title"]
        )
        expect(page.locator("#world-section")).to_be_hidden()
        expect(page.locator("#active-tags-section")).to_be_hidden()
        assert not any(path.startswith(("/fixtures/", "/assets/", "/renderers/", "/vendor/", "/data/scene.json"))
                       for path in requests), requests
        if runtime is not None:
            page.screenshot(path=output / "dashboard-world-disabled.png", full_page=True)
        page.close()

    page = browser.new_page(reduced_motion="reduce")
    route_sample_data(page, base_url)
    page.goto(base_url)
    expect(page.get_by_role("button", name="播放", exact=True)).to_be_visible()
    expect(page.locator("#world-status")).to_have_text("示例场景已暂停")
    page.close()


def check_generated_scene(browser, base_url, output):
    page = browser.new_page(viewport={"width": 1200, "height": 960})
    route_sample_data(page, base_url)
    sample_path = Path(__file__).resolve().parents[2] / "dashboard" / "fixtures" / "studio-scene.json"
    sample = json.loads(sample_path.read_text(encoding="utf-8"))
    generated = {
        **sample,
        "props": [*sample["props"], {"id": "prop-east_wall", "slot_id": "east_wall", "asset_id": "bookshelf"}],
        "description": "从新书架选一本书，读几页再回到书桌。",
        "bubble": "先把书里想记住的几段读完，想一想各自讲了什么，再留一小段时间把摘录整理进笔记。",
        "script": [
            {"action": "walk_to", "station_id": "at_east_wall"},
            {"action": "interact", "prop_id": "prop-east_wall", "interaction": "read", "seconds": 2},
            {"action": "emote"},
        ],
    }
    page.route("**/data/scene.json", lambda route: route.fulfill(json=generated))
    with page.expect_response("**/assets/bookshelf.png") as sprite_response:
        page.goto(base_url)
    assert sprite_response.value.ok
    expect(page.locator("#world-source")).to_have_text("记忆驱动")
    expect(page.locator("#world-room canvas")).to_have_attribute("aria-label", generated["description"])
    expect(page.locator("#world-room .world-bubble")).to_have_text(generated["bubble"])
    expect(page.locator("#daily-insight-text")).to_have_text(SAMPLE_DATA["/data/summaries.json"]["daily_insight"])
    for width in (1200, 390):
        page.set_viewport_size({"width": width, "height": 960})
        page.reload()
        bubble = page.locator("#world-room .world-bubble")
        expect(bubble).to_be_visible(timeout=10_000)
        stage = page.locator("#world-room").bounding_box()
        bounds = bubble.bounding_box()
        assert stage["x"] <= bounds["x"] <= bounds["x"] + bounds["width"] <= stage["x"] + stage["width"]
        assert stage["y"] <= bounds["y"] <= bounds["y"] + bounds["height"] <= stage["y"] + stage["height"]
        if width == 1200:
            page.screenshot(path=output / "dashboard-memory-scene.png")

    page.route("**/assets/bookshelf.png", lambda route: route.abort())
    page.reload()
    expect(page.get_by_text("离线示例", exact=True)).to_be_visible()
    expect(page.locator("#world-room canvas")).to_be_visible()
    page.unroute("**/assets/bookshelf.png")

    page.route("**/data/scene.json", lambda route: route.fulfill(json={**generated, "manifest_version": "9.0.0"}))
    page.reload()
    expect(page.get_by_text("离线示例", exact=True)).to_be_visible()
    expect(page.locator("#world-room canvas")).to_be_visible()
    page.close()


def check_lifecycle(browser, base_url):
    page = browser.new_page()
    route_sample_data(page, base_url)
    page.route("**/renderer-harness", lambda route: route.fulfill(
        content_type="text/html", body='<div id="room"></div>',
    ))
    page.goto(f"{base_url}/renderer-harness")
    page.evaluate("""async () => {
        const {PixelWorldRenderer} = await import('/renderers/pixel_world_renderer.mjs');
        const [scene, manifest] = await Promise.all(
            ['/fixtures/studio-scene.json', '/assets/assets_manifest.json']
                .map(async path => (await fetch(path)).json())
        );
        const room = document.querySelector('#room');
        const renderer = new PixelWorldRenderer();
        const checks = async () => {
            await renderer.mount(room, scene, manifest);
            const originalCanvas = room.querySelector('canvas');
            const props = [...scene.props,
                {id: 'prop-east_wall', slot_id: 'east_wall', asset_id: 'bookshelf'},
                {id: 'prop-west_corner', slot_id: 'west_corner', asset_id: 'plant_stand'},
            ];
            for (let i = 0; i < 20; i++) {
                await renderer.update({
                    ...scene, props: props.slice(0, scene.props.length + i + 1), description: 'Update ' + i,
                });
                if (room.querySelector('canvas') !== originalCanvas
                    || originalCanvas.getAttribute('aria-label') !== 'Update ' + i
                    || room.children.length !== 2) throw new Error('Incorrect update ' + i);
                await new Promise(requestAnimationFrame);
            }
            for (let i = 0; i < 3; i++) {
                renderer.destroy();
                if (room.children.length !== 0) throw new Error('Renderer did not clean up its DOM');
                await renderer.mount(room, scene, manifest);
                if (room.querySelectorAll('canvas').length !== 1) throw new Error('Incorrect remount ' + i);
                await new Promise(requestAnimationFrame);
            }
            renderer.destroy();
        };
        await Promise.race([checks(), new Promise((_, reject) =>
            setTimeout(() => reject(new Error('Renderer lifecycle timed out')), 15000))]);
    }""")
    page.close()


def check_soak(browser, base_url):
    page = browser.new_page()
    route_sample_data(page, base_url)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url)
    expect(page.locator("#world-room canvas")).to_be_visible()
    page.evaluate("""() => {
        window.bubbleCount = 0;
        const bubble = document.querySelector('#world-room .world-bubble');
        new MutationObserver(() => {
            if (!bubble.hidden) window.bubbleCount += 1;
        }).observe(bubble, {attributeFilter: ['hidden']});
    }""")
    for minute in range(1, 11):
        page.wait_for_timeout(60_000)
        assert page.evaluate("window.bubbleCount") >= 3 * minute, "The scene stopped looping"
        assert not errors, errors
        expect(page.locator("#world-room canvas")).to_have_count(1)
        print(f"Soak check passed at {minute} minute(s)", flush=True)
    page.close()


def check_preview(base_url, output, channel=None, soak=False):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel)
        for width in (800, 1200):
            page = browser.new_page(viewport={"width": width, "height": 960})
            check_dashboard(page, base_url, output, width)
            page.close()

            page = browser.new_page(viewport={"width": width, "height": 960})
            route_sample_data(page, base_url)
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
        check_note_browser(browser, base_url, output)
        check_single_file_note_browser(browser, output)
        check_related_note_browser(browser, output)
        check_theme_switch(browser, base_url, output)
        check_dashboard_fallbacks(browser, base_url, output)
        check_generated_scene(browser, base_url, output)
        check_lifecycle(browser, base_url)
        if soak:
            check_soak(browser, base_url)
        browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", help="Use an existing Dashboard server")
    parser.add_argument("--channel", choices=["chrome", "msedge"], help="Use an installed Chromium browser")
    parser.add_argument("--soak", action="store_true", help="Also verify ten minutes of continuous playback")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.url:
        check_preview(args.url.rstrip("/"), args.output, args.channel, args.soak)
    else:
        with sample_server() as base_url:
            check_preview(base_url, args.output, args.channel, args.soak)
    print("Browser smoke passed at 800px and 1200px")


if __name__ == "__main__":
    main()
