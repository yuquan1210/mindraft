"""Generate and publish a validated pixel-world scene under the CLI process lock."""
import hashlib
import json
import logging
import math
from datetime import datetime, timezone

from jsonschema import validate
from jsonschema.exceptions import SchemaError, ValidationError

from scripts.llm_calls import call_with_retry
from scripts.llm_factory import get_llm
from scripts.memory import observations
from scripts.prompts import SCENE_DIRECTOR_ROLE
from scripts.schemas import scene_director_schema
from scripts.skill_loader import build_system_prompt
from scripts.utils import PROJECT_ROOT, get_scene_state_path, pixel_world_enabled, safe_write_json

logger = logging.getLogger("mindraft")

DASHBOARD_DIR = PROJECT_ROOT / "dashboard"
DIRECTOR_RULES_VERSION = 3
SCENE_STATE_VERSION = 1
SCENE_BEHAVIOR_FIELDS = ("description", "bubble", "script")

# Keep the playback timing in sync with dashboard/world/scene.mjs.
WALK_SECONDS_PER_TILE = 0.27
EMOTE_SECONDS = 1.8
MAX_LOOP_SECONDS = 60


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except RecursionError as exc:
        raise ValueError("JSON 嵌套层级过深") from exc


def _distances(start, open_tiles):
    """Shortest walks on the four-neighbor grid, with the renderer's neighbor order."""
    distances = {start: 0}
    queue = [start]
    for x, y in queue:
        for tile in ((x, y - 1), (x + 1, y), (x, y + 1), (x - 1, y)):
            if tile in open_tiles and tile not in distances:
                distances[tile] = distances[x, y] + 1
                queue.append(tile)
    return distances


def _fits_slot(asset, slot, tile_size):
    if asset["slot_type"] != slot["type"] or asset["width"] > slot["width"] * tile_size:
        return False
    if "anchor" in slot:
        x, y = slot["anchor"]
        left = x - (asset["width"] + 1) // 2
        return left >= 0 and left + asset["width"] <= 16 * tile_size and asset["height"] <= y
    return True


def _slot_tiles(slot):
    x, y, width, height = (slot[key] for key in ("x", "y", "width", "height"))
    return {(i, j) for i in range(x, x + width) for j in range(y, y + height)}


def _mount_slot(mount):
    return {"x": 0, "y": 0, "width": 1, "height": 1, **mount}


