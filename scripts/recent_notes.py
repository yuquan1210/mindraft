"""Index generated-note frontmatter for the Dashboard."""

import json
import logging
import re
from datetime import date, datetime
from pathlib import Path
from stat import S_ISREG

from scripts.memory_state import DOMAINS
from scripts.note_sections import SECTION_ID, read_note_frontmatter, section_href
from scripts.utils import safe_write_json

logger = logging.getLogger("mindraft")
INDEX_VERSION = 3
RECENT_LIMIT = 10
JOURNAL_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:$|[^0-9])")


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


def _read_metadata(path: Path) -> list[dict]:
    data = read_note_frontmatter(path)
    source = data.get("source")
    if not isinstance(source, str) or not source:
        return []
    processed_at = data.get("processed_at")
    if isinstance(processed_at, date):
        processed_at = processed_at.isoformat()
    processed_at = processed_at if isinstance(processed_at, str) else ""
    if data.get("layout") == "single_file":
        sections = data.get("sections")
        if not isinstance(sections, list) or not 1 <= len(sections) <= 5:
            return []
        records = []
        seen = set()
        for index, section in enumerate(sections, start=1):
            if not isinstance(section, dict):
                return []
            section_id = section.get("id")
            if not isinstance(section_id, str) or not SECTION_ID.fullmatch(section_id) or section_id in seen:
                return []
            metadata = _fragment_metadata(section, source, processed_at, f"{index}/{len(sections)}")
            if metadata is None:
                return []
            records.append({**metadata, "section_id": section_id})
            seen.add(section_id)
        return records

    part = data.get("part")
    metadata = _fragment_metadata(data, source, processed_at, str(part) if part is not None else "")
    return [metadata] if metadata is not None else []


def _fragment_metadata(data, source, processed_at, part):
    category = data.get("category")
    if not isinstance(category, str):
        return None
    domain, _, subcategory = category.partition("/")
    if domain not in DOMAINS:
        return None

    title = data.get("title")
    return {
        "source": source,
        "category": domain,
        "subcategory": subcategory,
        "summary": data["summary"] if isinstance(data.get("summary"), str) else "",
        "part": part,
        "title": title if isinstance(title, str) else None,
        "processed_at": processed_at,
    }


def _valid_metadata(note) -> bool:
    return (
        isinstance(note, dict)
        and all(isinstance(note.get(key), str) for key in ("source", "part", "processed_at", "subcategory", "summary"))
        and note.get("category") in DOMAINS
        and "title" in note
        and (note["title"] is None or isinstance(note["title"], str))
        and ("section_id" not in note or (isinstance(note["section_id"], str)
                                         and SECTION_ID.fullmatch(note["section_id"])))
    )


def index_note_documents(ai_notes_dir: Path, index_path: Path, *, read_only: bool) -> dict:
    previous = _load_index(index_path)
    indexed = {}
    notes = {}
    for path in sorted(ai_notes_dir.rglob("*.md")):
        relative_path = path.relative_to(ai_notes_dir)
        key = str(relative_path)
        try:
            stat = path.stat(follow_symlinks=False)
            if not S_ISREG(stat.st_mode):
                continue
            signature = [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
            saved = previous.get(key)
            if (isinstance(saved, list) and len(saved) == 2
                    and saved[0] == signature and isinstance(saved[1], list)
                    and all(_valid_metadata(entry) for entry in saved[1])):
                metadata = saved[1]
            else:
                metadata = _read_metadata(path)
        except (OSError, ValueError) as exc:
            logger.warning("解析 ai_note 失败 %s: %s", path, exc)
            continue

        indexed[key] = [signature, metadata]
        notes[relative_path] = (stat.st_mtime, metadata)

    if not read_only and indexed != previous:
        try:
            safe_write_json(index_path, {"version": INDEX_VERSION, "files": indexed})
        except OSError as exc:
            logger.warning("无法保存 AI 笔记索引 %s: %s", index_path, exc)

    return notes


def _indexed_fragments(notes):
    for path, (mtime, entries) in notes.items():
        for entry in entries:
            yield path, mtime, entry


def _recent_notes(memory: dict, ai_notes_dir: Path, indexed: dict) -> dict:
    by_source = {}
    for path, mtime, metadata in _indexed_fragments(indexed):
        by_source.setdefault(metadata["source"], []).append((path, mtime, metadata))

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
                "path": (section_href(metadata["section_id"]) if "section_id" in metadata
                         else str(Path(ai_notes_dir.name) / path)),
                "processed_at": metadata["processed_at"] or datetime.fromtimestamp(mtime).isoformat(),
            })
            if len(notes) == RECENT_LIMIT:
                return {"notes": notes}
    return {"notes": notes}


