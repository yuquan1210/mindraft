import json
from http.server import ThreadingHTTPServer
from threading import Thread
from unittest.mock import Mock, patch
from urllib.request import urlopen

import pytest

from scripts.note_graph import build_note_graph, note_graph_id
from scripts.note_sections import _replace_markdown, read_note_frontmatter, read_section_bodies, section_href, write_section_note
from scripts.process_notes import write_ai_notes
from scripts.related_notes import generate_related_notes, refresh_obsidian_links
from scripts.serve import make_handler
from scripts.utils import get_ai_note_index_path, get_relationships_path


def _section(vault, name, title, text, *, summary="Atlas repair register and tool inventory"):
    path = write_section_note(vault, name, [{
        "category": "work/projects", "title": title,
        "summary": summary, "rewritten_content": text,
    }])
    return path, read_note_frontmatter(path)["sections"][0]["id"]


def _check_candidates(system, user):
    payload = json.loads(user)
    assert "具体证据" in system
    links = []
    for number, endpoints in payload["pairs"].items():
        bodies = [payload["sections"][str(key)]["lines"]["3"] for key in endpoints]
        if all("ATLAS-37" in body for body in bodies):
            links.append({"pair": int(number), "reason": "同一 ATLAS-37 清单的续记 <verified>",
                          "evidence": [3, 3]})
    return {"links": links}


def test_related_links_resolve_both_ways_after_move_and_hide_when_stale(tmp_path):
    config = {"notes_vault_path": str(tmp_path)}
    source, first = _section(tmp_path, "2026-12-01.md", "Atlas repair register", "Started ATLAS-37.")
    target, second = _section(tmp_path, "2026-12-02.md", "Atlas tool inventory", "Closed ATLAS-37.")
    unrelated, contrast = _section(tmp_path, "2026-12-03.md", "Atlas tool inventory visit", "An unrelated register visit.")
    originals = {path: path.read_bytes() for path in (source, target, unrelated)}
    model = Mock()
    model.chat_json.side_effect = _check_candidates
    state_path = get_relationships_path(config)
    with patch("scripts.related_notes.get_llm", return_value=model):
        generate_related_notes(config, dry_run=True)
        assert not state_path.exists()
        assert all(path.read_bytes() == body for path, body in originals.items())
        generate_related_notes(config)
        snapshot = state_path.read_bytes()
        projected = {path: (path.stat().st_mtime_ns, path.read_bytes()) for path in originals}
        generate_related_notes(config)
    assert model.chat_json.call_count == 2
    assert state_path.read_bytes() == snapshot
    decisions = json.loads(snapshot)["pairs"]
    assert len(decisions) == 3
    assert sum(record["reason"] is not None for record in decisions.values()) == 1
    assert f"[Atlas tool inventory](ai_notes/by-source/2026-12-02.md#^{second})" in source.read_text()
    assert f"[Atlas repair register](ai_notes/by-source/2026-12-01.md#^{first})" in target.read_text()
    assert all((path.stat().st_mtime_ns, path.read_bytes()) == pair for path, pair in projected.items())
    assert unrelated.read_bytes() == originals[unrelated]
    assert read_section_bodies(source, {first}) == {first: "Started ATLAS-37."}
    assert read_section_bodies(target, {second}) == {second: "Closed ATLAS-37."}

    target = target.rename(target.parents[1] / "合并 (Atlas).md")
    with patch("scripts.related_notes.get_llm") as factory:
        generate_related_notes(config)
        factory.assert_not_called()
    assert f"(ai_notes/%E5%90%88%E5%B9%B6%20%28Atlas%29.md#^{second})" in source.read_text()
    assert "2026-12-02.md#^" not in source.read_text()
    dashboard = tmp_path / "dashboard"
    dashboard.mkdir()
    with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(config, dashboard)) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()

        def page(section_id, query=""):
            route = section_href(section_id, query=query)
            with urlopen(f"http://127.0.0.1:{server.server_port}{route}", timeout=5) as response:
                return response.read().decode()

        def graph():
            with urlopen(f"http://127.0.0.1:{server.server_port}/note-graph.json", timeout=5) as response:
                return json.load(response)

        try:
            first_page = page(first)
            assert f'href="{section_href(second)}"' in first_page
            assert f'href="{section_href(first)}"' in page(second)
            assert section_href(contrast) not in first_page
            assert "&lt;verified&gt;" in first_page
            assert "相关笔记" not in page(contrast)

            reader = page(first, "domain=work&page=2")
            first_id = note_graph_id("raw_notes/2026-12-01.md")
            assert f'href="/relationships.html?note={first_id}&amp;domain=work&amp;page=2"' in reader
            projected = graph()
            assert len(projected["nodes"]) == 3
            assert len(projected["edges"]) == 1
            [record] = projected["edges"][0]["reasons"]
            assert {section["href"] for section in record["sections"]} == {section_href(first), section_href(second)}
            assert record["reason"].endswith("<verified>")
            assert "Started ATLAS-37." not in json.dumps(projected)
            assert "查看关系图" in page(contrast)

            target.write_text(target.read_text().replace("Closed ATLAS-37.", "New project started."))
            assert "相关笔记" not in page(first)
            assert "查看关系图" in page(first)
            assert graph() == {"nodes": projected["nodes"], "edges": []}
            with patch("scripts.related_notes.get_llm") as factory:
                refresh_obsidian_links(config)
                factory.assert_not_called()
            assert "**相关笔记**" not in source.read_text() + target.read_text()
            assert state_path.read_bytes() == snapshot
            with patch("scripts.related_notes.get_llm", return_value=model):
                generate_related_notes(config)
                generate_related_notes(config)
            assert model.chat_json.call_count == 3
            assert all(record["reason"] is None for record in json.loads(state_path.read_bytes())["pairs"].values())
        finally:
            server.shutdown()
            worker.join(timeout=5)


