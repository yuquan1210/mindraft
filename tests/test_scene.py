import json
from unittest.mock import Mock

import pytest

from scripts import scene, utils
from scripts.memory_state import create_initial_memory


def behavior(activity="writing", script=None, description="在书桌前整理思路。"):
    return {
        "activity": activity,
        "emote": "none",
        "description": description,
        "bubble": "慢慢来。",
        "script": script if script is not None else [
            {"action": "walk_to", "station_id": "at_desk"},
            {"action": "interact", "prop_id": "prop-desk", "interaction": "write", "seconds": 2},
        ],
    }


@pytest.fixture
def world(tmp_path, monkeypatch):
    dashboard = tmp_path / "dashboard"
    dashboard.mkdir()
    for directory in ("assets", "fixtures", "world"):
        (dashboard / directory).symlink_to(scene.DASHBOARD_DIR / directory, target_is_directory=True)
    monkeypatch.setattr(scene, "DASHBOARD_DIR", dashboard)
    monkeypatch.setattr(utils, "PROJECT_ROOT", tmp_path)
    config = {"notes_vault_path": str(tmp_path / "vault")}
    director = Mock()
    director.chat_json.return_value = behavior()
    factory = Mock(return_value=director)
    monkeypatch.setattr(scene, "get_llm", factory)
    return config, utils.get_scene_state_path(config), dashboard / "data" / "scene.json", director, factory


def memory_for(domain="work", field="current_focus", value="近期在整理项目中的草稿。"):
    memory = create_initial_memory()
    memory["active_memory"].setdefault(domain, {})[field] = value
    return memory


@pytest.mark.parametrize("memory,result", [
    (memory_for(), behavior()),
    (memory_for("wellbeing", "recovery_activities", ["午饭后喝茶休息。"]), behavior(
        "resting", [
            {"action": "walk_to", "station_id": "at_tea"},
            {"action": "interact", "prop_id": "prop-tea", "interaction": "sip", "seconds": 2},
        ], "喝口茶，歇一会儿。")),
    (memory_for("_condensed", "growth", "习惯停下来反思学到的内容。"), {
        **behavior("reflecting", [{"action": "wait", "seconds": 1}, {"action": "emote"}], "静静地回想。"),
        "emote": "bubble",
    }),
])
def test_director_generates_only_behavior(world, memory, result):
    config, state_path, export, director, _ = world
    director.chat_json.return_value = result
    memory["history_archive"] = [{"snapshot": "历史快照"}]
    scene.generate_scene(config, memory)

    state = scene._read_json(state_path)
    projection = scene._read_json(export)
    fixture = scene._read_json(scene.DASHBOARD_DIR / "fixtures" / "studio-scene.json")
    assert projection == {**fixture, **{key: result[key] for key in ("script", "bubble", "description")}}
    assert state["scene"] == projection
    assert state["revision"] == 1
    assert state["evolution_log"][0]["changes"] == result
    prompt = json.loads(director.chat_json.call_args.kwargs["user"])
    assert set(prompt) == {"active_memory", "catalog", "current_behavior"}
    assert prompt["active_memory"] == memory["active_memory"]
    assert prompt["current_behavior"] is None
    assert ".png" not in json.dumps(prompt["catalog"])


def test_cache_repairs_projection_and_records_only_actual_changes(world):
    config, state_path, export, director, _ = world
    memory = memory_for()
    scene.generate_scene(config, memory)
    original = scene._read_json(state_path)

    export.unlink()
    memory["meta"]["version"] += 1
    scene.generate_scene(config, memory)
    assert scene._read_json(export) == original["scene"]
    utils.safe_write_json(export, {**original["scene"], "schema_version": True})
    scene.generate_scene(config, memory)
    assert type(scene._read_json(export)["schema_version"]) is int
    director.chat_json.assert_called_once()

    memory["active_memory"]["work"]["current_focus"] = "已完成初稿，开始整理反馈。"
    director.chat_json.return_value = behavior(description="写下刚收到的反馈。")
    scene.generate_scene(config, memory)
    second = scene._read_json(state_path)
    assert director.chat_json.call_count == 2
    assert json.loads(director.chat_json.call_args.kwargs["user"])["current_behavior"] == behavior()
    assert second["input_hash"] != original["input_hash"]
    assert second["evolution_log"][0] == original["evolution_log"][0]
    assert second["evolution_log"][1]["changes"] == {"description": "写下刚收到的反馈。"}
    assert second["revision"] == 2

    memory["active_memory"]["work"]["current_focus"] += "同一主题仍在延续。"
    scene.generate_scene(config, memory)
    third = scene._read_json(state_path)
    assert third == {**second, "input_hash": third["input_hash"]}
    assert third["input_hash"] != second["input_hash"]
    scene.generate_scene(config, memory)
    assert director.chat_json.call_count == 3