def build_recent_notes(memory: dict, ai_notes_dir: Path, index_path: Path, *, dry_run: bool = False) -> dict:
    indexed = index_note_documents(ai_notes_dir, index_path, read_only=dry_run)
    return _recent_notes(memory, ai_notes_dir, indexed)


def build_note_projections(memory: dict, ai_notes_dir: Path, index_path: Path, *, dry_run: bool = False):
    indexed = index_note_documents(ai_notes_dir, index_path, read_only=dry_run)
    counts = dict.fromkeys(DOMAINS, 0)
    for path, (_, entries) in indexed.items():
        if entries and "section_id" in entries[0]:
            for entry in entries:
                counts[entry["category"]] += 1
        elif len(path.parts) > 1 and path.parts[0] in counts:
            counts[path.parts[0]] += 1
    return _recent_notes(memory, ai_notes_dir, indexed), counts


def journal_date(filename: str) -> str | None:
    match = JOURNAL_DATE.match(Path(filename).stem)
    if match:
        try:
            return date.fromisoformat(match[1]).isoformat()
        except ValueError:
            pass
    return None


def build_note_catalog(memory: dict, ai_notes_dir: Path, index_path: Path) -> dict:
    processed_order = {
        f"raw_notes/{name}": index
        for index, name in enumerate(memory.get("meta", {}).get("processed_notes", []))
    }
    entries = []
    indexed = index_note_documents(ai_notes_dir, index_path, read_only=True)
    for path, mtime, metadata in _indexed_fragments(indexed):
        source = metadata["source"]
        filename = Path(source).name
        recorded_date = journal_date(filename)
        processed_at = metadata["processed_at"] or datetime.fromtimestamp(mtime).isoformat()
        order = (recorded_date or "", processed_order.get(source, -1), processed_at, metadata["part"])
        entry = {
            "title": metadata["title"] or filename,
            "category": metadata["category"],
            "subcategory": metadata["subcategory"],
            "summary": metadata["summary"],
            "journal_date": recorded_date,
            "path": (Path("ai_notes") / path).as_posix(),
        }
        if "section_id" in metadata:
            entry.update(section_id=metadata["section_id"], source=source)
        entries.append((order, entry))
    entries.sort(key=lambda entry: entry[0], reverse=True)
    return {"notes": [note for _, note in entries]}


def unique_sections(indexed: dict) -> dict:
    sections = {}
    duplicates = set()
    for path, _, entry in _indexed_fragments(indexed):
        if section_id := entry.get("section_id"):
            if section_id in sections:
                duplicates.add(section_id)
            sections[section_id] = (path, entry)
    # A copied document can duplicate an ID. Avoid resolving to arbitrary content.
    return {section_id: record for section_id, record in sections.items() if section_id not in duplicates}


def find_section_document(ai_notes_dir: Path, index_path: Path, section_id: str):
    indexed = index_note_documents(ai_notes_dir, index_path, read_only=True)
    match = unique_sections(indexed).get(section_id)
    if match:
        path, _ = match
        return path, indexed[path][1]
    return None


def find_source_section_note(ai_notes_dir: Path, index_path: Path, source: str) -> Path | None:
    indexed = index_note_documents(ai_notes_dir, index_path, read_only=True)
    paths = {path for path, _, entry in _indexed_fragments(indexed) if entry["source"] == source}
    if len(paths) != 1:
        return None
    path = paths.pop()
    return ai_notes_dir / path if "section_id" in indexed[path][1][0] else None