def _floor_placement(size, room, free, open_tiles, stations, start):
    width, depth = size
    room_width, room_height = len(room["grid"][0]), len(room["grid"])
    station_tiles = set(stations.values())
    # Start at the edges so the middle of the room stays available for circulation.
    for x, y in sorted(free, key=lambda p: (
        min(p[0], room_width - p[0] - width, p[1], room_height - p[1] - depth), p[1], p[0]
    )):
        slot_id = f"floor-{x}-{y}"
        station_id = f"at-{slot_id}"
        if slot_id in room["slots"] or station_id in stations:
            continue
        station = (x + (width - 1) // 2, y + depth)
        slot = {"x": x, "y": y, "width": width, "height": depth,
                "type": "surface", "station_id": station_id}
        tiles = _slot_tiles(slot)
        if not tiles <= free or station not in free:
            continue
        reachable = _distances(stations[start], open_tiles - tiles)
        if (station_tiles | {station}) <= reachable.keys():
            return {"slot_id": slot_id, "placement": {"slot": slot, "station": list(station)}}
    return None


def _placement_candidates(room, manifest, mounts, props, available_props, floor_options, assets_dir):
    free, open_tiles, stations, start = floor_options
    existing = {}
    for slot_id, entry in available_props.items():
        for asset_id in entry["assets"]:
            existing.setdefault(asset_id, slot_id)
    candidates = {}
    by_size = {}
    placed_assets = {prop["asset_id"] for prop in props.values()}
    for asset_id, asset in manifest["props"].items():
        if asset_id in placed_assets or not (assets_dir / asset["src"]).is_file():
            continue
        location = None
        if asset_id in existing:
            location = {"slot_id": existing[asset_id]}
        elif asset["slot_type"] in {"tabletop", "wall"}:
            for slot_id, mount in mounts.items():
                slot = _mount_slot(mount)
                if (slot_id not in room["slots"] and mount["station_id"] in stations
                        and ("host" not in mount
                             or props.get(mount["host"], {}).get("station_id") == mount["station_id"])
                        and _fits_slot(asset, slot, manifest["tile_size"])):
                    location = {"slot_id": slot_id, "placement": {"slot": slot}}
                    break
        elif "footprint" in asset:
            size = tuple(asset["footprint"])
            if size not in by_size:
                by_size[size] = _floor_placement(size, room, free, open_tiles, stations, start)
            location = by_size[size]
            if location and not _fits_slot(asset, location["placement"]["slot"], manifest["tile_size"]):
                location = None
        if location:
            candidates[asset_id] = location
    return candidates


def _scene_catalog(scene, manifest, assets_dir):
    """Validate the fixed room and derive the director's allowlist and walking distances."""
    if scene["manifest_version"] != manifest["version"]:
        raise ValueError("场景素材版本不兼容，请恢复兼容的素材清单或显式迁移")

    room = scene["room"]
    room_asset = manifest["rooms"][room["asset_id"]]
    mounts = room_asset.get("mounts", {})
    character = scene["character"]
    character_asset = manifest["characters"][character["asset_id"]]
    for asset in manifest["characters"].values():
        if any(frame >= asset["frames"] for frames in asset["animations"].values() for frame in frames):
            raise ValueError("素材清单中的角色动画引用了无效帧")

    floor = {(x, y) for y, row in enumerate(room["grid"]) for x, tile in enumerate(row) if tile == "."}
    stations = {station: tuple(point) for station, point in room["stations"].items()}
    start = character["start"]
    reserved = set()
    footprints = {}
    for slot_id, slot in room["slots"].items():
        if slot["type"] in {"wall", "tabletop"}:
            if slot_id not in mounts or slot != _mount_slot(mounts[slot_id]) or slot["station_id"] not in stations:
                raise ValueError(f"场景装饰锚点无效：{slot_id}")
            footprints[slot_id] = set()
            continue
        if "anchor" in slot or "host" in slot:
            raise ValueError(f"场景地面槽位必须使用网格坐标：{slot_id}")
        x, y, width, height = (slot[key] for key in ("x", "y", "width", "height"))
        tiles = _slot_tiles(slot)
        sx, sy = stations[slot["station_id"]]
        if not tiles <= floor or tiles & reserved or sy != y + height or not x <= sx < x + width:
            raise ValueError(f"场景槽位或交互站点无效：{slot_id}")
        footprints[slot_id] = tiles
        reserved.update(tiles)
    if not set(stations.values()) <= floor - reserved:
        raise ValueError("场景站点位于障碍格或槽位内")

    open_tiles = floor.copy()
    occupied = set()
    props = {}
    assets = [room_asset, character_asset]
    for prop in scene["props"]:
        prop_id, slot_id = prop["id"], prop["slot_id"]
        slot, asset = room["slots"][slot_id], manifest["props"][prop["asset_id"]]
        if prop_id in props or slot_id in occupied or not _fits_slot(asset, slot, manifest["tile_size"]):
            raise ValueError(f"场景物件与槽位不兼容：{prop_id}")
        occupied.add(slot_id)
        open_tiles.difference_update(footprints[slot_id])
        assets.append(asset)
        props[prop_id] = {"slot_id": slot_id, "asset_id": prop["asset_id"],
                          "station_id": slot["station_id"], "interactions": asset["interactions"]}
        if slot_id.startswith("floor-") and asset.get("footprint") != [slot["width"], slot["height"]]:
            raise ValueError(f"场景物件占地与槽位不符：{prop_id}")
    for slot_id in occupied:
        slot = room["slots"][slot_id]
        if "host" in slot:
            host = props.get(slot["host"])
            if (not host or host["station_id"] != slot["station_id"]
                    or not footprints[host["slot_id"]]):
                raise ValueError(f"场景桌面缺少承托物件：{slot_id}")
    for asset in assets:
        if not (assets_dir / asset["src"]).is_file():
            raise ValueError(f"缺少场景素材：{asset['src']}")

    distances = {station: _distances(point, open_tiles) for station, point in stations.items()}
    station_tiles = set(stations.values())
    if not station_tiles <= distances[start].keys():
        raise ValueError("场景存在从起点不可达的站点")
    walks = {source: {target: tiles[point] for target, point in stations.items()}
             for source, tiles in distances.items()}

    available_props = {}
    for slot_id, slot in room["slots"].items():
        prop_id = f"prop-{slot_id}"
        if slot_id in occupied or len(prop_id) > 60 or prop_id in props:
            continue
        choices = {
            asset_id: asset["interactions"] for asset_id, asset in manifest["props"].items()
            if (_fits_slot(asset, slot, manifest["tile_size"])
                and asset.get("footprint", [1, 1])[1] <= slot["height"]
                and (assets_dir / asset["src"]).is_file())
        }
        if choices and station_tiles <= _distances(
            stations[start], open_tiles - footprints[slot_id]
        ).keys():
            available_props[slot_id] = {
                "prop_id": prop_id, "station_id": slot["station_id"], "assets": choices,
            }
    options = floor - reserved - station_tiles, open_tiles, stations, start
    locations = _placement_candidates(room, manifest, mounts, props, available_props, options, assets_dir)
    recommendations = {}
    for asset_id, location in locations.items():
        slot_id = location["slot_id"]
        slot = location["placement"]["slot"] if "placement" in location else room["slots"][slot_id]
        recommendations[asset_id] = {
            "prop_id": f"prop-{slot_id}", "station_id": slot["station_id"],
            "interactions": manifest["props"][asset_id]["interactions"],
        }
    return {
        "start_station": start, "station_ids": list(stations), "props": props,
        "available_props": available_props,
        "candidate_props": recommendations, "_locations": locations,
    }, walks


def _with_added_prop(scene, addition):
    slot_id = addition["slot_id"]
    prop_id = f"prop-{slot_id}"
    room = scene["room"]
    if "placement" in addition:
        placement = addition["placement"]
        slot = placement["slot"]
        if slot_id in room["slots"]:
            raise ValueError(f"场景放置位置已存在：{slot_id}")
        stations = room["stations"]
        station_id = slot["station_id"]
        if "station" in placement:
            if station_id in stations:
                raise ValueError(f"场景站点已存在：{station_id}")
            stations = {**stations, station_id: placement["station"]}
        room = {**room, "slots": {**room["slots"], slot_id: slot}, "stations": stations}
    if (slot_id not in room["slots"] or len(prop_id) > 60
            or any(prop["slot_id"] == slot_id or prop["id"] == prop_id for prop in scene["props"])):
        raise ValueError(f"无法在槽位新增场景物件：{slot_id}")
    prop = {"id": prop_id, "slot_id": slot_id, "asset_id": addition["asset_id"]}
    return {**scene, "room": room, "props": [*scene["props"], prop]}


def _resolve_addition(addition, catalog):
    asset_id = addition["asset_id"]
    if "slot_id" in addition:
        slot = catalog["available_props"].get(addition["slot_id"])
        if slot and asset_id in slot["assets"]:
            return addition
        raise ValueError("新增物件必须使用空闲槽位中的可用素材")
    if asset_id not in catalog["_locations"]:
        raise ValueError("新增物件必须选择可摆放的候选素材")
    return {"asset_id": asset_id, **catalog["_locations"][asset_id]}


def _validate_script(script, catalog, walks):
    start = station = catalog["start_station"]
    duration = 0.0
    for step in script:
        action = step["action"]
        if action == "walk_to":
            target = step["station_id"]
            if target not in walks[station]:
                raise ValueError(f"剧本站点未知或不可达：{target}")
            duration += walks[station][target] * WALK_SECONDS_PER_TILE
            station = target
        elif action == "emote":
            duration += EMOTE_SECONDS
        else:
            if action == "interact":
                prop = catalog["props"].get(step["prop_id"])
                if (not prop or prop["station_id"] != station
                        or step["interaction"] not in prop["interactions"]):
                    raise ValueError("剧本交互必须使用已有物件支持的动作，并在对应站点执行")
            if not math.isfinite(step["seconds"]):
                raise ValueError("剧本的停留时长必须为有限数值")
            duration += step["seconds"]
    duration += walks[station][start] * WALK_SECONDS_PER_TILE
    if not 0 < duration <= MAX_LOOP_SECONDS:
        raise ValueError("剧本含回程的播放时长必须大于 0 秒且不超过 60 秒")


def _validate_behavior(behavior, catalog, walks):
    for field in ("description", "bubble"):
        text = behavior[field]
        text.encode("utf-8")
        if not any(not char.isspace() and char != "\ufeff" for char in text):
            raise ValueError(f"场景文本为空：{field}")
    script = behavior["script"]
    if (behavior["emote"] == "bubble") != any(step["action"] == "emote" for step in script):
        raise ValueError("emote 字段与剧本气泡动作不一致")
    _validate_script(script, catalog, walks)


def _behavior(state):
    return {
        "activity": state["activity"],
        "emote": state["emote"],
        **{field: state["scene"][field] for field in SCENE_BEHAVIOR_FIELDS},
    }


def _load_state(path, fixture, scene_schema, director_schema):
    try:
        state = _read_json(path)
    except FileNotFoundError:
        if path.is_symlink():
            raise
        return None

    properties = director_schema["properties"]
    revision = {"type": "integer", "minimum": 1}
    input_hash = {"type": "string", "minLength": 64, "maxLength": 64, "pattern": "^[a-f0-9]+$"}
    generated_at = {"type": "string", "format": "date-time"}
    common = {"revision": revision, "input_hash": input_hash, "generated_at": generated_at}
    addition = properties["add_prop"]
    recorded_addition = {**addition, "required": ["asset_id", "slot_id"], "properties": {
        **addition["properties"], "placement": {"$ref": "#/$defs/placement"},
    }}
    entry = {**common, "changes": {"type": "object", "minProperties": 1,
                                   "additionalProperties": False, "properties": {
                                       **properties, "add_prop": recorded_addition,
                                   }}}
    fields = {
        **common,
        "schema_version": {"const": SCENE_STATE_VERSION},
        "activity": properties["activity"],
        "emote": properties["emote"],
        "scene": {"$ref": "#/$defs/scene"},
        "evolution_log": {"type": "array", "minItems": 1, "items": {
            "type": "object", "additionalProperties": False, "required": list(entry), "properties": entry,
        }},
    }
    validate(state, {
        "$schema": scene_schema["$schema"],
        "$defs": {**scene_schema["$defs"], "scene": scene_schema},
        "type": "object", "additionalProperties": False, "required": list(fields), "properties": fields,
    })
    scene = state["scene"]
    if scene["manifest_version"] != fixture["manifest_version"]:
        raise ValueError("场景状态的素材版本不兼容，请恢复兼容素材或显式迁移")
    if any(scene[field] != fixture[field] for field in ("schema_version", "character")):
        raise ValueError("场景状态与基础房间或角色不符")
    log = state["evolution_log"]
    recorded_scene = fixture
    recorded = {}
    for index, entry in enumerate(log, start=1):
        datetime.fromisoformat(entry["generated_at"])
        if entry["revision"] != index:
            raise ValueError("场景演化记录的修订号不连续")
        changes = entry["changes"]
        if "add_prop" in changes:
            recorded_scene = _with_added_prop(recorded_scene, changes["add_prop"])
        recorded.update((field, value) for field, value in changes.items() if field != "add_prop")
    behavior = _behavior(state)
    if (len(log) != state["revision"] or log[-1]["generated_at"] != state["generated_at"]
            or recorded != behavior or any(recorded_scene[field] != scene[field] for field in ("room", "props"))):
        raise ValueError("场景状态与演化记录不一致")
    return state


def _publish_scene(export_path, scene):
    try:
        existing = _read_json(export_path)
    except (FileNotFoundError, ValueError):
        existing = None
    if json.dumps(existing, sort_keys=True) != json.dumps(scene, sort_keys=True):
        safe_write_json(export_path, scene)


def _has_observations(active):
    return (any(value.strip() for _, _, value in observations(active))
            or any(value.strip() for value in active.get("_condensed", {}).values()))


def generate_scene(config, memory, *, dry_run=False):
    """Run independently of the summaries cache and keep the last successful scene on failure."""
    if not pixel_world_enabled(config):
        return

    state_path = get_scene_state_path(config)
    export_path = DASHBOARD_DIR / "data" / "scene.json"
    try:
        assets_dir = DASHBOARD_DIR / "assets"
        schema_dir = DASHBOARD_DIR / "world" / "schema"
        scene_schema = _read_json(schema_dir / "scene-v1.json")
        director_schema = scene_director_schema(scene_schema)
        fixture = _read_json(DASHBOARD_DIR / "fixtures" / "studio-scene.json")
        manifest = _read_json(assets_dir / "assets_manifest.json")
        validate(fixture, scene_schema)
        validate(manifest, _read_json(schema_dir / "assets-manifest-v1.json"))
        catalog, walks = _scene_catalog(fixture, manifest, assets_dir)
        _validate_script(fixture["script"], catalog, walks)
    except (OSError, ValueError, KeyError, TypeError, SchemaError, ValidationError) as exc:
        logger.error("无法校验像素世界的基础场景或素材：%s", exc)
        return

    try:
        state = _load_state(state_path, fixture, scene_schema, director_schema)
        if state:
            catalog, walks = _scene_catalog(state["scene"], manifest, assets_dir)
            _validate_behavior(_behavior(state), catalog, walks)
    except (OSError, ValueError, KeyError, TypeError, SchemaError, ValidationError) as exc:
        logger.error("无法读取场景状态 %s，已保留原文件：%s", state_path, exc)
        return

    try:
        if state and not dry_run:
            _publish_scene(export_path, state["scene"])
        active = memory.get("active_memory", {})
        if not _has_observations(active):
            return

        system = build_system_prompt("scene_director", SCENE_DIRECTOR_ROLE, config)
        key = [active, manifest["version"], fixture["schema_version"], DIRECTOR_RULES_VERSION, system]
        input_hash = hashlib.sha256(json.dumps(key, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        if not dry_run and state and state["input_hash"] == input_hash:
            return

        current = _behavior(state) if state else None
        current_scene = state["scene"] if state else fixture
        public_catalog = {key: catalog[key] for key in ("start_station", "station_ids", "props", "candidate_props")}
        context = {"active_memory": active, "catalog": public_catalog, "current_behavior": current}

        def validate_result(result):
            if "add_prop" not in result:
                _validate_behavior(result, catalog, walks)
                return
            addition = _resolve_addition(result["add_prop"], catalog)
            next_scene = _with_added_prop(current_scene, addition)
            next_catalog, next_walks = _scene_catalog(next_scene, manifest, assets_dir)
            _validate_behavior(result, next_catalog, next_walks)

        result = call_with_retry(
            get_llm(config), system, json.dumps(context, ensure_ascii=False), director_schema,
            validate_result=validate_result,
        )
        if dry_run:
            logger.info("[DRY-RUN] 场景导演通过校验：%s，%d 步，新增物件 %d 件",
                        result["activity"], len(result["script"]), int("add_prop" in result))
            return

        changes = {field: value for field, value in result.items() if (current or {}).get(field) != value}
        if "add_prop" in changes:
            changes["add_prop"] = _resolve_addition(changes["add_prop"], catalog)
        if changes:
            revision = state["revision"] + 1 if state else 1
            generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            log = state["evolution_log"] if state else []
            scene = {**current_scene, **{field: result[field] for field in SCENE_BEHAVIOR_FIELDS}}
            if "add_prop" in changes:
                scene = _with_added_prop(scene, changes["add_prop"])
            candidate = {
                "schema_version": SCENE_STATE_VERSION, "revision": revision, "input_hash": input_hash,
                "generated_at": generated_at, "activity": result["activity"], "emote": result["emote"],
                "scene": scene, "evolution_log": [*log, {
                    "revision": revision, "input_hash": input_hash, "generated_at": generated_at, "changes": changes,
                }],
            }
        else:
            candidate = {**state, "input_hash": input_hash}
        safe_write_json(state_path, candidate)
        _publish_scene(export_path, candidate["scene"])
        logger.info("像素世界场景已验证，当前修订 %s", candidate["revision"])
    except Exception as exc:
        logger.error("像素世界更新失败，下次分析会重试或修复导出：%s", exc)
