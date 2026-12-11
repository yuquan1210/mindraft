# scripts/process_notes.py
import json
from copy import deepcopy
import logging
import re
from datetime import datetime
from pathlib import Path

import yaml

from scripts.memory import compress_memory, maybe_generate_weekly_snapshot, sync_original_order
from scripts.llm_factory import get_llm
from scripts.schemas import PROCESS_NOTE_SCHEMA, MEMORY_UPDATE_SCHEMA, validate_llm_output
from scripts.memory_state import create_initial_memory, load_memory
from scripts.llm_calls import validated_call_with_retry
from scripts.prompts import NOTE_PROCESSOR_ROLE
from scripts.skill_loader import build_system_prompt
from scripts.note_filter import should_skip_note, group_notes_for_processing
from scripts.note_sections import write_section_note
from scripts.utils import (
    safe_write_json,
    token_estimate,
    today_iso,
    get_memory_path,
    get_nested,
    set_nested,
    exists_nested,
    is_semantically_duplicate,
)

logger = logging.getLogger("mindraft")


def process_new_notes(config: dict, dry_run: bool = False):
    """处理 raw_notes 中的新笔记。"""
    layout = config.get("ai_note_layout", "single_file")
    if layout not in ("split", "single_file"):
        raise ValueError("ai_note_layout 必须是 split 或 single_file")
    vault = Path(config["notes_vault_path"]).expanduser()
    memory_path = get_memory_path(config)
    memory = load_memory(memory_path)

    previous_tags = deepcopy(memory.get("tag_candidates", {}))
    update_tag_candidates(memory, [])
    if memory.get("tag_candidates", {}) != previous_tags and not dry_run:
        safe_write_json(str(memory_path), memory)
    maybe_generate_weekly_snapshot(memory, config, dry_run)
    sync_original_order(memory)
    llm = get_llm(config)
    compress_memory(memory, llm, config, dry_run)
    token_method = config.get("token_estimation", "char_ratio")

    processed = set(memory["meta"]["processed_notes"])
    all_notes = sorted(vault.glob("raw_notes/*.md"))
    new_notes = []
    skipped = []

    for note_path in all_notes:
        if note_path.name in processed:
            continue
        content = note_path.read_text(encoding="utf-8")
        skip, reason = should_skip_note(content, config)
        if skip:
            skipped.append({"name": note_path.name, "reason": reason})
            memory["meta"]["processed_notes"].append(note_path.name)
            logger.info(f"跳过笔记 {note_path.name}：{reason}")
            continue
        new_notes.append({"name": note_path.name, "content": content, "path": note_path})

    if not new_notes:
        logger.info("没有新的有效笔记需要处理")
        if skipped and not dry_run:
            safe_write_json(str(memory_path), memory)
        return memory

    # 先保存被跳过的笔记标记，避免丢失
    if skipped and not dry_run:
        safe_write_json(str(memory_path), memory)

    groups = group_notes_for_processing(new_notes, config)
    logger.info(f"待处理 {len(new_notes)} 篇笔记，分为 {len(groups)} 组")

    for group in groups:
        # Phase 1 每组只有一篇笔记
        note = group[0]
        written_paths = []
        try:
            result = _call_with_retry(note, memory, llm, config)
            fragments = result["notes"]
            categories = [f["category"] for f in fragments]
            output_count = 1 if layout == "single_file" else len(fragments)

            if dry_run:
                logger.info(f"[DRY-RUN] 将处理 {note['name']} → {output_count} 份文件，分类：{categories}")

            candidate = deepcopy(memory)
            apply_memory_updates(candidate["active_memory"], result.get("memory_updates", []))
            all_tags = [tag for f in fragments for tag in f.get("tags", [])]
            update_tag_candidates(candidate, all_tags)
            candidate["meta"]["processed_notes"].append(note["name"])
            candidate["meta"]["last_updated"] = today_iso()
            candidate["meta"]["version"] += 1
            candidate["meta"]["active_memory_token_estimate"] = token_estimate(
                json.dumps(candidate["active_memory"], ensure_ascii=False), token_method
            )
            sync_original_order(candidate)
            if not dry_run:
                if layout == "single_file":
                    written_paths = [write_section_note(vault, note["name"], fragments)]
                else:
                    written_paths = write_ai_notes(vault, note["name"], fragments)
                safe_write_json(str(memory_path), candidate)
            memory = candidate
            written_paths = []  # Checkpoint committed; never roll back successful outputs.
            compress_memory(memory, llm, config, dry_run)
            logger.info(f"✓ 已处理 {note['name']} → {output_count} 份文件，分类：{categories}")
        except Exception as e:
            _remove_uncommitted_notes(written_paths)
            logger.error(f"处理笔记 {note['name']} 失败：{_friendly_error(e)}（已跳过该笔记，下次运行时会重新处理）")
            continue

    return memory


def process_single_note(note: dict, memory: dict, llm, config: dict) -> dict:
    """调用 LLM 处理单篇笔记。"""
    system = build_system_prompt("process_note", NOTE_PROCESSOR_ROLE, config)
    user_content = f"""用户历史记忆摘要（active_memory）：
{json.dumps(memory['active_memory'], ensure_ascii=False, indent=2)}

请处理以下原始笔记：
文件名：{note['name']}

内容：
{note['content']}"""
    return llm.chat_json(system=system, user=user_content)


