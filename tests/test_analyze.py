import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.analyze import generate_dashboard_data, _memory_hash


class FakeLLM:
    """模拟 LLM，返回符合 DASHBOARD_SUMMARY_SCHEMA 的固定结果，并记录调用次数。"""

    def __init__(self):
        self.call_count = 0

    def chat_json(self, system: str, user: str) -> dict:
        self.call_count += 1
        return {
            "daily_insight": "测试洞察",
            "mbti_description": "你善于观察自己的状态。",
            "work_summary": "w",
            "life_summary": "l",
            "growth_summary": "g",
            "wellbeing_summary": "we",
            "identity_summary": "i",
        }


def _make_vault(vault_path: Path, memory: dict | None = None) -> dict:
    """创建临时 vault，写入 memory.json，返回 config。"""
    (vault_path / ".mindraft").mkdir(parents=True)
    if memory is None:
        memory = {
            "meta": {"processed_notes": ["note-a.md"]},
            "active_memory": {d: {} for d in ["work", "life", "growth", "wellbeing", "identity"]},
            "tag_candidates": {},
        }
    (vault_path / ".mindraft" / "memory.json").write_text(
        json.dumps(memory, ensure_ascii=False), encoding="utf-8"
    )
    return {"notes_vault_path": str(vault_path)}


def _run_with_fake_llm(config, data_dir):
    fake = FakeLLM()
    with patch("scripts.analyze.DASHBOARD_DATA_DIR", data_dir), \
         patch("scripts.analyze.get_llm", return_value=fake):
        generate_dashboard_data(config, dry_run=False)
    return fake


def test_skips_regeneration_when_memory_unchanged(tmp_path):
    config = _make_vault(tmp_path / "vault")
    data_dir = tmp_path / "dashboard" / "data"

    fake = _run_with_fake_llm(config, data_dir)
    assert fake.call_count == 1

    # memory 未变：第二次跳过，不再调用 LLM
    fake = _run_with_fake_llm(config, data_dir)
    assert fake.call_count == 0


def test_regenerates_when_memory_changed(tmp_path):
    config = _make_vault(tmp_path / "vault")
    data_dir = tmp_path / "dashboard" / "data"

    _run_with_fake_llm(config, data_dir)

    memory = json.loads(
        (tmp_path / "vault" / ".mindraft" / "memory.json").read_text(encoding="utf-8")
    )
    memory["active_memory"]["work"] = {"goals": ["新目标"]}
    (tmp_path / "vault" / ".mindraft" / "memory.json").write_text(
        json.dumps(memory, ensure_ascii=False), encoding="utf-8"
    )

    fake = _run_with_fake_llm(config, data_dir)
    assert fake.call_count == 1


def test_regenerates_when_data_file_missing(tmp_path):
    config = _make_vault(tmp_path / "vault")
    data_dir = tmp_path / "dashboard" / "data"

    _run_with_fake_llm(config, data_dir)
    (data_dir / "summaries.json").unlink()

    fake = _run_with_fake_llm(config, data_dir)
    assert fake.call_count == 1


def test_recent_notes_includes_all_fragments_of_one_source(tmp_path):
    """一篇原笔记拆分为多篇 ai_note 时，recent_notes 不应丢条目。"""
    vault = tmp_path / "vault"
    memory = {
        "meta": {"processed_notes": ["note-a.md"]},
        "active_memory": {d: {} for d in ["work", "life", "growth", "wellbeing", "identity"]},
        "tag_candidates": {},
    }
    config = _make_vault(vault, memory)

    def _write_ai_note(category: str, slug: str, part: str):
        note_dir = vault / "ai_notes" / category
        note_dir.mkdir(parents=True, exist_ok=True)
        (note_dir / f"{slug}.md").write_text(
            f"""---
title: {slug}
category: {category}
tags: []
summary: s
source: raw_notes/note-a.md
part: {part}
---

body
""",
            encoding="utf-8",
        )

    _write_ai_note("work/planning", "sprint-planning-day", "1/2")
    _write_ai_note("wellbeing/exercise", "evening-run", "2/2")

    data_dir = tmp_path / "dashboard" / "data"
    _run_with_fake_llm(config, data_dir)

    recent = json.loads((data_dir / "recent_notes.json").read_text(encoding="utf-8"))
    titles = [n["title"] for n in recent["notes"]]
    assert "sprint-planning-day" in titles
    assert "evening-run" in titles


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        test_skips_regeneration_when_memory_unchanged(tmp_path / "t1")
        test_regenerates_when_memory_changed(tmp_path / "t2")
        test_regenerates_when_data_file_missing(tmp_path / "t3")
        test_recent_notes_includes_all_fragments_of_one_source(tmp_path / "t4")
    print("All tests passed!")


def test_archive_and_tags_refresh_without_llm(tmp_path):
    config = _make_vault(tmp_path / "vault")
    data_dir = tmp_path / "data"
    _run_with_fake_llm(config, data_dir)
    path = tmp_path / "vault" / ".mindraft" / "memory.json"
    memory = json.loads(path.read_text())
    memory["history_archive"] = [{"archived_at": "2026-01-01", "snapshot": memory["active_memory"]}]
    memory["tag_candidates"] = {"writing": {"count": 3, "status": "active"}}
    path.write_text(json.dumps(memory))
    assert _run_with_fake_llm(config, data_dir).call_count == 0
    assert len(json.loads((data_dir / "roadmap.json").read_text())["nodes"]) == 1
    assert json.loads((data_dir / "summaries.json").read_text())["tag_candidates"] == memory["tag_candidates"]


def test_missing_profile_forces_generation(tmp_path):
    config = _make_vault(tmp_path / "vault")
    data_dir = tmp_path / "data"
    _run_with_fake_llm(config, data_dir)
    (data_dir / "profile.json").unlink()
    assert _run_with_fake_llm(config, data_dir).call_count == 1


