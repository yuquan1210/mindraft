"""Check the public JSON contracts and the bundled PNG metadata."""
import json
import struct
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "dashboard"


def read_json(relative_path):
    return json.loads((ROOT / relative_path).read_text(encoding="utf-8"))


def source_documents():
    return {
        "scene": read_json("dashboard/fixtures/studio-scene.json"),
        "manifest": read_json("dashboard/assets/assets_manifest.json"),
    }


@pytest.fixture(scope="module")
def validators():
    result = {}
    for name, filename in (("scene", "scene-v1"), ("manifest", "assets-manifest-v1")):
        schema = read_json(f"dashboard/world/schema/{filename}.json")
        Draft202012Validator.check_schema(schema)
        result[name] = Draft202012Validator(schema)
    return result


def test_sample_documents_match_the_versioned_schemas(validators):
    for name, document in source_documents().items():
        validators[name].validate(document)


@pytest.mark.parametrize(
    "case", read_json("tests/world/invalid-fixtures.json"), ids=lambda case: case["name"]
)
def test_fixture_distinguishes_shape_errors_from_scene_semantics(validators, case):
    name = case["document"]
    document = source_documents()[name]
    owner = document
    for key in case["path"][:-1]:
        owner = owner[key]
    owner[case["path"][-1]] = case["value"]
    assert validators[name].is_valid(document) == case["schema_valid"]


def test_bundled_images_match_the_manifest():
    manifest = source_documents()["manifest"]
    scale = manifest.get("sprite_scale", 1)
    sprites = [*manifest["rooms"].values(), *manifest["props"].values()]
    for character in manifest["characters"].values():
        sprites.append({
            "src": character["src"],
            "width": character["frame_width"] * character["frames"],
            "height": character["frame_height"],
        })
    for sprite in sprites:
        data = (DASHBOARD / "assets" / sprite["src"]).read_bytes()
        assert data[:16] == b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
        assert struct.unpack(">II", data[16:24]) == (sprite["width"] * scale, sprite["height"] * scale)
