"""Summarize a selected article and write it to its generated note."""

import json
import logging
import re
from pathlib import Path

from scripts.article_fetch import ArticleFetchError, fetch_article, parse_article_url
from scripts.llm_calls import call_with_retry
from scripts.llm_factory import get_llm
from scripts.note_sections import contains_source_url, write_url_summary
from scripts.prompts import URL_SUMMARY_ROLE
from scripts.recent_notes import find_source_section_note
from scripts.schemas import URL_SUMMARY_SCHEMA, validate_llm_output
from scripts.utils import get_ai_note_index_path, get_url_summaries_path, safe_write_json

logger = logging.getLogger("mindraft")


class URLSummaryError(ValueError):
    pass


def _load_summaries(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError as exc:
        raise URLSummaryError("无法读取网页摘要缓存") from exc
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("summaries"), dict):
        raise URLSummaryError("网页摘要缓存格式不受支持")
    return data["summaries"]


def _is_cached_article(entry):
    return (isinstance(entry, dict) and isinstance(entry.get("title"), str) and bool(entry["title"].strip())
            and validate_llm_output({"summary": entry.get("summary")}, URL_SUMMARY_SCHEMA)[0])


def _markdown_text(value):
    value = " ".join(value.replace("\x00", "").split())
    return re.sub(r"([\\`*_[\]<>~|&!])", r"\\\1", value)


def summarize_url(config, raw_name, url, *, dry_run=False):
    if Path(raw_name).name != raw_name or not raw_name.endswith(".md"):
        raise URLSummaryError("请指定原笔记的 Markdown 文件名")
    vault = Path(config["notes_vault_path"]).expanduser().resolve()
    raw_path = vault / "raw_notes" / raw_name
    if raw_path.is_symlink() or not raw_path.is_file():
        raise URLSummaryError("找不到对应的原笔记")
    try:
        parse_article_url(url)
    except ArticleFetchError as exc:
        raise URLSummaryError(str(exc)) from exc
    if not contains_source_url(raw_path.read_text(encoding="utf-8"), url):
        raise URLSummaryError("在指定的原笔记中找不到这个完整链接")
    target = find_source_section_note(vault / "ai_notes", get_ai_note_index_path(config), f"raw_notes/{raw_name}")
    if target is None or target.resolve() != target:
        raise URLSummaryError("请先分析这篇笔记，并确认只有一份可定位的单文件生成笔记")

    cache_path = get_url_summaries_path(config)
    if cache_path.is_symlink() or cache_path.parent.is_symlink():
        raise URLSummaryError("网页摘要缓存必须位于 vault 的状态目录")
    summaries = _load_summaries(cache_path)
    entry = summaries.get(url)
    if _is_cached_article(entry):
        logger.info("复用网页摘要缓存")
    else:
        try:
            article = fetch_article(url)
        except ArticleFetchError as exc:
            raise URLSummaryError(f"网页摘要未生成：{exc}") from exc
        try:
            result = call_with_retry(get_llm(config), URL_SUMMARY_ROLE, json.dumps(article, ensure_ascii=False),
                                     URL_SUMMARY_SCHEMA)
        except Exception as exc:
            raise URLSummaryError("网页摘要模型调用或校验失败，可稍后重试") from exc
        entry = {"title": article["title"], "summary": result["summary"]}
        if not dry_run:
            summaries[url] = entry
            safe_write_json(cache_path, {"version": 1, "summaries": summaries})

    if not dry_run:
        rendered = f'> 📎 [{_markdown_text(entry["title"])}](<{url}>) · 网页摘要\n> {_markdown_text(entry["summary"])}'
        write_url_summary(target, rendered)
    logger.info("%s", "[DRY-RUN] 已验证网页摘要" if dry_run else "网页摘要已就绪")
