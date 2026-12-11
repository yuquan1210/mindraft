import json
import os
import re
import sys
import tempfile
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.note_sections import read_note_frontmatter, read_section_bodies
from scripts.process_notes import NoteRefreshError, process_new_notes, refresh_note
from scripts.recent_notes import build_note_catalog, build_recent_notes, find_section_document
from scripts.utils import get_ai_note_index_path, get_memory_path, safe_write_json


class FakeLLM:
    """模拟 LLM，返回符合 PROCESS_NOTE_SCHEMA（拆分结构）的固定结果。"""

    def __init__(self, response: dict):
        self._response = response

    def chat_json(self, system: str, user: str) -> dict:
        return self._response


DEFAULT_FAKE_RESPONSE = {
    "notes": [
        {
            "title": "Productive Friday",
            "domain": "work",
            "subcategory": "daily",
            "tags": ["auth-system", "refactoring"],
            "summary": "Refactored the login module",
            "rewritten_content": "# Productive Friday\n\nToday I refactored the login module.",
        }
    ],
    "questions": [],
    "memory_updates": [
        {"action": "APPEND_TO", "path": "work.ongoing_projects", "value": "Auth system redesign"},
        {"action": "SET_IF_NEW", "path": "work.current_focus", "value": "Login module refactoring"},
    ],
}

MULTI_DOMAIN_FAKE_RESPONSE = {
    "notes": [
        {
            "title": "Sprint Planning Day",
            "domain": "work",
            "subcategory": "planning",
            "tags": ["sprint"],
            "summary": "Planned the next sprint",
            "rewritten_content": "# Sprint Planning Day\n\nPlanned the next sprint.",
        },
        {
            "title": "Evening Run",
            "domain": "wellbeing",
            "subcategory": "exercise",
            "tags": ["running"],
            "summary": "Went for a run after work",
            "rewritten_content": "# Evening Run\n\nWent for a run to unwind from work stress.",
        },
    ],
    "questions": [],
    "memory_updates": [
        {"action": "APPEND_TO", "path": "wellbeing.recovery_activities", "value": "夜跑"},
    ],
}


def _make_config(vault_path: Path) -> dict:
    return {
        "notes_vault_path": str(vault_path),
        "ai_note_layout": "split",
        "llm_provider": "kimi",
        "llm_model": "moonshot-v1-32k",
        "api_keys": {"kimi": "fake-key"},
        "token_estimation": "char_ratio",
        "skills": {
            "note_style": {"enabled": True},
            "tagging": {"enabled": True},
        },
        "note_filter": {
            "min_meaningful_chars": 20,
            "batch_short_notes": False,
        },
        "subcategory_vocabulary": {
            "work": ["daily", "planning"],
            "wellbeing": ["exercise"],
        },
    }


def _write_raw_note(vault: Path, name: str, content: str):
    raw_dir = vault / "raw_notes"
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / name).write_text(content, encoding="utf-8")


def test_process_single_note_writes_ai_note_and_memory():
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)
        config = _make_config(vault)
        _write_raw_note(vault, "2026-07-26.md", "Today I refactored the login module.")

        fake_llm = FakeLLM(DEFAULT_FAKE_RESPONSE)
        with patch("scripts.process_notes.get_llm", return_value=fake_llm):
            process_new_notes(config, dry_run=False)

        ai_note = vault / "ai_notes" / "work" / "daily" / "productive-friday.md"
        assert ai_note.exists(), f"ai_note not found: {ai_note}"

        ai_content = ai_note.read_text(encoding="utf-8")
        assert "---" in ai_content
        assert "source: raw_notes/2026-07-26.md" in ai_content
        assert "# Productive Friday" in ai_content
        # frontmatter：processed_at 为完整时间戳，tags 为 inline array
        assert re.search(r"processed_at: '\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}'", ai_content)
        assert "tags: [auth-system, refactoring]" in ai_content

        memory_path = vault / ".mindraft" / "memory.json"
        assert memory_path.exists(), "memory.json not created"
        memory = json.loads(memory_path.read_text(encoding="utf-8"))

        assert "2026-07-26.md" in memory["meta"]["processed_notes"]
        assert memory["meta"]["version"] == 1
        assert memory["meta"]["active_memory_token_estimate"] > 0

        assert "Auth system redesign" in memory["active_memory"]["work"]["ongoing_projects"]
        assert memory["active_memory"]["work"]["current_focus"] == "Login module refactoring"

        assert memory["tag_candidates"]["auth-system"]["count"] == 1
        assert memory["tag_candidates"]["auth-system"]["status"] == "pending"


