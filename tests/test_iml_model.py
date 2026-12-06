"""Тесты моделей и проверки словаря ИМ (этап 18, G18-01, G18-02).

Проверяется контракт определения: пример TRD 16.10.2, вложенные
``transform``/``dynamics``, схема ``iml-1.0`` и правила словаря — ключи,
ссылки на профиль и мир, циклы ``derived``. Ошибка обязана называть ключ
записи и поле, иначе окно не подсветит ячейку.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from simorph.core.factory import build_world
from simorph.core.iml import (
    IML_SCHEMA_FILE,
    ImlDefinition,
    ImlEntry,
    ImlProfileLink,
    ImlTransform,
    ImlWorldLink,
    check_definition,
    iml_id_for,
    parse_iml_payload,
    validate_iml_payload,
)
from simorph.core.iml.schema import build_iml_schema, iml_schema_path
from simorph.core.issues import IssueCode, Severity
from simorph.core.models.profile import (
    CustomerSection,
    ProfileParameter,
    ProfileSection,
    TerritorySection,
)
from simorph.core.schema_version import CURRENT_VERSION

ROOT = Path(__file__).resolve().parents[1]

#: Копии схем, которые обязаны совпадать с пакетом.
PUBLISHED_DIRS = (ROOT / "src" / "simorph" / "schemas", ROOT / "schemas", ROOT / "docs" / "schemas")

#: Территория демо-мира: сцена с зоной Z-01.
TERRITORY = "T-01"


def trd_example() -> dict[str, object]:
    """Определение из TRD 16.10.2 — эталон контракта."""
    return {
        "schema_version": "1.0",
        "iml_id": "IML-T-01-7f3a",
        "territory_id": TERRITORY,
        "source_profile_hash": "sha256:" + "a" * 64,
        "entries": [
            {
                "key": "zone.count",
                "profile": {"parameter_id": "П-12", "projection": "zone_count", "class": "C"},
                "world": {"object_id": "zone-*", "category": "zone", "asset": None},
                "rule": "one_to_many",
                "transform": {"op": "count", "params": {"min": 1, "max": 12}},
                "dynamics": None,
                "editable": True,
                "note": "число зон обслуживания",
            },
            {
                "key": "equipment.asset",
                "profile": {
                    "parameter_id": "П-40",
                    "projection": "equipment_class",
                    "class": "C",
                },
                "world": {
                    "object_id": "equipment-*",
                    "category": "equipment",
                    "asset": "resolve_asset",
                },
                "rule": "many_to_one",
                "transform": {"op": "asset_hint", "params": {}},
                "dynamics": None,
                "editable": True,
                "note": "класс оборудования подбирает ассет",
            },
            {
                "key": "weather.wind",
                "profile": {"parameter_id": "П-58", "projection": "wind_speed_mps", "class": "E"},
                "world": {"object_id": "weather", "category": None, "asset": None},
                "rule": "derived",
                "transform": {"op": "identity", "params": {}},
                "dynamics": {
                    "model": "weather.wind",
                    "state": ["speed_mps", "direction_deg"],
                    "update": "per_tick",
                },
                "editable": True,
                "note": "влияет на колебания и осадки",
            },
        ],
        "rules": [
            {
                "id": "R-01",
                "when": "rule == one_to_many",
                "then": "object_id = key + '-' + index",
                "order": "stable",
            }
        ],
        "extra": {},
    }


def profile_with(*parameters: ProfileParameter) -> ProfileSection:
    """Профиль с одной территорией и заданными параметрами."""
    return ProfileSection(
        schema_version=CURRENT_VERSION,
        customer=CustomerSection(display_name="АО «Тест»"),
        territories=[
            TerritorySection(
                territory_id=TERRITORY,
                display_name="Территория 1",
                parameters=list(parameters),
            )
        ],
    )


def parameter(identifier: str, projection: str, *, value: object = 4, klass: str = "C") -> Any:
    """Параметр профиля с проекцией."""
    return ProfileParameter.model_validate(
        {"id": identifier, "value": value, "class": klass, "projection": [projection]}
    )


def entry(
    key: str,
    *,
    rule: str = "derived",
    parameter_id: str | None = None,
    projection: str | None = None,
    object_id: str | None = None,
    category: str | None = None,
    params: dict[str, object] | None = None,
    op: str = "identity",
) -> ImlEntry:
    """Запись словаря для проверок."""
    return ImlEntry(
        key=key,
        profile=ImlProfileLink(parameter_id=parameter_id, projection=projection),
        world=ImlWorldLink(object_id=object_id, category=category),
        rule=rule,
        transform=ImlTransform(op=op, params=params or {}),
    )


def definition(*entries: ImlEntry) -> ImlDefinition:
    """Определение территории с заданными записями."""
    return ImlDefinition(
        schema_version="1.0",
        iml_id="IML-T-01-7f3a",
        territory_id=TERRITORY,
        entries=list(entries),
    )


# --- G18-01: схема ---------------------------------------------------------


@pytest.mark.unit
def test_trd_example_validates() -> None:
    assert validate_iml_payload(trd_example()) == []


@pytest.mark.unit
def test_trd_example_keeps_nested_transform_and_dynamics() -> None:
    document = parse_iml_payload(trd_example())
    territory = document.territory(TERRITORY)

    assert territory is not None
    wind = territory.entry("weather.wind")
    equipment = territory.entry("equipment.asset")
    assert wind is not None and equipment is not None
    assert wind.dynamics is not None
    assert wind.dynamics.model == "weather.wind"
    assert wind.dynamics.state == ["speed_mps", "direction_deg"]
    assert wind.dynamics.update == "per_tick"
    assert equipment.transform is not None
    assert equipment.transform.op == "asset_hint"
    assert equipment.rule == "many_to_one"
    assert equipment.world.asset == "resolve_asset"


@pytest.mark.unit
def test_unknown_field_outside_extra_is_rejected() -> None:
    payload = trd_example()
    payload["unexpected"] = 1

    issues = validate_iml_payload(payload)

    assert issues, "лишнее поле должно отклоняться"
    assert any(item.code is IssueCode.UNKNOWN_FIELD for item in issues)
    assert any("unexpected" in item.path for item in issues)
    assert all(item.severity is Severity.ERROR for item in issues)


@pytest.mark.unit
def test_unknown_field_inside_extra_is_allowed() -> None:
    payload = trd_example()
    payload["extra"] = {"comment": "поле заказчика"}

    assert validate_iml_payload(payload) == []


@pytest.mark.unit
def test_published_schema_matches_models() -> None:
    stored = json.loads(iml_schema_path().read_text(encoding="utf-8"))

    assert stored == build_iml_schema(), "схема iml-1.0 разошлась с моделями"


@pytest.mark.unit
def test_published_copies_are_identical() -> None:
    texts = {
        (directory / IML_SCHEMA_FILE).read_text(encoding="utf-8") for directory in PUBLISHED_DIRS
    }

    assert len(texts) == 1, "опубликованные копии схемы различаются"


@pytest.mark.unit
def test_schema_declares_id_and_closed_objects() -> None:
    schema = build_iml_schema()

    assert schema["$id"] == "https://simorph.local/schemas/iml-1.0.schema.json"
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    definitions = schema["$defs"]
    for name, item in definitions.items():
        assert item["additionalProperties"] is False, name


@pytest.mark.unit
def test_key_pattern_rejects_uppercase_and_dashes() -> None:
    for bad in ("Zone.Count", "zone-count", "1zone", ""):
        with pytest.raises(ValidationError):
            ImlEntry(key=bad, rule="derived")
    assert ImlEntry(key="zone.count_2", rule="derived").key == "zone.count_2"


@pytest.mark.unit
def test_entries_are_sorted_by_key() -> None:
    result = definition(entry("zone.count"), entry("equipment.asset"))

    assert result.keys == ["equipment.asset", "zone.count"]


@pytest.mark.unit
def test_iml_id_is_deterministic() -> None:
    first = iml_id_for(TERRITORY, "sha256:" + "b" * 64)
    second = iml_id_for(TERRITORY, "sha256:" + "b" * 64)

    assert first == second
    assert first.startswith(f"IML-{TERRITORY}-")
    assert first != iml_id_for(TERRITORY, "sha256:" + "c" * 64)


# --- G18-02: проверка ссылок и циклов --------------------------------------


@pytest.mark.unit
def test_duplicate_key_reports_key_and_field() -> None:
    result = definition(entry("zone.count"), entry("zone.count"))

    issues = check_definition(result)

    assert [item.code for item in issues] == [IssueCode.DUPLICATE_ID]
    assert issues[0].path == "entries.zone.count.key"
    assert "zone.count" in issues[0].message


@pytest.mark.unit
def test_dangling_parameter_and_projection_report_key() -> None:
    profile = profile_with(parameter("П-12", "zone_count"))
    result = definition(
        entry("zone.count", parameter_id="П-99", projection="zone_count"),
        entry("zone.size", parameter_id="П-12", projection="zone_area"),
    )

    issues = check_definition(result, profile=profile)

    paths = {item.path for item in issues}
    assert "entries.zone.count.profile.parameter_id" in paths
    assert "entries.zone.size.profile.projection" in paths
    assert all(item.code is IssueCode.DANGLING_REFERENCE for item in issues)


@pytest.mark.unit
def test_unknown_category_is_rejected_by_schema() -> None:
    payload = trd_example()
    entries = payload["entries"]
    assert isinstance(entries, list)
    first = entries[0]
    assert isinstance(first, dict)
    world = first["world"]
    assert isinstance(world, dict)
    world["category"] = "road"

    issues = validate_iml_payload(payload)

    assert any("category" in item.path for item in issues)


@pytest.mark.unit
def test_unknown_object_id_reports_key() -> None:
    world = build_world(42)
    result = definition(
        entry("zone.count", object_id="zone-99", category="zone"),
        entry("zone.template", object_id="zone-*", category="zone"),
        entry("weather.wind", object_id="weather", category=None),
    )

    issues = check_definition(result, world=world)

    assert len(issues) == 1
    assert issues[0].path == "entries.zone.count.world.object_id"
    assert "zone.count" in issues[0].message


@pytest.mark.unit
def test_derived_cycle_reports_keys() -> None:
    result = definition(
        entry("a.first", params={"source": "b.second"}),
        entry("b.second", params={"source": "a.first"}),
        entry("c.tail", params={"source": "a.first"}),
    )

    issues = check_definition(result)

    keys = {item.path.split(".")[1] for item in issues}
    assert keys == {"a", "b"}, "участник цикла — только a и b, не зависимый c"
    assert all(item.code is IssueCode.INVALID_GRAPH for item in issues)


@pytest.mark.unit
def test_derived_chain_has_no_cycle() -> None:
    result = definition(
        entry("a.first"),
        entry("b.second", params={"source": "a.first"}),
        entry("c.third", params={"source": "b.second"}),
    )

    assert check_definition(result) == []


@pytest.mark.unit
def test_manual_entry_needs_no_parameter() -> None:
    profile = profile_with(parameter("П-12", "zone_count"))
    result = definition(entry("manual.zone", rule="manual", object_id="Z-01", category="zone"))

    assert check_definition(result, profile=profile) == []


@pytest.mark.unit
def test_missing_territory_in_profile_is_reported() -> None:
    profile = profile_with(parameter("П-12", "zone_count"))
    result = ImlDefinition(
        schema_version="1.0",
        iml_id="IML-T-09-0001",
        territory_id="T-09",
        entries=[entry("zone.count", parameter_id="П-12", projection="zone_count")],
    )

    issues = check_definition(result, profile=profile)

    assert issues
    assert issues[0].code is IssueCode.DANGLING_REFERENCE
    assert "T-09" in issues[0].message
