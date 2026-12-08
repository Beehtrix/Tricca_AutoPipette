"""Tests for ``scripts/export_schemas.py``: the JSON Schemas an editor uses
to check hand-edited config files (VS Code over Remote-SSH on a rig).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import export_schemas
import pytest
from jsonschema import Draft202012Validator

CONFIG = Path(__file__).resolve().parents[2] / "config"

# Config folder -> the schema its files are checked against.
CATEGORIES = {
    "gantry": "gantry.schema.json",
    "pipettes": "pipette.schema.json",
    "liquids": "liquid.schema.json",
    "locations": "locations.schema.json",
    "system": "system.schema.json",
}


@pytest.fixture(scope="module")
def schemas() -> dict[str, dict[str, Any]]:
    return export_schemas.build()


def _errors(schema: dict[str, Any], data: Any) -> list[str]:
    validator: Any = Draft202012Validator(schema)
    return [str(e.message) for e in validator.iter_errors(data)]


def test_every_schema_is_valid_draft_2020_12(schemas: dict[str, Any]) -> None:
    for schema in schemas.values():
        Draft202012Validator.check_schema(schema)


@pytest.mark.parametrize(
    "path",
    [p for category in CATEGORIES for p in sorted((CONFIG / category).glob("*.json"))],
    ids=lambda p: f"{p.parent.name}/{p.name}",
)
def test_every_shipped_config_file_validates(
    schemas: dict[str, Any], path: Path
) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))

    assert _errors(schemas[CATEGORIES[path.parent.name]], data) == []


@pytest.mark.parametrize(
    ("schema", "file"),
    [
        ("gantry.schema.json", "gantry/default_gantry.json"),
        ("pipette.schema.json", "pipettes/p100_vertical.json"),
        ("liquid.schema.json", "liquids/water.json"),
        ("system.schema.json", "system/default_system.json"),
    ],
)
def test_a_misspelt_key_is_flagged(
    schemas: dict[str, Any], schema: str, file: str
) -> None:
    # set_config refuses unknown keys in these categories; pydantic would
    # silently ignore one in a hand-edited file.
    data = json.loads((CONFIG / file).read_text(encoding="utf-8"))
    data["speed_xyy"] = 1

    assert any("speed_xyy" in e for e in _errors(schemas[schema], data))


def test_a_misspelt_nested_pipette_key_is_flagged(schemas: dict[str, Any]) -> None:
    data = json.loads((CONFIG / "pipettes/p100_vertical.json").read_text())
    data["syringe"]["speed_aspirat"] = 1

    assert any(
        "speed_aspirat" in e for e in _errors(schemas["pipette.schema.json"], data)
    )


def test_a_pipette_may_set_a_location_suffix(schemas: dict[str, Any]) -> None:
    data = json.loads((CONFIG / "pipettes/p100_vertical.json").read_text())
    data["location_suffix"] = "_p1000"

    assert _errors(schemas["pipette.schema.json"], data) == []
    data["location_suffix"] = 1000
    assert _errors(schemas["pipette.schema.json"], data)


PARTIAL_SYSTEMS: list[dict[str, Any]] = [
    {"extends": "default_system.json"},
    {"extends": "default_system.json", "locations": "deck.json"},
    {"pipette": "p100_vertical", "gantry": "fast", "liquids": "tyson_water"},
    {"gantry": {"speed_xy": 3000}, "liquids": {"water": {"speed_aspirate": 5}}},
    {"locations": ["deck.json", {"plates": []}]},
]


@pytest.mark.parametrize("data", PARTIAL_SYSTEMS)
def test_system_files_may_be_partial_and_name_other_files(
    schemas: dict[str, Any], data: dict[str, Any]
) -> None:
    assert _errors(schemas["system.schema.json"], data) == []


def test_a_drawer_must_open_left_or_right(schemas: dict[str, Any]) -> None:
    data = {"drawers": {"plate1": {"stops": {"load": 0}, "opens": "up"}}}

    assert _errors(schemas["locations.schema.json"], data)


def test_main_writes_the_five_files(tmp_path: Path) -> None:
    assert export_schemas.main([str(tmp_path)]) == 0

    written = sorted(p.name for p in tmp_path.iterdir())
    assert written == sorted(CATEGORIES.values())
    for path in tmp_path.iterdir():
        assert json.loads(path.read_text())["$schema"].endswith("2020-12/schema")
