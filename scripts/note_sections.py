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
                       previous: dict | None = None) -> Path:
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
    target.parent.mkdir(parents=True, exist_ok=True)
    # A retry after an interruption can replace the same uncheckpointed output.
    temp = NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete=False)
    temporary_path = Path(temp.name)
    try:
        with temp:
            temp.write(f"---\n{frontmatter}---\n\n{''.join(markdown)}")
        os.replace(temporary_path, target)
    finally:
        temporary_path.unlink(missing_ok=True)
    return target


def read_section_bodies(path: Path, section_ids: set[str]) -> dict[str, str]:
    markdown = path.read_text(encoding="utf-8")
    if not markdown.startswith("---\n"):
        return {}
    _, separator, content = markdown[4:].partition("\n---\n")
    if not separator:
        return {}

    bodies = {}
    markers = [marker for marker in SECTION_MARKER.finditer(content) if marker[1] in section_ids]
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(content)
        heading, separator, body = content[marker.end():end].partition("\n\n")
        section_id = marker[1]
        if not separator or not heading.startswith("## ") or section_id in bodies:
            return {}
        bodies[section_id] = body.removesuffix("\n\n")
    return bodies


def section_href(section_id: str, *, query: str = "") -> str:
    search = f"?{query}" if query else ""
    return f"{SECTION_ROUTE}{section_id}{search}#{section_id}"
