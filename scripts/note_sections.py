"""Markdown format used by the single-file note trial."""

import os
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

import yaml


SECTION_ID = re.compile(r"section-[0-9a-f]{32}-[1-5]")
SECTION_MARKER = re.compile(rf"^<!-- mindraft: ({SECTION_ID.pattern}) -->\n", re.MULTILINE)
SECTION_ROUTE = "/note-sections/"


def write_section_note(vault: Path, raw_name: str, fragments: list[dict]) -> Path:
    if Path(raw_name).name != raw_name or not raw_name.endswith(".md"):
        raise ValueError("Expected a Markdown filename")
    output_dir = vault.resolve() / "ai_notes" / "by-source"
    raw_dir = (vault / "raw_notes").resolve()
    if output_dir.resolve() != output_dir or output_dir.is_relative_to(raw_dir):
        raise OSError("Single-file output must stay in the generated notes directory")
    source = f"raw_notes/{raw_name}"
    source_key = sha256(source.encode("utf-8")).hexdigest()[:32]
    sections = []
    markdown = []
    for position, fragment in enumerate(fragments, start=1):
        section_id = f"section-{source_key}-{position}"
        title = " ".join(fragment["title"].splitlines())
        sections.append({
            "id": section_id,
            "title": title,
            "category": fragment["category"],
            "tags": fragment.get("tags", []),
            "summary": fragment.get("summary", ""),
        })
        markdown.append(f"<!-- mindraft: {section_id} -->\n## {title}\n\n{fragment['rewritten_content']}\n\n")

    frontmatter = yaml.safe_dump({
        "layout": "single_file",
        "source": source,
        "processed_at": datetime.now().isoformat(timespec="seconds"),
        "sections": sections,
    }, allow_unicode=True, sort_keys=False)
    target = output_dir / raw_name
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


def section_href(section_id: str) -> str:
    return f"{SECTION_ROUTE}{section_id}#{section_id}"