def test_recent_notes_index_reuses_unchanged_files_and_detects_changes(tmp_path):
    from scripts import recent_notes
    from scripts.process_notes import write_ai_notes
    from scripts.utils import get_ai_note_index_path

    vault = tmp_path / "vault"
    data_dir = tmp_path / "data"
    config = _make_vault(vault)
    paths = write_ai_notes(vault, "note-a.md", [
        {"title": "First fragment", "category": "work/daily", "rewritten_content": "First body"},
        {"title": "Other fragment", "category": "life/daily", "rewritten_content": "Other body"},
    ])
    index_path = get_ai_note_index_path(config)
    with patch.object(recent_notes, "_read_metadata", wraps=recent_notes._read_metadata) as read:
        _run_with_fake_llm(config, data_dir)
        assert read.call_count == 2
        index_before = index_path.read_bytes()
        initial = (data_dir / "recent_notes.json").read_bytes()
        read.reset_mock()

        assert _run_with_fake_llm(config, data_dir).call_count == 0
        read.assert_not_called()
        assert index_path.read_bytes() == index_before
        assert (data_dir / "recent_notes.json").read_bytes() == initial

        updated = paths[0].read_text(encoding="utf-8").replace("First fragment", "Edited fragment")
        paths[0].write_text(updated, encoding="utf-8")
        paths[1].unlink()
        [added] = write_ai_notes(vault, "note-a.md", [
            {"title": "New fragment", "category": "growth/reading", "rewritten_content": "New body"},
        ])

        assert _run_with_fake_llm(config, data_dir).call_count == 0
        assert {call.args[0] for call in read.call_args_list} == {paths[0], added}
        entries = json.loads((data_dir / "recent_notes.json").read_text(encoding="utf-8"))["notes"]
        assert [entry["title"] for entry in entries] == ["Edited fragment", "New fragment"]
        assert {entry["path"] for entry in entries} == {str(path.relative_to(vault)) for path in (paths[0], added)}

    index_path.write_text("{broken", encoding="utf-8")
    assert _run_with_fake_llm(config, data_dir).call_count == 0
    assert json.loads(index_path.read_text(encoding="utf-8"))["version"] == recent_notes.INDEX_VERSION
    assert json.loads((data_dir / "recent_notes.json").read_text(encoding="utf-8"))["notes"] == entries


def test_recent_notes_dry_run_preserves_index_and_rebuild_clears_it(tmp_path, monkeypatch):
    from scripts import utils
    from scripts.process_notes import write_ai_notes

    vault = tmp_path / "vault"
    config = _make_vault(vault)
    [note] = write_ai_notes(vault, "note-a.md", [
        {"title": "Preserved note", "category": "work/daily", "rewritten_content": "Initial body"},
    ])
    data_dir = tmp_path / "dashboard" / "data"
    index_path = utils.get_ai_note_index_path(config)

    with patch("scripts.analyze.DASHBOARD_DATA_DIR", data_dir), patch("scripts.analyze.get_llm", return_value=FakeLLM()):
        generate_dashboard_data(config, dry_run=True)
        assert not index_path.exists()
        generate_dashboard_data(config)
        before = index_path.read_bytes()
        note.write_text(note.read_text(encoding="utf-8").replace("Initial body", "Updated body"), encoding="utf-8")
        generate_dashboard_data(config, dry_run=True)
        assert index_path.read_bytes() == before

    original = vault / "raw_notes" / "note-a.md"
    original.parent.mkdir()
    original.write_text("Original body", encoding="utf-8")
    monkeypatch.setattr(utils, "PROJECT_ROOT", tmp_path)
    assert str(index_path) in utils.reset_analysis_state(config)
    assert not index_path.exists()
    assert original.read_text(encoding="utf-8") == "Original body"


def test_summary_schema_retry_and_fallback_not_cached(tmp_path):
    from unittest.mock import Mock
    config = _make_vault(tmp_path / "vault")
    data_dir = tmp_path / "data"
    fake = Mock()
    fake.chat_json.return_value = {}
    with patch("scripts.analyze.DASHBOARD_DATA_DIR", data_dir), patch("scripts.analyze.get_llm", return_value=fake):
        generate_dashboard_data(config)
    assert fake.chat_json.call_count == 2
    assert json.loads((data_dir / "profile.json").read_text())["fallback"]
    assert _run_with_fake_llm(config, data_dir).call_count == 1


def test_analyze_dry_run_does_not_write(tmp_path):
    config = _make_vault(tmp_path / "vault")
    path = tmp_path / "vault" / ".mindraft" / "memory.json"
    memory = json.loads(path.read_text())
    memory["meta"]["last_updated"] = "2020-01-01"
    path.write_text(json.dumps(memory))
    before = path.read_bytes()
    data_dir = tmp_path / "data"
    fake = FakeLLM()
    with patch("scripts.analyze.DASHBOARD_DATA_DIR", data_dir), patch("scripts.analyze.get_llm", return_value=fake):
        generate_dashboard_data(config, dry_run=True)
    assert fake.call_count == 1
    assert path.read_bytes() == before
    assert not data_dir.exists()


def test_partial_dashboard_publication_invalidates_cache(tmp_path):
    config = _make_vault(tmp_path / 'vault')
    data_dir = tmp_path / 'data'
    _run_with_fake_llm(config, data_dir)
    profile_path = data_dir / 'profile.json'
    profile = json.loads(profile_path.read_text())
    profile['memory_hash'] = 'different-generation'
    profile_path.write_text(json.dumps(profile))
    assert _run_with_fake_llm(config, data_dir).call_count == 1