@pytest.mark.parametrize("invalid", [
    {**behavior(), "room": {}},
    behavior(description="\ufeff"),
    behavior(description="\ud800"),
    behavior(script=[{"action": "walk_to", "station_id": "outside"}]),
    behavior(script=[{"action": "teleport"}]),
    behavior(script=[{"action": "interact", "prop_id": "prop-desk", "interaction": "write", "seconds": 2}]),
    behavior(script=[{"action": "walk_to", "station_id": "at_desk"},
                     {"action": "interact", "prop_id": "unknown", "interaction": "write", "seconds": 2}]),
    behavior(script=[{"action": "walk_to", "station_id": "at_desk"},
                     {"action": "interact", "prop_id": "prop-desk", "interaction": "sip", "seconds": 2}]),
    behavior(script=[{"action": "walk_to", "station_id": "at_desk"}]
             + [{"action": "wait", "seconds": 9.5}] * 6),
])
def test_invalid_director_retries_and_keeps_prior_scene(world, invalid):
    config, state_path, export, director, _ = world
    scene.generate_scene(config, memory_for())
    before = state_path.read_bytes(), export.read_bytes()
    director.chat_json.reset_mock(return_value=True)
    director.chat_json.return_value = invalid
    changed = memory_for(value="今天结束得更早，留出休息时间。")
    scene.generate_scene(config, changed)
    assert director.chat_json.call_count == 2
    assert before == (state_path.read_bytes(), export.read_bytes())

    director.chat_json.side_effect = [invalid, behavior(description="写两行就休息。")]
    scene.generate_scene(config, changed)
    assert director.chat_json.call_count == 4
    assert scene._read_json(export)["description"] == "写两行就休息。"


def test_disconnected_fixed_room_is_rejected_before_call(world):
    fixture = scene._read_json(scene.DASHBOARD_DIR / "fixtures" / "studio-scene.json")
    manifest = scene._read_json(scene.DASHBOARD_DIR / "assets" / "assets_manifest.json")
    fixture["room"]["grid"][3:11] = ["#.......#......#"] * 8
    with pytest.raises(ValueError, match="不可达"):
        scene._scene_catalog(fixture, manifest, scene.DASHBOARD_DIR / "assets")


def test_empty_disabled_first_failure_and_dry_run(world):
    config, state_path, export, director, factory = world
    scene.generate_scene(config, create_initial_memory())
    scene.generate_scene(config, memory_for(value="    "))
    scene.generate_scene({**config, "pixel_world": {"enabled": False}}, memory_for())
    factory.assert_not_called()
    director.chat_json.side_effect = ValueError("unavailable")
    scene.generate_scene(config, memory_for())
    assert director.chat_json.call_count == 2
    assert not state_path.exists() and not export.exists()

    director.chat_json.side_effect = None
    scene.generate_scene(config, memory_for(), dry_run=True)
    assert director.chat_json.call_count == 3
    assert not state_path.exists() and not export.exists()


@pytest.mark.parametrize("problem", ["bad JSON", "wrong type", "wrong manifest", "bad revision"])
def test_corrupt_or_incompatible_state_is_retained(world, problem, caplog):
    config, state_path, export, _, factory = world
    scene.generate_scene(config, memory_for())
    state = scene._read_json(state_path)
    if problem == "bad JSON":
        state_path.write_text("{", encoding="utf-8")
    elif problem == "wrong type":
        utils.safe_write_json(state_path, [])
    elif problem == "wrong manifest":
        state["scene"]["manifest_version"] = "9.0.0"
        utils.safe_write_json(state_path, state)
    else:
        state["revision"] += 1
        utils.safe_write_json(state_path, state)
    before = state_path.read_bytes(), export.read_bytes()

    factory.reset_mock()
    scene.generate_scene(config, memory_for())
    factory.assert_not_called()
    assert before == (state_path.read_bytes(), export.read_bytes())
    assert "已保留原文件" in caplog.text


@pytest.mark.parametrize("failed_target", ["state", "export"])
def test_interrupted_write_recovers_on_next_analysis(world, monkeypatch, failed_target):
    config, state_path, export, director, _ = world
    scene.generate_scene(config, memory_for())
    old_state, old_export = state_path.read_bytes(), export.read_bytes()
    target = state_path if failed_target == "state" else export

    def write(path, data):
        if path == target:
            raise OSError("disk full")
        utils.safe_write_json(path, data)

    director.chat_json.return_value = behavior(description="再写几行。")
    changed = memory_for(value="继续写作。")
    with monkeypatch.context() as patch:
        patch.setattr(scene, "safe_write_json", write)
        scene.generate_scene(config, changed)
    assert export.read_bytes() == old_export
    assert (state_path.read_bytes() == old_state) == (failed_target == "state")

    scene.generate_scene(config, changed)
    assert scene._read_json(export) == scene._read_json(state_path)["scene"]
    assert scene._read_json(state_path)["revision"] == 2
    assert director.chat_json.call_count == (3 if failed_target == "state" else 2)


def test_rebuild_clears_scene_and_preserves_raw_notes(world):
    config, state_path, export, _, _ = world
    raw = state_path.parents[1] / "raw_notes" / "note.md"
    raw.parent.mkdir(parents=True)
    raw.write_text("原始笔记", encoding="utf-8")
    scene.generate_scene(config, memory_for())
    removed = utils.reset_analysis_state(config)
    assert set(removed) == {str(state_path), str(export)}
    assert raw.read_text(encoding="utf-8") == "原始笔记"
