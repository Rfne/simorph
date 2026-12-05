"""Тесты опубликованной JSON Schema профиля (этап 14, G14-01…G14-05).

Проверяется контракт импорта, а не внутренние функции: файл схемы,
генерация из моделей, выбор версии, JSON Pointer в ошибках и неизменность
проекта при невалидном файле.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from simorph.core.errors import ProjectValidationError
from simorph.core.profile import (
    build_reference_profile,
    export_profile_payload,
    import_profile_payload,
    profile_payload,
    validate_profile_payload,
)
from simorph.core.profile.schema import (
    SCHEMA_FILES,
    SCHEMA_VERSIONS,
    build_profile_schema,
    detect_version,
    load_schema,
    pointer_position,
    schema_path,
)
from simorph.core.schema_version import CURRENT_VERSION

ROOT = Path(__file__).resolve().parents[1]

#: Копии схем, которые обязаны совпадать с пакетом.
PUBLISHED_DIRS = (ROOT / "src" / "simorph" / "schemas", ROOT / "schemas", ROOT / "docs" / "schemas")


def _valid_1_1() -> dict[str, object]:
    return {
        "schema_version": CURRENT_VERSION,
        "customer": {"display_name": "АО «Тест»"},
        "territories": [
            {
                "territory_id": "T-01",
                "display_name": "Территория 1",
                "parameters": [
                    {"id": "П-06", "value": 1.0, "class": "M", "target": "P_sim"},
                ],
            }
        ],
    }


def _valid_1_0() -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "customer": "АО «Тест»",
        "parameters": [{"id": "П-06", "value": 1.0, "class": "M"}],
    }


# --- G14-05: синхронность схемы и моделей ----------------------------------


@pytest.mark.unit
def test_published_schema_matches_models() -> None:
    for version in SCHEMA_VERSIONS:
        generated = build_profile_schema(version)
        stored = json.loads(schema_path(version).read_text(encoding="utf-8"))

        assert stored == generated, f"схема {version} разошлась с моделями"


@pytest.mark.unit
def test_published_copies_are_identical() -> None:
    for version in SCHEMA_VERSIONS:
        name = SCHEMA_FILES[version]
        texts = {(directory / name).read_text(encoding="utf-8") for directory in PUBLISHED_DIRS}

        assert len(texts) == 1, f"копии схемы {version} различаются"


@pytest.mark.unit
def test_schemas_are_valid_draft_2020_12() -> None:
    for version in SCHEMA_VERSIONS:
        schema = load_schema(version)

        Draft202012Validator.check_schema(schema)
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert schema["$id"].endswith(SCHEMA_FILES[version])
        assert schema["additionalProperties"] is False
        assert schema["properties"]["schema_version"]["const"] == version


@pytest.mark.unit
def test_parameter_needs_exactly_one_of_value_and_range() -> None:
    payload = _valid_1_1()
    parameter = payload["territories"][0]["parameters"][0]  # type: ignore[index]

    parameter["range"] = [1.0, 2.0]
    assert any(
        item.pointer == "/territories/0/parameters/0" for item in validate_profile_payload(payload)
    )

    parameter.pop("value")
    assert validate_profile_payload(payload) == []

    parameter.pop("range")
    assert any(
        item.pointer == "/territories/0/parameters/0" for item in validate_profile_payload(payload)
    )


# --- G14-01: валидный импорт ----------------------------------------------


@pytest.mark.unit
def test_reference_profile_is_valid() -> None:
    section = build_reference_profile("agroforce")

    assert validate_profile_payload(profile_payload(section)) == []
    assert validate_profile_payload(export_profile_payload(section, roots=[])) == []

    imported = import_profile_payload(export_profile_payload(section, roots=[]))
    assert imported.unknown == []
    assert imported.issues == []


@pytest.mark.unit
def test_schema_is_packaged() -> None:
    assert schema_path(CURRENT_VERSION).is_relative_to(ROOT / "src" / "simorph" / "schemas")


# --- G14-02: невалидный импорт --------------------------------------------


@pytest.mark.unit
def test_missing_required_field_is_reported_with_pointer() -> None:
    payload = _valid_1_1()
    territory = payload["territories"][0]  # type: ignore[index]
    territory.pop("territory_id")

    issues = validate_profile_payload(payload)

    assert any(
        item.code == "missing_field" and item.pointer == "/territories/0/territory_id"
        for item in issues
    )
    with pytest.raises(ProjectValidationError) as error:
        import_profile_payload(payload)
    assert "/territories/0/territory_id" in {item.path for item in error.value.issues}


@pytest.mark.unit
def test_extra_field_outside_extra_is_reported_with_pointer() -> None:
    payload = _valid_1_1()
    payload["owner"] = "Иванов"

    issues = validate_profile_payload(payload)

    assert [(item.code, item.pointer, item.severity) for item in issues] == [
        ("unknown_field", "/owner", "warning")
    ]


@pytest.mark.unit
def test_extra_field_is_preserved_in_soft_mode() -> None:
    payload = _valid_1_0()
    payload["owner"] = "Иванов"

    imported = import_profile_payload(payload)

    assert imported.section.extra == {"owner": "Иванов"}
    assert [item.name for item in imported.unknown] == ["owner"]


@pytest.mark.unit
def test_strict_import_rejects_extra_field() -> None:
    payload = _valid_1_1()
    payload["owner"] = "Иванов"

    with pytest.raises(ProjectValidationError) as error:
        import_profile_payload(payload, strict=True)

    assert [item.path for item in error.value.issues] == ["/owner"]


@pytest.mark.unit
def test_unknown_parameter_field_is_reported() -> None:
    payload = _valid_1_1()
    payload["territories"][0]["parameters"][0]["legacy"] = "да"  # type: ignore[index]

    issues = validate_profile_payload(payload)

    assert [(item.pointer, item.code) for item in issues] == [
        ("/territories/0/parameters/0/legacy", "unknown_field")
    ]


# --- G14-03: выбор версии -------------------------------------------------


@pytest.mark.unit
def test_both_versions_validate_by_their_schema() -> None:
    assert validate_profile_payload(_valid_1_0()) == []
    assert validate_profile_payload(_valid_1_1()) == []


@pytest.mark.unit
def test_version_decides_schema() -> None:
    flat_with_territories = {"schema_version": "1.0", "customer": "Тест", "territories": []}
    nested_with_parameters = {"schema_version": CURRENT_VERSION, "parameters": []}

    assert any(
        item.pointer == "/territories" for item in validate_profile_payload(flat_with_territories)
    )
    assert any(
        item.pointer == "/parameters" for item in validate_profile_payload(nested_with_parameters)
    )


@pytest.mark.unit
def test_missing_version_is_guessed_with_warning() -> None:
    payload = {"customer": "Тест", "parameters": []}

    assert detect_version(payload) == ("1.0", True)
    issues = validate_profile_payload(payload)

    assert issues[0].code == "unknown_version"
    assert issues[0].severity == "warning"
    assert issues[0].pointer == "/schema_version"
    assert import_profile_payload(payload).section.schema_version == CURRENT_VERSION


@pytest.mark.unit
def test_future_version_is_rejected() -> None:
    payload = {"schema_version": "2.0", "customer": "Тест", "territories": []}

    issues = validate_profile_payload(payload)

    assert [(item.code, item.severity) for item in issues] == [("unknown_version", "error")]
    with pytest.raises(ProjectValidationError):
        import_profile_payload(payload)


# --- T14-06: переход к полю -----------------------------------------------


@pytest.mark.unit
def test_pointer_position_finds_nested_field() -> None:
    text = json.dumps(_valid_1_1(), ensure_ascii=False, indent=2)

    position = pointer_position(text, "/territories/0/parameters/0/id")

    assert position is not None
    line, column = position
    assert text.splitlines()[line - 1][column - 1 :].startswith('"П-06"')
    assert pointer_position(text, "/territories/0/parameters/0/comment") is None
    assert pointer_position(text, "") == (1, 1)