def test_split_note_writes_multiple_ai_notes():
    """一篇原笔记拆分为多篇小笔记：写入多个分类目录，part 与 source 正确。"""
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)
        config = _make_config(vault)
        _write_raw_note(
            vault, "2026-07-27.md",
            "Sprint planning in the morning, went for a run after work to unwind.",
        )

        fake_llm = FakeLLM(MULTI_DOMAIN_FAKE_RESPONSE)
        with patch("scripts.process_notes.get_llm", return_value=fake_llm):
            process_new_notes(config, dry_run=False)

        work_note = vault / "ai_notes" / "work" / "planning" / "sprint-planning-day.md"
        run_note = vault / "ai_notes" / "wellbeing" / "exercise" / "evening-run.md"
        assert work_note.exists(), f"ai_note not found: {work_note}"
        assert run_note.exists(), f"ai_note not found: {run_note}"

        work_content = work_note.read_text(encoding="utf-8")
        run_content = run_note.read_text(encoding="utf-8")
        assert "source: raw_notes/2026-07-27.md" in work_content
        assert "source: raw_notes/2026-07-27.md" in run_content
        assert "part: 1/2" in work_content
        assert "part: 2/2" in run_content

        memory = json.loads(
            (vault / ".mindraft" / "memory.json").read_text(encoding="utf-8")
        )
        assert "2026-07-27.md" in memory["meta"]["processed_notes"]
        # memory_updates 属于整篇原笔记
        assert "夜跑" in memory["active_memory"]["wellbeing"]["recovery_activities"]
        # 所有小笔记的 tags 都计入候选
        assert memory["tag_candidates"]["sprint"]["count"] == 1
        assert memory["tag_candidates"]["running"]["count"] == 1


def test_default_single_file_retries_completed_drafts_but_not_processed_edits(tmp_path):
    config = _make_config(tmp_path)
    del config["ai_note_layout"]
    original = "Sprint planning in the morning, went for a run after work to unwind."
    _write_raw_note(tmp_path, "2026-07-27.md", original)
    _write_raw_note(tmp_path, "draft.md", "hi")
    llm = Mock(wraps=FakeLLM(MULTI_DOMAIN_FAKE_RESPONSE))
    output_dir = tmp_path / "ai_notes"
    index_path = get_ai_note_index_path(config)
    with patch("scripts.process_notes.get_llm", return_value=llm):
        process_new_notes(config, dry_run=True)
        assert not output_dir.exists()
        assert not get_memory_path(config).exists()
        llm.chat_json.reset_mock()
        memory = process_new_notes(config)
        original_path, = output_dir.rglob("*.md")
        contents = original_path.read_bytes()

        entries = build_note_catalog(memory, output_dir, index_path)["notes"]
        assert len(entries) == 2
        assert {entry["category"] for entry in entries} == {"work", "wellbeing"}
        assert {entry["source"] for entry in entries} == {"raw_notes/2026-07-27.md"}
        assert len({entry["section_id"] for entry in entries}) == 2
        assert len({entry["path"] for entry in entries}) == 1
        recent = build_recent_notes(memory, output_dir, index_path)["notes"]
        assert [note["path"].split("#")[1] for note in recent] == [entry["section_id"] for entry in entries]

        assert "draft.md" in memory["meta"]["skipped_note_hashes"]
        assert "draft.md" not in memory["meta"]["processed_notes"]
        assert process_new_notes(config) == memory
        llm.chat_json.assert_called_once()

        _write_raw_note(tmp_path, "draft.md", "Draft now meets the minimum length with a meaningful sentence.")
        _write_raw_note(tmp_path, "2026-07-27.md", original + " Added a note about hydrating after my run.")
        rerun = process_new_notes(config)
        assert process_new_notes(config) == rerun

    assert llm.chat_json.call_count == 2
    assert "draft.md" in llm.chat_json.call_args.kwargs["user"]
    assert rerun["meta"]["processed_notes"] == ["2026-07-27.md", "draft.md"]
    assert not rerun["meta"]["skipped_note_hashes"]
    assert rerun["tag_candidates"]["sprint"]["count"] == 2
    assert rerun["active_memory"]["wellbeing"]["recovery_activities"] == ["夜跑"]
    assert {path.name for path in output_dir.rglob("*.md")} == {"2026-07-27.md", "draft.md"}
    assert original_path.read_bytes() == contents


