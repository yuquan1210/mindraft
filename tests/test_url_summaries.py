import json
from contextlib import nullcontext
from unittest.mock import Mock

import pytest

import run
from scripts import article_fetch, process_notes, url_summaries
from scripts.note_sections import read_note_frontmatter, read_section_bodies, write_obsidian_blocks, write_section_note
from scripts.memory_state import create_initial_memory
from scripts.utils import get_memory_path, get_url_summaries_path, safe_write_json


URL = "https://example.com/repair?step=2&format=html"
NOTE = "2026-12-12.md"
RAW = f"今天找到维修手册，读完后准备整理一个检查表。阅读链接 [维修手册]({URL})。"
FRAGMENT = {"title": "repair checklist", "category": "work/projects", "rewritten_content": "保留原段落正文。"}


@pytest.fixture
def selected_note(tmp_path):
    raw = tmp_path / "raw_notes" / NOTE
    raw.parent.mkdir()
    raw.write_text(RAW, encoding="utf-8")
    config = {"notes_vault_path": str(tmp_path)}
    target = write_section_note(tmp_path, NOTE, [FRAGMENT])
    return config, raw, target


def test_selected_url_cli_retries_and_reuses_cache(selected_note, monkeypatch):
    config, raw, target = selected_note
    section_id = read_note_frontmatter(target)["sections"][0]["id"]
    write_obsidian_blocks(target, {section_id: "work/projects"}, {section_id})
    before = target.read_text()
    cache = get_url_summaries_path(config)
    fetch = Mock(return_value={"title": "Repair [manual]", "text": "The page explains how to inspect a latch."})
    client = Mock()
    client.chat_json.side_effect = [{"summary": " "}, {"summary": "手册介绍了如何检查门闩。"}]
    monkeypatch.setattr(url_summaries, "fetch_article", fetch)
    monkeypatch.setattr(url_summaries, "get_llm", lambda _: client)
    monkeypatch.setattr(run, "load_config", lambda: config)
    monkeypatch.setattr(run, "get_process_lock", nullcontext)
    monkeypatch.setattr(run, "setup_logging", lambda _: Mock())
    monkeypatch.setattr("sys.argv", ["run.py", "--summarize-url", NOTE, URL])
    run.main()

    assert raw.read_text() == RAW
    markdown = target.read_text()
    assert f"[Repair \\[manual\\]](<{URL}>)" in markdown
    assert "手册介绍了如何检查门闩。" in markdown
    assert markdown[markdown.index("<!-- mindraft: section-"):] == before[before.index("<!-- mindraft: section-"):]
    assert read_section_bodies(target, {section_id}) == {section_id: FRAGMENT["rewritten_content"]}
    assert json.loads(client.chat_json.call_args.kwargs["user"]) == fetch.return_value
    original_mtime = target.stat().st_mtime_ns
    assert cache.is_file()

    run.main()
    assert target.stat().st_mtime_ns == original_mtime
    target.write_text(before, encoding="utf-8")
    run.main()
    assert target.read_text() == markdown
    fetch.assert_called_once_with(URL)
    assert client.chat_json.call_count == 2


def test_dry_run_and_fetch_failure_leave_existing_note_intact(selected_note, monkeypatch):
    config, _, target = selected_note
    before = target.read_bytes()
    client = Mock()
    client.chat_json.return_value = {"summary": "网页正文摘要。"}
    fetch = Mock(return_value={"title": "Repair", "text": "Public article text."})
    monkeypatch.setattr(url_summaries, "fetch_article", fetch)
    monkeypatch.setattr(url_summaries, "get_llm", lambda _: client)

    url_summaries.summarize_url(config, NOTE, URL, dry_run=True)
    assert client.chat_json.call_count == 1
    fetch.side_effect = article_fetch.ArticleFetchError("无法获取网页（HTTP 404）")
    with pytest.raises(url_summaries.URLSummaryError, match="HTTP 404"):
        url_summaries.summarize_url(config, NOTE, URL)
    with pytest.raises(url_summaries.URLSummaryError, match="完整链接"):
        url_summaries.summarize_url(config, NOTE, URL.split("&")[0])

    assert fetch.call_count == 2
    assert client.chat_json.call_count == 1
    assert not get_url_summaries_path(config).exists()
    assert target.read_bytes() == before


def test_refresh_retains_summary_while_source_contains_link(selected_note, monkeypatch):
    config, raw, target = selected_note
    memory = create_initial_memory()
    memory["meta"]["processed_notes"] = [NOTE]
    safe_write_json(get_memory_path(config), memory)
    monkeypatch.setattr(url_summaries, "fetch_article", Mock(return_value={"title": "Repair", "text": "Text."}))
    monkeypatch.setattr(url_summaries, "get_llm", Mock())
    monkeypatch.setattr(url_summaries, "call_with_retry", Mock(return_value={"summary": "网页正文摘要。"}))
    url_summaries.summarize_url(config, NOTE, URL)

    monkeypatch.setattr(process_notes, "get_llm", Mock())
    monkeypatch.setattr(process_notes, "_call_with_retry", Mock(return_value={"notes": [FRAGMENT]}))
    raw.write_text(RAW + "\n补充一条普通记录。", encoding="utf-8")
    process_notes.refresh_note(config, NOTE)
    assert "网页正文摘要。" in target.read_text()
    raw.write_text("今天继续维护维修检查表，补充观察结果和下一步的工作计划。", encoding="utf-8")
    process_notes.refresh_note(config, NOTE)
    assert "网页正文摘要。" not in target.read_text()


def test_fetch_extracts_article_and_excludes_navigation_and_script(monkeypatch):
    article = "The author describes how inspection begins with recording the state of the latch. " * 3
    response = f"""<html><head><title>Repair &amp; testing</title></head><body>
    <nav>{'Unrelated navigation ' * 20}</nav><div>Outside article</div>
    <main><article><p>{article}</p><script>Not article text</script></article></main></body></html>"""
    request = Mock(side_effect=[("https://example.com/article", None, None), (None, "text/html", response)])
    monkeypatch.setattr(article_fetch, "_request_page", request)
    assert article_fetch.fetch_article(URL) == {"title": "Repair & testing", "text": article.strip()}
    assert request.call_count == 2


def test_redirect_checks_destination_before_opening_socket(monkeypatch):
    request_page = article_fetch._request_page

    def request_with_redirect(url):
        if url == URL:
            return "https://127.0.0.1/private", None, None
        return request_page(url)

    monkeypatch.setattr(article_fetch, "_request_page", request_with_redirect)
    connect = Mock()
    monkeypatch.setattr(article_fetch.socket, "create_connection", connect)
    with pytest.raises(article_fetch.ArticleFetchError, match="非公开地址"):
        article_fetch.fetch_article(URL)
    connect.assert_not_called()