def test_global_graph_groups_fragments_and_includes_unprocessed_notes(tmp_path):
    config = {"notes_vault_path": str(tmp_path)}
    raw = tmp_path / "raw_notes"
    raw.mkdir()
    (raw / "draft.md").write_text("Unprocessed private body", encoding="utf-8")
    fragments = [{"title": title, "category": "work/projects", "summary": "Atlas repair register and tool inventory",
                  "rewritten_content": "Continued ATLAS-37."} for title in ("Atlas repair register", "Atlas inventory")]
    write_section_note(tmp_path, "2026-12-01.md", fragments)
    write_section_note(tmp_path, "2026-12-02.md", fragments)
    write_ai_notes(tmp_path, "legacy.md", fragments)
    model = Mock()
    model.chat_json.side_effect = _check_candidates
    with patch("scripts.related_notes.get_llm", return_value=model):
        generate_related_notes(config)

    graph = build_note_graph(raw, tmp_path / "ai_notes", get_ai_note_index_path(config), get_relationships_path(config))
    nodes = {entry["title"]: entry for entry in graph["nodes"]}
    assert {title: len(node["sections"]) for title, node in nodes.items()} == {
        "2026-12-01": 2, "2026-12-02": 2, "draft": 0, "legacy": 2,
    }
    assert all(section["href"].startswith("/ai_notes/") for section in nodes["legacy"]["sections"])
    assert "Unprocessed private body" not in json.dumps(graph)
    [edge] = graph["edges"]
    assert {edge["source"], edge["target"]} == {nodes["2026-12-01"]["id"], nodes["2026-12-02"]["id"]}
    assert len(edge["reasons"]) == 4


def test_obsidian_link_targets_one_of_two_sections_with_the_same_title(tmp_path):
    config = {"notes_vault_path": str(tmp_path)}
    source, first = _section(tmp_path, "2026-12-01.md", "Atlas repair register", "Started ATLAS-37.")
    summary = "Atlas repair register and tool inventory"
    target = write_section_note(tmp_path, "2026-12-02.md", [
        {"category": "growth/projects", "title": "Atlas [register]", "summary": summary,
         "rewritten_content": "An unrelated register visit."},
        {"category": "work/projects", "title": "Atlas [register]", "summary": summary,
         "rewritten_content": "Closed ATLAS-37."},
    ])
    wrong, right = (entry["id"] for entry in read_note_frontmatter(target)["sections"])
    with patch("scripts.related_notes.get_llm") as factory:
        factory.return_value.chat_json.side_effect = _check_candidates
        generate_related_notes(config)

    markdown = source.read_text()
    assert f"[Atlas \\[register\\]](ai_notes/by-source/2026-12-02.md#^{right})" in markdown
    assert f"#^{wrong}" not in markdown
    assert f"分类：work / projects ^{right}" in target.read_text()
    assert f"^{wrong}" not in target.read_text()
    assert f"#^{first}" in target.read_text()
    assert read_section_bodies(target, {wrong, right}) == {
        wrong: "An unrelated register visit.", right: "Closed ATLAS-37.",
    }


def test_obsidian_projection_can_retry_a_failed_anchor_write(tmp_path):
    config = {"notes_vault_path": str(tmp_path)}
    source, first = _section(tmp_path, "2026-12-01.md", "Atlas repair register", "Started ATLAS-37.")
    target, second = _section(tmp_path, "2026-12-02.md", "Atlas tool inventory", "Closed ATLAS-37.")
    def fail_on_target(path, markdown):
        if path == target:
            raise OSError("temporary write failure")
        _replace_markdown(path, markdown)

    with patch("scripts.related_notes.get_llm") as factory:
        model = factory.return_value
        model.chat_json.side_effect = _check_candidates
        with patch("scripts.note_sections._replace_markdown", side_effect=fail_on_target):
            generate_related_notes(config)
        assert f"#^{second}" not in source.read_text()
        assert f"^{second}" not in target.read_text()
        generate_related_notes(config)
        model.chat_json.assert_called_once()

    assert f"#^{second}" in source.read_text()
    assert f"#^{first}" in target.read_text()


