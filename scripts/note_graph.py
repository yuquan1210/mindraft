"""Build the vault-wide graph from generated metadata and verified relationships."""

from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote

from scripts.note_sections import section_href
from scripts.recent_notes import index_note_documents, journal_date, unique_sections
from scripts.related_notes import verified_related_pairs


def note_graph_id(source: str) -> str:
    return sha256(source.encode("utf-8")).hexdigest()[:32]


def build_note_graph(raw_dir, ai_notes_dir, index_path, relationships_path):
    indexed = index_note_documents(ai_notes_dir, index_path, read_only=True)
    sections = unique_sections(indexed)
    sources = defaultdict(list)
    for path in raw_dir.glob("*.md"):
        if not path.is_symlink() and path.is_file():
            sources.setdefault(f"raw_notes/{path.name}", [])

    section_cards = {}
    for path, (_, entries) in indexed.items():
        for entry in entries:
            source = entry["source"]
            section_id = entry.get("section_id")
            href = section_href(section_id) if section_id in sections else quote(f"/ai_notes/{path.as_posix()}")
            card = {
                "title": entry["title"] or Path(source).stem,
                "category": entry["category"],
                "subcategory": entry["subcategory"],
                "summary": entry["summary"],
                "href": href,
            }
            sources[source].append(card)
            if section_id in sections:
                section_cards[section_id] = card

    source_ids = {source: note_graph_id(source) for source in sources}
    nodes = [
        {"id": source_ids[source], "title": Path(source).stem, "date": journal_date(Path(source).name),
         "sections": sources[source]}
        for source in sorted(sources, key=lambda item: (journal_date(Path(item).name) is None, item))
    ]

    edges = defaultdict(list)
    for left, right, reason in verified_related_pairs(relationships_path, ai_notes_dir, indexed, sections):
        left_id = source_ids[sections[left][1]["source"]]
        right_id = source_ids[sections[right][1]["source"]]
        if left_id > right_id:
            left_id, right_id = right_id, left_id
            left, right = right, left
        edges[(left_id, right_id)].append({
            "reason": reason,
            "sections": [{"title": section_cards[key]["title"], "href": section_cards[key]["href"]}
                         for key in (left, right)],
        })
    return {"nodes": nodes, "edges": [{"source": left, "target": right, "reasons": reasons}
                                    for (left, right), reasons in sorted(edges.items())]}