def test_refresh_keeps_memory_and_matching_section_links(tmp_path):
    config = {**_make_config(tmp_path), "ai_note_layout": "single_file"}
    name = "2026-07-27.md"
    original = "Sprint planning in the morning, went for a run after work to unwind."
    _write_raw_note(tmp_path, name, original)
    llm = Mock(wraps=FakeLLM(MULTI_DOMAIN_FAKE_RESPONSE))
    with patch("scripts.process_notes.get_llm", return_value=llm):
        process_new_notes(config)
        memory_snapshot = get_memory_path(config).read_bytes()
        ai_dir = tmp_path / "ai_notes"
        document = (ai_dir / "by-source" / name).rename(ai_dir / "moved.md")
        plan, exercise = read_note_frontmatter(document)["sections"]
        unchanged = document.read_bytes()
        refresh_note(config, name)
        llm.chat_json.assert_called_once()
        assert document.read_bytes() == unchanged

        update = deepcopy(MULTI_DOMAIN_FAKE_RESPONSE)
        update["notes"][0]["rewritten_content"] = "The sprint now includes a documented handoff."
        update["notes"][0]["tags"].append("handoff")
        update["notes"].reverse()
        update["memory_updates"][0]["value"] = "This should not be saved"
        llm.chat_json.side_effect = [{}, {}, update]
        _write_raw_note(tmp_path, name, original + " Added a documented handoff to the sprint.")
        with pytest.raises(NoteRefreshError, match="刷新 .* 失败"):
            refresh_note(config, name)
        assert llm.chat_json.call_count == 3
        assert document.read_bytes() == unchanged

        refresh_note(config, name)
        refresh_note(config, name)
        assert llm.chat_json.call_count == 4
        assert "上一版生成段落" in llm.chat_json.call_args.kwargs["user"]
        assert list(ai_dir.rglob("*.md")) == [document]
        assert [section["id"] for section in read_note_frontmatter(document)["sections"]] == [
            exercise["id"], plan["id"],
        ]
        assert "documented handoff" in read_section_bodies(document, {plan["id"], exercise["id"]})[plan["id"]]
        assert get_memory_path(config).read_bytes() == memory_snapshot