@pytest.mark.parametrize("invalid_link", [
    {"pair": 2, "reason": "编号不存在", "evidence": [3, 3]},
    {"pair": 1, "reason": "引文不存在", "evidence": [3, 99]},
    {"pair": 1, "reason": "缺少引文"},
])
def test_invalid_related_result_retries_and_next_analysis_can_recover(tmp_path, invalid_link):
    config = {"notes_vault_path": str(tmp_path)}
    _section(tmp_path, "2026-12-01.md", "Atlas repair register", "Started ATLAS-37.")
    _section(tmp_path, "2026-12-02.md", "Atlas tool inventory", "Closed ATLAS-37.")
    model = Mock()
    invalid = {"links": [invalid_link]}
    model.chat_json.side_effect = [invalid, invalid]
    with patch("scripts.related_notes.get_llm", return_value=model):
        generate_related_notes(config)
        assert model.chat_json.call_count == 2
        assert not get_relationships_path(config).exists()
        model.chat_json.side_effect = _check_candidates
        generate_related_notes(config)
    assert model.chat_json.call_count == 3
    assert get_relationships_path(config).is_file()


@pytest.mark.parametrize(("first", "second"), [
    (("Dovetail", "给老想法做个原型。", "Dovetail 最初想把社区植物记成地图。"),
     ("导入功能", "这一轮开始写导入脚本。", "Dovetail 已经能导入树木清单。")),
    (("导入对账", "排查迁移后的行数差异。", "修改 Flowdesk 的 route_type 后状态没变，更新没有传到索引。"),
     ("筛选差异", "同一条件查出了不同结果。", "Flowdesk 更改 route type 但仍处于 closed 时，没触发索引同步。")),
    (("半年目标", "为下一步找方向。", "本周要问阿水当 sponsor。"),
     ("审批进度", "完成周内待办。", "已经和阿水确认由她担任 sponsor。")),
], ids=["named-project", "same-trigger-and-effect", "plan-and-outcome"])
def test_relationship_candidates_can_use_clues_in_the_body(tmp_path, first, second):
    config = {"notes_vault_path": str(tmp_path)}
    ids = []
    for day, (title, summary, body) in enumerate((first, second), 1):
        _, section_id = _section(tmp_path, f"2026-12-0{day}.md", title, body, summary=summary)
        ids.append(section_id)

    def evaluate(system, user):
        payload = json.loads(user)
        assert "具体证据" in system
        assert len(payload["pairs"]) == 1
        excerpts = [payload["sections"][str(key)]["lines"]["3"] for key in payload["pairs"]["1"]]
        assert set(excerpts) == {first[2], second[2]}
        return {"links": [{"pair": 1, "reason": "同一事项有后续记录", "evidence": [3, 3]}]}

    with patch("scripts.related_notes.get_llm") as factory:
        factory.return_value.chat_json.side_effect = evaluate
        generate_related_notes(config)
        factory.return_value.chat_json.assert_called_once()

    records = json.loads(get_relationships_path(config).read_bytes())["pairs"]
    assert records[" ".join(sorted(ids))]["reason"] == "同一事项有后续记录"


@pytest.mark.parametrize(("summary", "first", "second"), [
    ("例行跑步 routine training", "周一在河边慢跑，天气凉快。", "周日去操场慢跑，碰到阵雨。"),
    ("记录数据删除 delete handling", "用命令行删除废弃的实验数据表。", "给客户请求加软删除标记。"),
], ids=["repeated-routine", "different-deletion-objects"])
def test_weak_existing_links_are_reverified_and_can_be_removed(tmp_path, summary, first, second):
    config = {"notes_vault_path": str(tmp_path)}
    _section(tmp_path, "2026-12-01.md", "第一条", first, summary=summary)
    _section(tmp_path, "2026-12-02.md", "第二条", second, summary=summary)
    state_path = get_relationships_path(config)

    def legacy_match(system, user):
        return {"links": [{"pair": 1, "reason": "有同一活动或操作", "evidence": [3, 3]}]}

    def evaluate(system, user):
        assert "两次做同样的例行活动、两种对象的相似操作" in system
        assert len(json.loads(user)["pairs"]) == 1
        return {"links": []}

    with patch("scripts.related_notes.get_llm") as factory:
        model = factory.return_value
        with patch("scripts.related_notes.VERIFICATION_VERSION", 1):
            model.chat_json.side_effect = legacy_match
            generate_related_notes(config)
        old_state = state_path.read_bytes()
        assert next(iter(json.loads(old_state)["pairs"].values()))["reason"]

        model.chat_json.side_effect = OSError("temporary failure")
        generate_related_notes(config)
        assert model.chat_json.call_count == 3
        assert state_path.read_bytes() == old_state

        model.chat_json.side_effect = evaluate
        generate_related_notes(config)
        generate_related_notes(config)
        assert model.chat_json.call_count == 4

    assert next(iter(json.loads(state_path.read_bytes())["pairs"].values()))["reason"] is None