def _call_with_retry(note: dict, memory: dict, llm, config: dict) -> dict:
    """调用 LLM 处理单篇笔记并校验返回，失败时重试一次。"""
    result = deepcopy(validated_call_with_retry(
        lambda: process_single_note(note, memory, llm, config), PROCESS_NOTE_SCHEMA
    ))
    vocabulary = config.get("subcategory_vocabulary") or {}
    for fragment in result["notes"]:
        fragment["category"] = f"{fragment['domain']}/{fragment['subcategory']}"
        known = vocabulary.get(fragment["domain"], [])
        if known and fragment["subcategory"] not in known:
            logger.warning("笔记 %s 使用了词表外的 subcategory %s（可考虑回填 config.subcategory_vocabulary）",
                           note["name"], fragment["category"])
    return result


def _friendly_error(e: Exception) -> str:
    """将底层异常翻译成易读的中文说明。"""
    msg = str(e)
    if isinstance(e, json.JSONDecodeError) or "Invalid control character" in msg or "Expecting" in msg:
        return f"LLM 返回的内容不是合法 JSON（{msg}）"
    if msg.startswith("Schema validation failed"):
        return f"LLM 返回的字段不符合格式要求（{msg}）"
    return msg


def apply_memory_updates(active_memory: dict, updates: list):
    """应用 LLM 返回的记忆更新指令。"""
    for update in updates:
        valid, error = validate_llm_output(update, MEMORY_UPDATE_SCHEMA)
        if not valid:
            logger.warning("已忽略非法记忆更新：%s", error)
            continue
        action = update.get("action")
        path = update.get("path")
        value = update.get("value")

        if action == "APPEND_TO":
            target = get_nested(active_memory, path)
            if not isinstance(target, list):
                logger.warning(
                    f"已忽略一条记忆更新：APPEND_TO 目标 {path} 在 active_memory 中不存在或不是列表"
                    f"（LLM 可能自创了路径或写错域前缀）"
                )
                continue
            if isinstance(value, str) and is_semantically_duplicate(value, target):
                continue
            if value not in target:
                target.append(value)
        elif action == "SET_IF_NEW":
            if not exists_nested(active_memory, path):
                set_nested(active_memory, path, value)
            else:
                current = get_nested(active_memory, path)
                if not current:
                    set_nested(active_memory, path, value)
        else:
            logger.warning(f"已忽略一条记忆更新：action={action} 非法（只允许 APPEND_TO / SET_IF_NEW）")


class _FlowList(list):
    """标记类：强制 YAML 以 flow 风格（inline array）序列化，用于 frontmatter tags。"""


class _FrontmatterDumper(yaml.SafeDumper):
    """frontmatter 专用 Dumper，避免污染全局 yaml 配置。"""


_FrontmatterDumper.add_representer(
    _FlowList,
    lambda dumper, data: dumper.represent_sequence(
        "tag:yaml.org,2002:seq", data, flow_style=True
    ),
)


def write_ai_notes(vault: Path, raw_name: str, fragments: list):
    """将拆分后的小笔记逐篇写入 ai_notes/ 目录。"""
    written = []
    try:
        _write_ai_note_fragments(vault, raw_name, fragments, written)
    except Exception:
        _remove_uncommitted_notes(written)
        raise
    return written


def _remove_uncommitted_notes(paths):
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.exception("无法清理未提交的 AI 笔记 %s", path)


def _write_ai_note_fragments(vault, raw_name, fragments, written):
    total = len(fragments)
    for index, fragment in enumerate(fragments, start=1):
        category = fragment["category"]
        title = fragment["title"]
        slug = title_to_slug(title)

        target_dir = vault / "ai_notes" / category
        target_dir.mkdir(parents=True, exist_ok=True)

        base_path = target_dir / f"{slug}.md"
        target_path = base_path
        counter = 2
        while target_path.exists():
            target_path = target_dir / f"{slug}-{counter}.md"
            counter += 1

        frontmatter = {
            "title": title,
            "processed_at": datetime.now().isoformat(timespec="seconds"),
            "category": category,
            "tags": _FlowList(fragment.get("tags", [])),
            "summary": fragment.get("summary", ""),
            "source": f"raw_notes/{raw_name}",
            "part": f"{index}/{total}",
        }

        content = "---\n"
        content += yaml.dump(
            frontmatter, Dumper=_FrontmatterDumper, allow_unicode=True, sort_keys=False
        )
        content += "---\n\n"
        content += fragment["rewritten_content"]

        with target_path.open("x", encoding="utf-8") as output:
            written.append(target_path)
            output.write(content)


def update_tag_candidates(memory: dict, tags: list):
    """更新 tag 候选统计。count ≥ 3 升级为 active。"""
    candidates = memory.setdefault("tag_candidates", {})
    tag_pattern = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
    for tag in dict.fromkeys(tags):
        if not tag_pattern.match(tag):
            logger.warning(f"已忽略候选 tag {tag}：格式非法（要求英文小写连字符，如 system-design）")
            continue
        if tag not in candidates:
            candidates[tag] = {"count": 0, "status": "pending"}
        candidates[tag]["count"] += 1
    for info in candidates.values():
        if info["count"] >= 3:
            info["status"] = "active"


def title_to_slug(title: str) -> str:
    """将英文标题转换为文件名 slug。"""
    slug = title.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s_]+", "-", slug)
    slug = re.sub(r"-+", "-", slug)
    slug = slug.strip("-")
    return slug or "untitled"
