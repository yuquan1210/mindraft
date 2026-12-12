"""Markdown format for single-file generated notes."""

import os
import re
from collections import Counter
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

import yaml


SECTION_ID = re.compile(r"section-[0-9a-f]{32}-[1-9][0-9]*")
SECTION_MARKER = re.compile(rf"^<!-- mindraft: ({SECTION_ID.pattern}) -->\n", re.MULTILINE)
SECTION_ROUTE = "/note-sections/"
OBSIDIAN_END = "\n\n<!-- /mindraft:obsidian -->\n\n"
URL_SUMMARY_START = "<!-- mindraft:url-summary -->\n\n"
URL_SUMMARY_END = "\n\n<!-- /mindraft:url-summary -->\n\n"


def read_note_frontmatter(path: Path) -> dict:
    with path.open(encoding="utf-8") as note:
        if note.readline() != "---\n":
            return {}
        header = []
        for line in note:
            if line == "---\n":
                break
            header.append(line)
        else:
            return {}
    try:
        data = yaml.safe_load("".join(header))
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}


def _section_key(fragment: dict) -> tuple[str, str]:
    return fragment["category"], " ".join(fragment["title"].split()).casefold()


def _assign_section_ids(source: str, fragments: list[dict], previous: dict) -> tuple[list[str], int]:
    prefix = f"section-{sha256(source.encode('utf-8')).hexdigest()[:32]}-"
    old_sections = previous.get("sections", [])
    if any(not section["id"].startswith(prefix) for section in old_sections):
        raise ValueError("已有段落 ID 与原笔记来源不符")
    highest_existing = max((int(section["id"].removeprefix(prefix)) for section in old_sections), default=0)
    last_number = previous.get("last_section_number", highest_existing)
    if type(last_number) is not int or last_number < highest_existing:
        raise ValueError("已有段落编号无效")

    old_keys = Counter(map(_section_key, old_sections))
    new_keys = Counter(map(_section_key, fragments))
    retained = {_section_key(section): section["id"] for section in old_sections
                if old_keys[_section_key(section)] == new_keys[_section_key(section)] == 1}
    ids = []
    for fragment in fragments:
        section_id = retained.get(_section_key(fragment))
        if section_id is None:
            last_number += 1
            section_id = f"{prefix}{last_number}"
        ids.append(section_id)
    return ids, last_number


def write_section_note(vault: Path, raw_name: str, fragments: list[dict], *,
                       source_hash: str | None = None, target: Path | None = None,
                       previous: dict | None = None, source_content: str | None = None) -> Path:
    if Path(raw_name).name != raw_name or not raw_name.endswith(".md"):
        raise ValueError("Expected a Markdown filename")
    generated_dir = vault.resolve() / "ai_notes"
    raw_dir = (vault / "raw_notes").resolve()
    target = target if target is not None else generated_dir / "by-source" / raw_name
    if (not target.is_relative_to(generated_dir) or target.parent.resolve() != target.parent
            or target.is_relative_to(raw_dir) or target.is_symlink()):
        raise OSError("Single-file output must stay in the generated notes directory")
    source = f"raw_notes/{raw_name}"
    previous = previous or {}
    ids, last_number = _assign_section_ids(source, fragments, previous)
    sections = []
    markdown = []
    for section_id, fragment in zip(ids, fragments):
        title = " ".join(fragment["title"].splitlines())
        sections.append({
            "id": section_id,
            "title": title,
            "category": fragment["category"],
            "tags": fragment.get("tags", []),
            "summary": fragment.get("summary", ""),
        })
        markdown.append(f"<!-- mindraft: {section_id} -->\n## {title}\n\n{fragment['rewritten_content']}\n\n")

    metadata = {
        "layout": "single_file",
        "source": source,
        "processed_at": previous.get("processed_at") or datetime.now().isoformat(timespec="seconds"),
        "sections": sections,
    }
    if source_hash is not None:
        metadata["source_hash"] = source_hash
    if previous:
        metadata["last_section_number"] = last_number
    frontmatter = yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False)
    summary_block = ""
    if source_content is not None:
        existing = target.read_text(encoding="utf-8")
        start, end = _url_summary_span(existing)
        block = existing[start:end]
        source_link = re.match(r"> .*?\]\(<([^>]+)>\)", block.removeprefix(URL_SUMMARY_START))
        if source_link and contains_source_url(source_content, source_link[1]):
            summary_block = block
    target.parent.mkdir(parents=True, exist_ok=True)
    # A retry after an interruption can replace the same uncheckpointed output.
    _replace_markdown(target, f"---\n{frontmatter}---\n\n{summary_block}{''.join(markdown)}")
    return target


