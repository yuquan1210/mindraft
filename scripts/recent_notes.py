"""Index AI-note frontmatter for the Dashboard's recent-note list."""

import json
import logging
from datetime import date, datetime
from pathlib import Path

import yaml

from scripts.memory_state import DOMAINS
from scripts.utils import safe_write_json

logger = logging.getLogger("mindraft")
INDEX_VERSION = 1
RECENT_LIMIT = 10


def _load_index(path: Path) -> dict:
    try:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if isinstance(snapshot, dict) and snapshot.get("version") == INDEX_VERSION:
        files = snapshot.get("files")
        if isinstance(files, dict):
            return files
    return {}


def _read_metadata(path: Path) -> dict | None:
    with path.open(encoding="utf-8") as note:
        if note.readline() != "---\n":
            return None
        header = []
        for line in note:
            if line == "---\n":
                break
            header.append(line)
        else:
            return None
    try:
        data = yaml.safe_load("".join(header))
    except yaml.YAMLError:
        return None
    if not isinstance(data, dict):
        return None
    source = data.get("source")
    category = data.get("category")
    if not isinstance(source, str) or not source or not isinstance(category, str):
        return None
    domain = category.split("/", 1)[0]
    if domain not in DOMAINS:
        return None

    title = data.get("title")
    part = data.get("part", "")
    processed_at = data.get("processed_at")
    if isinstance(processed_at, date):
        processed_at = processed_at.isoformat()
    return {
        "source": source,
        "category": domain,
        "part": str(part) if part is not None else "",
        "title": title if isinstance(title, str) else None,
        "processed_at": processed_at if isinstance(processed_at, str) else "",
    }


def _valid_metadata(note) -> bool:
    return note is None or (
        isinstance(note, dict)
        and all(isinstance(note.get(key), str) for key in ("source", "part", "processed_at"))
        and note.get("category") in DOMAINS
        and "title" in note
        and (note["title"] is None or isinstance(note["title"], str))
    )


def build_recent_notes(memory: dict, ai_notes_dir: Path, index_path: Path, *, dry_run: bool = False) -> dict:
    previous = _load_index(index_path)
    indexed = {}
    by_source = {}
    for path in sorted(ai_notes_dir.rglob("*.md")):
        relative_path = path.relative_to(ai_notes_dir)
        key = str(relative_path)
        try:
            stat = path.stat()
            signature = [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
            saved = previous.get(key)
            if (isinstance(saved, list) and len(saved) == 2
                    and saved[0] == signature and _valid_metadata(saved[1])):
                metadata = saved[1]
            else:
                metadata = _read_metadata(path)
        except (OSError, ValueError) as exc:
            logger.warning("解析 ai_note 失败 %s: %s", path, exc)
            continue

        indexed[key] = [signature, metadata]
        if metadata is not None:
            by_source.setdefault(metadata["source"], []).append((relative_path, stat.st_mtime, metadata))

    if not dry_run and indexed != previous:
        try:
            safe_write_json(index_path, {"version": INDEX_VERSION, "files": indexed})
        except OSError as exc:
            logger.warning("无法保存 AI 笔记索引 %s: %s", index_path, exc)

    notes = []
    for raw_name in reversed(memory.get("meta", {}).get("processed_notes", [])):
        fragments = by_source.get(f"raw_notes/{raw_name}", ())
        # Reverse the previous ascending part and path order, including ties.
        for path, mtime, metadata in reversed(sorted(fragments, key=lambda entry: entry[2]["part"])):
            notes.append({
                "filename": raw_name,
                "title": metadata["title"] if metadata["title"] is not None else raw_name,
                "category": metadata["category"],
                "slug": path.stem,
                "path": str(Path(ai_notes_dir.name) / path),
                "processed_at": metadata["processed_at"] or datetime.fromtimestamp(mtime).isoformat(),
            })
            if len(notes) == RECENT_LIMIT:
                return {"notes": notes}
    return {"notes": notes}