def test_refresh_never_reuses_removed_section_id_and_accepts_old_frontmatter(tmp_path):
    config = {**_make_config(tmp_path), "ai_note_layout": "single_file"}
    name = "source.md"
    _write_raw_note(tmp_path, name, "A journal entry with two distinct topics and enough detail to classify.")
    llm = Mock(wraps=FakeLLM(MULTI_DOMAIN_FAKE_RESPONSE))
    with patch("scripts.process_notes.get_llm", return_value=llm):
        process_new_notes(config)
        ai_dir = tmp_path / "ai_notes"
        document = ai_dir / "by-source" / name
        document.write_text(re.sub(r"^source_hash: .*\n", "", document.read_text(), flags=re.MULTILINE))
        initial_ids = {section["id"] for section in read_note_frontmatter(document)["sections"]}
        llm.chat_json.side_effect = [DEFAULT_FAKE_RESPONSE, MULTI_DOMAIN_FAKE_RESPONSE, DEFAULT_FAKE_RESPONSE]
        refresh_note(config, name)
        _write_raw_note(tmp_path, name, "A revised journal entry that restores both topics after removing them temporarily.")
        refresh_note(config, name)
        _write_raw_note(tmp_path, name, "A new revision that again replaces the earlier topics with a different one.")
        refresh_note(config, name)

    current = read_note_frontmatter(document)
    assert current["last_section_number"] == 6
    assert initial_ids.isdisjoint(section["id"] for section in current["sections"])
    for section_id in initial_ids:
        assert find_section_document(ai_dir, get_ai_note_index_path(config), section_id) is None
    for section in current["sections"]:
        assert find_section_document(ai_dir, get_ai_note_index_path(config), section["id"])[0] == Path("by-source/source.md")


def test_single_file_trial_retries_a_failed_checkpoint(tmp_path):
    config = {**_make_config(tmp_path), "ai_note_layout": "single_file"}
    _write_raw_note(tmp_path, "source.md", "Sprint planning in the morning, went for a run after work to unwind.")
    memory_path = get_memory_path(config)
    original_writer = safe_write_json

    def fail_checkpoint(path, data):
        if Path(path) == memory_path and "source.md" in data["meta"]["processed_notes"]:
            raise OSError("injected checkpoint failure")
        original_writer(path, data)

    llm = FakeLLM(MULTI_DOMAIN_FAKE_RESPONSE)
    with patch("scripts.process_notes.get_llm", return_value=llm):
        with patch("scripts.process_notes.safe_write_json", side_effect=fail_checkpoint):
            failed = process_new_notes(config)
        assert list((tmp_path / "ai_notes").rglob("*.md")) == []
        assert "source.md" not in failed["meta"]["processed_notes"]
        recovered = process_new_notes(config)
    assert len(list((tmp_path / "ai_notes").rglob("*.md"))) == 1
    assert recovered["meta"]["processed_notes"] == ["source.md"]
    assert recovered["tag_candidates"]["sprint"]["count"] == 1


def test_single_file_trial_preserves_raw_note_when_output_directory_is_a_symlink(tmp_path):
    config = {**_make_config(tmp_path), "ai_note_layout": "single_file"}
    original = "Sprint planning in the morning, went for a run after work to unwind."
    _write_raw_note(tmp_path, "source.md", original)
    output = tmp_path / "ai_notes"
    output.mkdir()
    (output / "by-source").symlink_to(tmp_path / "raw_notes", target_is_directory=True)
    with patch("scripts.process_notes.get_llm", return_value=FakeLLM(MULTI_DOMAIN_FAKE_RESPONSE)):
        memory = process_new_notes(config)
    assert (tmp_path / "raw_notes" / "source.md").read_text(encoding="utf-8") == original
    assert "source.md" not in memory["meta"]["processed_notes"]


def test_out_of_vocabulary_subcategory_accepted_with_warning(caplog):
    """词表外的 subcategory 应接受（软约束）并记录 warning。"""
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)
        config = _make_config(vault)
        _write_raw_note(vault, "2026-07-28.md", "Went bouldering with friends today.")

        response = {
            "notes": [
                {
                    "title": "Bouldering Day",
                    "domain": "wellbeing",
                    "subcategory": "climbing",  # 不在词表 wellbeing: [exercise] 中
                    "tags": [],
                    "summary": "Bouldering with friends",
                    "rewritten_content": "# Bouldering Day\n\nWent bouldering with friends.",
                }
            ],
            "questions": [],
            "memory_updates": [],
        }
        fake_llm = FakeLLM(response)
        with patch("scripts.process_notes.get_llm", return_value=fake_llm):
            with caplog.at_level("WARNING", logger="mindraft"):
                process_new_notes(config, dry_run=False)

        ai_note = vault / "ai_notes" / "wellbeing" / "climbing" / "bouldering-day.md"
        assert ai_note.exists(), "词表外 subcategory 的小笔记应正常写入"
        assert any("词表外" in r.message for r in caplog.records)