def _replace_markdown(target: Path, markdown: str):
    temp = NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete=False)
    temporary_path = Path(temp.name)
    try:
        with temp:
            temp.write(markdown)
        os.replace(temporary_path, target)
    finally:
        temporary_path.unlink(missing_ok=True)


def contains_source_url(markdown: str, url: str) -> bool:
    boundary = r"$|[\s<>\])}'\"。，、；！？]"
    return re.search(rf"(?<![\w/?=&%#-]){re.escape(url)}(?={boundary}|[.,;!?](?:{boundary}))", markdown) is not None


def _url_summary_span(markdown: str) -> tuple[int, int]:
    header_end = markdown.find("\n---\n\n", 4)
    if not markdown.startswith("---\n") or header_end < 0:
        raise ValueError("无法定位生成笔记的 frontmatter")
    start = header_end + len("\n---\n\n")
    if not markdown.startswith(URL_SUMMARY_START, start):
        return start, start
    end = markdown.find(URL_SUMMARY_END, start + len(URL_SUMMARY_START))
    if end < 0:
        raise ValueError("生成笔记中的网页摘要缺少结束标记")
    return start, end + len(URL_SUMMARY_END)


def write_url_summary(path: Path, rendered: str) -> None:
    markdown = path.read_text(encoding="utf-8")
    start, end = _url_summary_span(markdown)
    updated = markdown[:start] + URL_SUMMARY_START + rendered + URL_SUMMARY_END + markdown[end:]
    if updated != markdown:
        if path.resolve() != path or path.read_text(encoding="utf-8") != markdown:
            raise OSError("生成笔记在更新前已移动或变化")
        _replace_markdown(path, updated)


def _section_body_spans(markdown: str, section_ids: set[str]) -> dict[str, tuple[int, int]]:
    if not markdown.startswith("---\n"):
        return {}
    frontmatter_end = markdown.find("\n---\n", 4)
    if frontmatter_end < 0:
        return {}

    spans = {}
    markers = [marker for marker in SECTION_MARKER.finditer(markdown, frontmatter_end + 5)
               if marker[1] in section_ids]
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(markdown)
        heading_end = markdown.find("\n\n", marker.end(), end)
        section_id = marker[1]
        if heading_end < 0 or not markdown.startswith("## ", marker.end()) or section_id in spans:
            return {}
        spans[section_id] = (heading_end + 2, end)
    return spans


def _obsidian_start(section_id: str) -> str:
    return f"<!-- mindraft:obsidian {section_id} -->\n\n"


def _split_obsidian_block(body: str, section_id: str) -> tuple[str, str]:
    if not body.startswith(_obsidian_start(section_id)):
        return "", body
    block, end, content = body.partition(OBSIDIAN_END)
    if not end:
        raise ValueError("生成笔记中的 Obsidian 关联区块缺少结束标记")
    return block + end, content


def read_section_bodies(path: Path, section_ids: set[str]) -> dict[str, str]:
    markdown = path.read_text(encoding="utf-8")
    return {key: _split_obsidian_block(markdown[start:end], key)[1].removesuffix("\n\n")
            for key, (start, end) in _section_body_spans(markdown, section_ids).items()}


def write_obsidian_blocks(path: Path, categories: dict[str, str], anchors: set[str],
                          links: dict[str, list[str]] | None = None) -> set[str]:
    """With no link map, ensure targets exist before publishing links to them."""
    markdown = path.read_text(encoding="utf-8")
    if not anchors and "<!-- mindraft:obsidian " not in markdown:
        return set()
    spans = _section_body_spans(markdown, set(categories))
    if spans.keys() != categories.keys():
        raise ValueError("无法为生成笔记定位全部段落")
    present = set()
    updated = markdown
    for key, (start, end) in reversed(spans.items()):
        old_block, _ = _split_obsidian_block(markdown[start:end], key)
        if not old_block and key not in anchors:
            continue
        anchor = f"分类：{categories[key]} ^{key}"
        present.add(key)
        if links is None and old_block.startswith(_obsidian_start(key) + anchor + "\n\n"):
            continue
        items = links.get(key, []) if links is not None else []
        related = "\n\n**相关笔记**\n\n" + "\n".join(f"- {link}" for link in items) if items else ""
        block = _obsidian_start(key) + anchor + related + OBSIDIAN_END
        updated = updated[:start] + block + updated[start + len(old_block):]
    if updated != markdown:
        if path.resolve() != path or path.read_text(encoding="utf-8") != markdown:
            raise OSError("生成笔记在更新前已移动或变化")
        _replace_markdown(path, updated)
    return present


def section_href(section_id: str, *, query: str = "") -> str:
    search = f"?{query}" if query else ""
    return f"{SECTION_ROUTE}{section_id}{search}#{section_id}"
