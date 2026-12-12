"""Project verified section relationships into generated Markdown."""

import logging
import re
from collections import defaultdict
from urllib.parse import quote

from scripts.note_sections import write_obsidian_blocks

logger = logging.getLogger("mindraft")
MARKDOWN_LABEL_CHAR = re.compile(r"([\\\[\]`*_<>])")


def _section_link(path, entry):
    title = " ".join((entry["title"] or path.stem).split()) or "相关段落"
    label = MARKDOWN_LABEL_CHAR.sub(r"\\\1", title)
    return f"[{label}]({quote('ai_notes/' + path.as_posix())}#^{entry['section_id']})"


def write_verified_links(ai_notes_dir, indexed, sections, verified_pairs):
    """Write both directions, resolving targets from the current note index."""
    targets = defaultdict(set)
    required = defaultdict(set)
    for left, right, _ in verified_pairs:
        targets[left].add(right)
        targets[right].add(left)
        for key in (left, right):
            required[sections[key][0]].add(key)

    documents = {}
    raw_dir = (ai_notes_dir.parent / "raw_notes").resolve()
    for relative, (_, entries) in indexed.items():
        categories = {
            entry["section_id"]: " / ".join(
                " ".join(part.split()) for part in (entry["category"], entry["subcategory"]) if part.strip()
            )
            for entry in entries if "section_id" in entry
        }
        if categories:
            documents[relative] = categories

    def update(relative, links=None):
        path = ai_notes_dir / relative
        try:
            if path.resolve() != path or path.is_relative_to(raw_dir):
                raise OSError("生成笔记路径已移出可写目录")
            return write_obsidian_blocks(path, documents[relative], required.get(relative, set()), links)
        except (OSError, ValueError) as exc:
            logger.warning("无法同步 Obsidian 关联 %s: %s", relative, exc)
            return set()

    # Install anchors first so a failed write never introduces a link to an
    # anchor that was not installed. The next run can retry from the cache.
    anchored = {key for relative in required for key in update(relative)}
    outgoing = {
        key: [_section_link(*sections[target]) for target in sorted(
            targets[key] & anchored, key=lambda target: (sections[target][1]["source"], target), reverse=True
        )]
        for key in anchored & targets.keys()
    }
    for relative in documents:
        update(relative, outgoing)
