"""Generate a mature synthetic vault and exercise incremental analysis offline."""

import argparse
from datetime import datetime, timedelta
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import Mock, patch

import run
from scripts import analyze, process_notes, related_notes, scene, utils
from scripts.llm.base import BaseLLM
from scripts.memory import archive_entry, sync_original_order
from scripts.memory_state import create_initial_memory, DOMAINS, load_memory
from scripts.note_graph import build_note_graph
from scripts.note_sections import SECTION_ROUTE, read_note_frontmatter, write_section_note
from scripts.recent_notes import build_note_catalog, find_section_document

TEMPLATES = Path(__file__).parent / "everyday-mixed" / "raw_notes"
SUBCATEGORIES = dict(zip(DOMAINS, ("daily", "daily", "reflection", "recovery", "reflection")))
BATCH = [f"pending-{number:02}.md" for number in range(1, 11)]
INTERRUPTED = BATCH[len(BATCH) // 2]


def seed_vault(vault, count, *, single_file=False):
    raw = vault / "raw_notes"
    raw.mkdir(parents=True)
    samples = [path.read_text(encoding="utf-8") for path in sorted(TEMPLATES.glob("*.md"))]
    memory = create_initial_memory()
    meta = memory["meta"]
    last_sunday = datetime.now().replace(hour=18, minute=0, second=0, microsecond=0)
    last_sunday -= timedelta(days=last_sunday.weekday() + 1)
    fragment_count = 0

    with patch.object(process_notes, "datetime") as clock:
        for number in range(1, count + 1):
            recorded = last_sunday - timedelta(days=count - number)
            name = recorded.date().isoformat() + ".md"
            text = samples[(number - 1) % len(samples)]
            (raw / name).write_text(f"- 第 {number} 次活动记录\n\n{text}", encoding="utf-8")
            fragments = []
            for part in range(1, 2 + (number - 1) % len(DOMAINS)):
                domain = DOMAINS[(number + part - 2) % len(DOMAINS)]
                fragments.append({
                    "category": f"{domain}/{SUBCATEGORIES[domain]}",
                    "title": f"Field Note {number} Part {part}",
                    "summary": f"第 {number} 次活动的观察记录。",
                    "rewritten_content": text,
                    "tags": ["field-notes"],
                })
            if single_file and number in (2, 4):
                fragments[0].update(title=f"Atlas Tool Register Entry {number}",
                                    summary="Atlas Tool Register handoff", rewritten_content="Continued ATLAS-37.")
            clock.now.return_value = recorded
            if single_file and number % 2 == 0:
                write_section_note(vault, name, fragments)
            else:
                process_notes.write_ai_notes(vault, name, fragments)
            process_notes.update_tag_candidates(memory, ["field-notes"])
            meta["processed_notes"].append(name)
            meta["version"] = number
            meta["last_updated"] = recorded.date().isoformat()
            memory["active_memory"]["work"]["current_focus"] = f"整理第 {number} 次活动并交接。"
            if recorded.weekday() == 6:
                memory["history_archive"].append(archive_entry(memory, "weekly", recorded))
            if number % 21 == 0:
                memory["history_archive"].append(archive_entry(memory, "compression", recorded))
            fragment_count += len(fragments)

    meta["weekly_checkpoint"] = last_sunday.isoformat()
    sync_original_order(memory)
    utils.safe_write_json(vault / ".mindraft" / "memory.json", memory)
    return memory, fragment_count


def note_response(name):
    return {
        "notes": [{
            "title": f"New Field Note {Path(name).stem}",
            "domain": "work",
            "subcategory": "daily",
            "tags": ["field-notes"],
            "summary": "补记交班时安排的下一步。",
            "rewritten_content": "把下一次值班的交接安排写在卡片上。",
        }],
        "memory_updates": [{
            "action": "APPEND_TO", "path": "work.recurring_signals",
            "value": f"补记值班交接观察 {name}。",
        }],
    }


def exercise(root, size, *, single_file=False):
    dashboard = root / "dashboard"
    dashboard.mkdir()
    for part in ("assets", "fixtures", "world"):
        (dashboard / part).symlink_to(scene.DASHBOARD_DIR / part, target_is_directory=True)
    data = dashboard / "data"
    vault = root / "vault"
    seeded, fragments = seed_vault(vault, size, single_file=single_file)
    initial_notes = seeded["meta"]["processed_notes"]
    initial_history = seeded["history_archive"]
    print(f"Seeded {size:,} raw notes, {fragments:,} fragments, {len(initial_history):,} archive entries")

    config = {**utils.load_config(), "notes_vault_path": str(vault),
              "ai_note_layout": "single_file" if single_file else "split"}
    processor = Mock(spec=BaseLLM)
    summary = Mock(spec=BaseLLM)
    director = Mock(spec=BaseLLM)
    linker = Mock(spec=BaseLLM)

    def evaluate_links(system, user):
        payload = json.loads(user)
        return {"links": [{"pair": int(number), "reason": "同一 ATLAS-37 清单的交接记录",
                           "evidence": [3, 3]}
                          for number, ids in payload["pairs"].items()
                          if all("ATLAS-37" in payload["sections"][str(key)]["lines"]["3"] for key in ids)]}

    linker.chat_json.side_effect = evaluate_links
    summary.chat_json.return_value = {
        **{f"{domain}_summary": "把观察写下来，方便下次交接。" for domain in DOMAINS},
        "daily_insight": "先理清下一步。",
        "mbti_description": "偏向用简单的记录整理观察。",
    }
    director.chat_json.return_value = {
        "activity": "reflecting", "emote": "none", "description": "整理交接笔记。",
        "bubble": "从一条观察开始。", "script": [{"action": "wait", "seconds": 1}],
    }
    memory_path = utils.get_memory_path(config)
    scene_path = utils.get_scene_state_path(config)
    scene_export = data / "scene.json"

    def analyze_once(label, *args):
        start = perf_counter()
        with patch.object(sys, "argv", ["run.py", "--analyze", *args]):
            run.main()
        print(f"{label}: {perf_counter() - start:.2f}s", flush=True)

    with (
        patch.object(run, "load_config", return_value=config),
        patch.object(utils, "PROJECT_ROOT", root),
        patch.object(analyze, "DASHBOARD_DATA_DIR", data),
        patch.object(scene, "DASHBOARD_DIR", dashboard),
        patch.object(process_notes, "get_llm", return_value=processor),
        patch.object(analyze, "get_llm", return_value=summary),
        patch.object(related_notes, "get_llm", return_value=linker),
        patch.object(scene, "get_llm", return_value=director),
    ):
        analyze_once("First analysis of the mature vault")
        assert processor.chat_json.call_count == 0
        assert summary.chat_json.call_count == director.chat_json.call_count == 1
        first = load_memory(memory_path)
        assert first["history_archive"][:-1] == initial_history
        assert first["history_archive"][-1]["trigger"] == "weekly"
        assert first["meta"]["processed_notes"] == initial_notes
        expected_linker_calls = int(single_file and size >= 4)
        assert linker.chat_json.call_count == expected_linker_calls
        if expected_linker_calls:
            saved = json.loads(utils.get_relationships_path(config).read_text(encoding="utf-8"))
            assert sum(link["reason"] is not None for link in saved["pairs"].values()) == 1

        original = scene_export.read_bytes()
        scene_export.unlink()
        analyze_once("Unchanged vault with missing scene export")
        assert scene_export.read_bytes() == original
        assert processor.chat_json.call_count == 0
        assert summary.chat_json.call_count == director.chat_json.call_count == 1
        assert linker.chat_json.call_count == expected_linker_calls

        responses = []
        for name in BATCH:
            (vault / "raw_notes" / name).write_text(
                f"- 新增交接记录 {name}。先检查借出的工具，再和下一位值班同伴对照登记卡。\n",
                encoding="utf-8",
            )
            if name == INTERRUPTED:
                responses.extend(({}, {}))
            else:
                responses.append(note_response(name))
        processor.chat_json.side_effect = responses
        analyze_once("Ten new notes with one rejected twice")
        completed = [name for name in BATCH if name != INTERRUPTED]
        assert load_memory(memory_path)["meta"]["processed_notes"] == initial_notes + completed
        assert processor.chat_json.call_count == len(BATCH) + 1
        assert summary.chat_json.call_count == director.chat_json.call_count == 2

        processor.chat_json.side_effect = [note_response(INTERRUPTED)]
        analyze_once("Resume the remaining note")
        finished = load_memory(memory_path)
        assert finished["meta"]["processed_notes"] == initial_notes + completed + [INTERRUPTED]
        assert finished["history_archive"] == first["history_archive"]
        assert processor.chat_json.call_count == len(BATCH) + 2
        assert summary.chat_json.call_count == director.chat_json.call_count == 3
        assert finished["tag_candidates"]["field-notes"]["count"] == size + len(BATCH)
        stats = json.loads((data / "stats.json").read_text(encoding="utf-8"))
        assert stats["total_notes"] == size + len(BATCH)
        assert sum(stats["category_counts"].values()) == fragments + len(BATCH)
        recent = json.loads((data / "recent_notes.json").read_text(encoding="utf-8"))["notes"]
        assert [entry["filename"] for entry in recent] == [INTERRUPTED, *reversed(completed)]
        if single_file:
            ai_notes = vault / "ai_notes"
            index = utils.get_ai_note_index_path(config)
            catalog = build_note_catalog(finished, ai_notes, index)["notes"]
            assert len(catalog) == fragments + len(BATCH)
            for entry in recent:
                route, _, section_id = entry["path"].partition("#")
                assert route == SECTION_ROUTE + section_id
            path, entries = find_section_document(ai_notes, index, section_id)
            assert path == Path("by-source") / recent[-1]["filename"]
            assert entries[0]["section_id"] == section_id
        else:
            assert all((vault / entry["path"]).is_file() for entry in recent)

        scene_snapshot = scene_path.read_bytes()
        relationship_calls = linker.chat_json.call_count
        analyze_once("Unchanged vault after the batch")
        assert scene_path.read_bytes() == scene_snapshot
        assert processor.chat_json.call_count == len(BATCH) + 2
        assert summary.chat_json.call_count == director.chat_json.call_count == 3
        assert linker.chat_json.call_count == relationship_calls

        draft = vault / "raw_notes" / "draft.md"
        draft.write_text("草稿", encoding="utf-8")
        analyze_once("Record a short draft")
        assert load_memory(memory_path)["meta"]["skipped_note_hashes"].keys() == {draft.name}
        analyze_once("Unchanged draft")
        assert processor.chat_json.call_count == len(BATCH) + 2
        draft.write_text("- 完成草稿：把今天收到的工具清单与下一班安排写进交接登记卡。\n", encoding="utf-8")
        processor.chat_json.side_effect = [note_response(draft.name)]
        analyze_once("Process the completed draft")
        assert not load_memory(memory_path)["meta"]["skipped_note_hashes"]
        assert load_memory(memory_path)["meta"]["processed_notes"][-1] == draft.name
        assert processor.chat_json.call_count == len(BATCH) + 3

        if single_file:
            document = ai_notes / "by-source" / draft.name
            ids = [section["id"] for section in read_note_frontmatter(document)["sections"]]
            with draft.open("a", encoding="utf-8") as raw:
                raw.write("- 新安排：星期五归还工具。\n")
            update = note_response(draft.name)
            body = "在交接卡上写明星期五归还工具。"
            update["notes"][0]["rewritten_content"] = body
            processor.chat_json.side_effect = [update]
            memory_snapshot = memory_path.read_bytes()
            summary_calls = summary.chat_json.call_count
            director_calls = director.chat_json.call_count
            analyze_once("Refresh the edited entry", "--refresh-note", draft.name)
            assert body in document.read_text(encoding="utf-8")
            assert [section["id"] for section in read_note_frontmatter(document)["sections"]] == ids
            assert memory_path.read_bytes() == memory_snapshot
            (data / "recent_notes.json").unlink()
            analyze_once("Recover note projections on an unchanged refresh", "--refresh-note", draft.name)
            assert (data / "recent_notes.json").is_file()
            assert processor.chat_json.call_count == len(BATCH) + 4
            assert summary.chat_json.call_count == summary_calls
            assert director.chat_json.call_count == director_calls

            start = perf_counter()
            graph = build_note_graph(draft.parent, ai_notes, index, utils.get_relationships_path(config))
            assert len(graph["nodes"]) == size + len(BATCH) + 1
            assert len({node["id"] for node in graph["nodes"]}) == len(graph["nodes"])
            assert len(graph["edges"]) == 1
            print(f"Read-only graph projection for {len(graph['nodes']):,} notes: {perf_counter() - start:.2f}s")

    print("PASS: no duplicate processing, preserved history, correct recent notes, zero model calls on cached runs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes", type=int, default=1000, help="number of already processed notes")
    parser.add_argument("--single-file", action="store_true", help="seed both layouts and process new notes into single files")
    args = parser.parse_args()
    if args.notes < 1:
        parser.error("--notes must be positive")
    with TemporaryDirectory(prefix="mindraft-vault-scale-") as temp:
        exercise(Path(temp), args.notes, single_file=args.single_file)


if __name__ == "__main__":
    main()