def test_dry_run_does_not_write_files():
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)
        config = _make_config(vault)
        _write_raw_note(vault, "2026-07-26.md", "Today I refactored the login module.")

        fake_llm = FakeLLM(DEFAULT_FAKE_RESPONSE)
        with patch("scripts.process_notes.get_llm", return_value=fake_llm):
            process_new_notes(config, dry_run=True)

        assert not (vault / "ai_notes").exists()
        assert not (vault / ".mindraft" / "memory.json").exists()


def test_skipped_note_recorded_as_draft():
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)
        config = _make_config(vault)
        _write_raw_note(vault, "short.md", "hi")  # too short

        fake_llm = FakeLLM(DEFAULT_FAKE_RESPONSE)
        with patch("scripts.process_notes.get_llm", return_value=fake_llm):
            process_new_notes(config, dry_run=False)

        memory_path = vault / ".mindraft" / "memory.json"
        memory = json.loads(memory_path.read_text(encoding="utf-8"))
        assert "short.md" in memory["meta"]["skipped_note_hashes"]
        assert "short.md" not in memory["meta"]["processed_notes"]
        assert not (vault / "ai_notes").exists()


def test_failed_note_not_marked_processed_and_retries():
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)
        config = _make_config(vault)
        _write_raw_note(vault, "good.md", "Today I refactored the login module.")
        _write_raw_note(vault, "bad.md", "This note will fail schema validation.")

        def fake_chat_json(system, user):
            if "good.md" in user:
                return DEFAULT_FAKE_RESPONSE
            return {"title": "Bad", "domain": "invalid", "subcategory": "daily"}

        fake_llm = FakeLLM(DEFAULT_FAKE_RESPONSE)
        fake_llm.chat_json = fake_chat_json

        with patch("scripts.process_notes.get_llm", return_value=fake_llm):
            process_new_notes(config, dry_run=False)

        memory_path = vault / ".mindraft" / "memory.json"
        memory = json.loads(memory_path.read_text(encoding="utf-8"))
        assert "good.md" in memory["meta"]["processed_notes"]
        assert "bad.md" not in memory["meta"]["processed_notes"]


def test_transient_failure_recovers_on_retry():
    """首次调用失败（如 JSON 解析异常），重试成功后笔记应正常处理。"""
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)
        config = _make_config(vault)
        _write_raw_note(vault, "flaky.md", "Today I refactored the login module.")

        call_count = {"n": 0}

        def flaky_chat_json(system, user):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise ValueError("Invalid control character at: line 6 column 40")
            return DEFAULT_FAKE_RESPONSE

        fake_llm = FakeLLM(DEFAULT_FAKE_RESPONSE)
        fake_llm.chat_json = flaky_chat_json

        with patch("scripts.process_notes.get_llm", return_value=fake_llm):
            process_new_notes(config, dry_run=False)

        assert call_count["n"] == 2, f"expected 1 retry, got {call_count['n']} calls"
        memory = json.loads((vault / ".mindraft" / "memory.json").read_text(encoding="utf-8"))
        assert "flaky.md" in memory["meta"]["processed_notes"]


if __name__ == "__main__":
    test_process_single_note_writes_ai_note_and_memory()
    test_split_note_writes_multiple_ai_notes()
    # test_out_of_vocabulary_subcategory_accepted_with_warning 依赖 pytest caplog，仅经 pytest 运行
    test_dry_run_does_not_write_files()
    test_skipped_note_recorded_as_draft()
    test_failed_note_not_marked_processed_and_retries()
    test_transient_failure_recovers_on_retry()
    print("\n所有 process_notes 测试通过。")
