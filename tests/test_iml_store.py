"""Тесты хранилища определения ИМ (этап 18, G18-03, T18-07).

Проверяется файл ``<имя>.iml.json``: атомарная запись, ``.bak``, чтение,
восстановление повреждённого файла, лимиты без блокировки и защищённый
каталог для NDA-проекта.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from simorph.core.errors import ProjectFormatError, ProjectNotFoundError
from simorph.core.iml import (
    MAX_KEYS_PER_TERRITORY,
    ImlDocument,
    ImlEntry,
    ImlTerritory,
    check_nda_location,
    definition_hash,
    definition_issues,
    dump_definition,
    iml_path,
    load_definition,
    read_iml_identity,
    save_definition,
)
from simorph.core.issues import IssueCode, Severity


def document(
    *keys: str, territory_id: str = "T-01", extra: dict[str, object] | None = None
) -> ImlDocument:
    """Документ с записями по заданным ключам."""
    return ImlDocument(
        schema_version="1.0",
        iml_id="IML-T-01-7f3a",
        territories=[
            ImlTerritory(
                territory_id=territory_id,
                entries=[ImlEntry(key=key, rule="derived") for key in keys],
                extra=extra or {},
            )
        ],
    )


# --- G18-03: файл, запись и восстановление ---------------------------------


@pytest.mark.integration
def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    path = iml_path(tmp_path, "project")
    original = document("zone.count", "weather.wind")

    saved = save_definition(original, path)

    assert saved.path == tmp_path / "project.iml.json"
    assert saved.size > 0
    assert path.read_text(encoding="utf-8").endswith("\n")

    loaded = load_definition(path)

    assert not loaded.recovered
    assert loaded.ok
    assert loaded.document.model_dump() == original.model_dump()


@pytest.mark.integration
def test_file_name_uses_project_name(tmp_path: Path) -> None:
    assert iml_path(tmp_path, "demo") == tmp_path / "demo.iml.json"


@pytest.mark.integration
def test_backup_keeps_previous_version(tmp_path: Path) -> None:
    path = iml_path(tmp_path, "project")
    save_definition(document("zone.count"), path)
    first = path.read_text(encoding="utf-8")

    saved = save_definition(document("zone.count", "weather.wind"), path)

    assert saved.backup == path.with_name(path.name + ".bak")
    assert saved.backup is not None
    assert saved.backup.read_text(encoding="utf-8") == first
    assert len(load_definition(path).document.territories[0].entries) == 2


@pytest.mark.integration
def test_corrupt_file_is_restored_from_backup(tmp_path: Path) -> None:
    path = iml_path(tmp_path, "project")
    save_definition(document("zone.count"), path)
    save_definition(document("zone.count", "weather.wind"), path)
    path.write_text("{ это не json", encoding="utf-8")

    loaded = load_definition(path)

    assert loaded.recovered
    assert loaded.ok, "восстановление — предупреждение, а не ошибка"
    assert [item.severity for item in loaded.issues] == [Severity.WARNING]
    assert loaded.document.territories[0].keys == ["zone.count"]
    assert json.loads(path.read_text(encoding="utf-8"))["schema_version"] == "1.0"


@pytest.mark.integration
def test_corrupt_file_without_backup_raises(tmp_path: Path) -> None:
    path = iml_path(tmp_path, "project")
    path.write_text("[]", encoding="utf-8")

    with pytest.raises(ProjectFormatError):
        load_definition(path)


@pytest.mark.integration
def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ProjectNotFoundError):
        load_definition(iml_path(tmp_path, "project"))


@pytest.mark.integration
def test_failed_write_keeps_previous_file(tmp_path: Path) -> None:
    path = iml_path(tmp_path, "project")
    save_definition(document("zone.count"), path)
    previous = path.read_text(encoding="utf-8")
    # Временный файл занят каталогом: запись обязана упасть до замены.
    path.with_name(path.name + ".tmp").mkdir()

    with pytest.raises(OSError):
        save_definition(document("zone.count", "weather.wind"), path)

    assert path.read_text(encoding="utf-8") == previous
    assert load_definition(path).document.territories[0].keys == ["zone.count"]


@pytest.mark.integration
def test_single_territory_form_is_normalized(tmp_path: Path) -> None:
    path = iml_path(tmp_path, "project")
    path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "iml_id": "IML-T-01-7f3a",
                "territory_id": "T-01",
                "entries": [{"key": "zone.count", "rule": "derived"}],
                "rules": [],
                "extra": {},
            }
        ),
        encoding="utf-8",
    )

    loaded = load_definition(path)

    assert loaded.document.territory_ids == ["T-01"]
    assert loaded.document.territories[0].keys == ["zone.count"]


@pytest.mark.integration
def test_dump_is_independent_of_insertion_order() -> None:
    first = dump_definition(document("zone.count", "equipment.asset"))
    second = dump_definition(document("equipment.asset", "zone.count"))

    assert first == second


# --- T18-07: лимиты и NDA --------------------------------------------------


@pytest.mark.unit
def test_normal_definition_has_no_limit_issues() -> None:
    assert definition_issues(document("zone.count")) == []


@pytest.mark.integration
def test_too_many_keys_warns_but_saves(tmp_path: Path) -> None:
    keys = [f"key.{index:05d}" for index in range(MAX_KEYS_PER_TERRITORY + 1)]
    path = iml_path(tmp_path, "project")

    saved = save_definition(document(*keys), path)

    assert path.exists()
    assert any(item.code is IssueCode.INVALID_RANGE for item in saved.issues)
    assert all(item.severity is Severity.WARNING for item in saved.issues)


@pytest.mark.integration
def test_too_large_territory_warns_but_saves(tmp_path: Path) -> None:
    path = iml_path(tmp_path, "project")

    saved = save_definition(document("zone.count", extra={"blob": "x" * 1_100_000}), path)

    assert path.exists()
    assert any("байт" in item.message for item in saved.issues)
    assert all(item.severity is Severity.WARNING for item in saved.issues)


@pytest.mark.unit
def test_nda_definition_must_live_in_protected_directory(tmp_path: Path) -> None:
    protected = tmp_path / "nda"
    protected.mkdir()
    inside = iml_path(protected, "project")
    outside = iml_path(tmp_path, "project")

    assert check_nda_location(inside, nda=True, roots=[protected]) == []
    assert check_nda_location(outside, nda=False, roots=[protected]) == []
    issues = check_nda_location(outside, nda=True, roots=[protected])

    assert len(issues) == 1


# --- TRD 16.10.6: идентификаторы словаря для журнала ------------------------


@pytest.mark.integration
def test_read_iml_identity_returns_id_and_hash(tmp_path: Path) -> None:
    original = document("zone.count")
    save_definition(original, iml_path(tmp_path, "project"))
    project = tmp_path / "project.json"

    identity = read_iml_identity(project)

    loaded = load_definition(iml_path(tmp_path, "project"))
    definition = loaded.definition("T-01")
    assert definition is not None
    assert identity["territory_id"] == "T-01"
    assert identity["iml_id"] == "IML-T-01-7f3a"
    assert identity["iml_hash"] == definition_hash(definition)
    assert identity["iml_hash"].startswith("sha256:")


@pytest.mark.unit
def test_read_iml_identity_without_file_is_empty(tmp_path: Path) -> None:
    assert read_iml_identity(tmp_path / "project.json") == {}


@pytest.mark.integration
def test_read_iml_identity_follows_selected_territory(tmp_path: Path) -> None:
    """Идентификаторы берутся по территории окна «Профиль», а не по первой."""
    first = ImlTerritory(
        territory_id="T-01",
        entries=[ImlEntry(key="zone.count", rule="derived")],
    )
    second = ImlTerritory(
        territory_id="T-02",
        entries=[ImlEntry(key="weather.wind", rule="derived")],
    )
    save_definition(
        ImlDocument(schema_version="1.0", iml_id="IML-T-01-7f3a", territories=[first, second]),
        iml_path(tmp_path, "project"),
    )
    project = tmp_path / "project.json"

    assert read_iml_identity(project)["territory_id"] == "T-01"
    identity = read_iml_identity(project, "T-02")

    loaded = load_definition(iml_path(tmp_path, "project"))
    saved_first = loaded.definition("T-01")
    saved_second = loaded.definition("T-02")
    assert saved_first is not None
    assert saved_second is not None

    assert identity["territory_id"] == "T-02"
    assert identity["iml_id"] == "IML-T-01-7f3a"
    assert identity["iml_hash"] == definition_hash(saved_second)
    assert identity["iml_hash"] != definition_hash(saved_first)


@pytest.mark.integration
def test_read_iml_identity_unknown_territory_is_empty(tmp_path: Path) -> None:
    save_definition(document("zone.count"), iml_path(tmp_path, "project"))

    assert read_iml_identity(tmp_path / "project.json", "T-99") == {}


@pytest.mark.unit
def test_definition_hash_follows_content() -> None:
    first = document("zone.count")
    second = document("zone.count", "weather.wind")

    assert definition_hash(first.territories[0]) != definition_hash(second.territories[0])
