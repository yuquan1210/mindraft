import json
from http.server import ThreadingHTTPServer
from threading import Thread
from unittest.mock import Mock, patch
from urllib.request import urlopen

from scripts.note_sections import read_note_frontmatter, section_href, write_section_note
from scripts.related_notes import generate_related_notes
from scripts.serve import make_handler
from scripts.utils import get_relationships_path


def _section(vault, name, title, text):
    path = write_section_note(vault, name, [{
        "category": "work/projects", "title": title,
        "summary": "Atlas repair register and tool inventory", "rewritten_content": text,
    }])
    return path, read_note_frontmatter(path)["sections"][0]["id"]


def _check_candidates(system, user):
    payload = json.loads(user)
    assert "具体证据" in system
    links = []
    for number, endpoints in payload["pairs"].items():
        bodies = [payload["sections"][str(key)]["text"] for key in endpoints]
        if all("ATLAS-37" in body for body in bodies):
            links.append({"pair": int(number), "reason": "同一 ATLAS-37 清单的续记 <verified>"})
    return {"links": links}


def test_related_links_resolve_both_ways_after_move_and_hide_when_stale(tmp_path):
    config = {"notes_vault_path": str(tmp_path)}
    _, first = _section(tmp_path, "2026-12-01.md", "Atlas repair register", "Started ATLAS-37.")
    target, second = _section(tmp_path, "2026-12-02.md", "Atlas tool inventory", "Closed ATLAS-37.")
    _, contrast = _section(tmp_path, "2026-12-03.md", "Atlas tool inventory visit", "An unrelated register visit.")
    model = Mock()
    model.chat_json.side_effect = _check_candidates
    state_path = get_relationships_path(config)
    with patch("scripts.related_notes.get_llm", return_value=model):
        generate_related_notes(config, dry_run=True)
        assert not state_path.exists()
        generate_related_notes(config)
        snapshot = state_path.read_bytes()
        generate_related_notes(config)
    assert model.chat_json.call_count == 2
    assert state_path.read_bytes() == snapshot
    decisions = json.loads(snapshot)["pairs"]
    assert len(decisions) == 3
    assert sum(record["reason"] is not None for record in decisions.values()) == 1

    target = target.rename(target.parents[1] / "moved.md")
    dashboard = tmp_path / "dashboard"
    dashboard.mkdir()
    with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(config, dashboard)) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()

        def page(section_id):
            route = section_href(section_id)
            with urlopen(f"http://127.0.0.1:{server.server_port}{route}", timeout=5) as response:
                return response.read().decode()

        try:
            first_page = page(first)
            assert f'href="{section_href(second)}"' in first_page
            assert f'href="{section_href(first)}"' in page(second)
            assert section_href(contrast) not in first_page
            assert "&lt;verified&gt;" in first_page
            assert "相关笔记" not in page(contrast)

            target.write_text(target.read_text().replace("Closed ATLAS-37.", "New project started."))
            assert "相关笔记" not in page(first)
            with patch("scripts.related_notes.get_llm", return_value=model):
                generate_related_notes(config)
                generate_related_notes(config)
            assert model.chat_json.call_count == 3
            assert all(record["reason"] is None for record in json.loads(state_path.read_bytes())["pairs"].values())
        finally:
            server.shutdown()
            worker.join(timeout=5)


def test_invalid_related_result_retries_and_next_analysis_can_recover(tmp_path):
    config = {"notes_vault_path": str(tmp_path)}
    _section(tmp_path, "2026-12-01.md", "Atlas repair register", "Started ATLAS-37.")
    _section(tmp_path, "2026-12-02.md", "Atlas tool inventory", "Closed ATLAS-37.")
    model = Mock()
    invalid = {"links": [{"pair": 2, "reason": "编号不存在"}]}
    model.chat_json.side_effect = [invalid, invalid]
    with patch("scripts.related_notes.get_llm", return_value=model):
        generate_related_notes(config)
        assert model.chat_json.call_count == 2
        assert not get_relationships_path(config).exists()
        model.chat_json.side_effect = _check_candidates
        generate_related_notes(config)
    assert model.chat_json.call_count == 3
    assert get_relationships_path(config).is_file()
