"""Тесты профиля-территорий, сцен и миграции 1.0 → 1.1 (этап 13, G13-01…G13-05).

Проверяются четыре свойства, на которых держится дополнение A:

1. схема: профиль — заказчик и список территорий, обязательные поля дают
   ошибку с путём;
2. проекция: векторы считаются по территории, сводка — по неисключённым;
3. хэш: порядок территорий и признак исключения на него не влияют;
4. сцены: мир хранит сцену на территорию и её статус актуальности.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from simorph.core.errors import ProjectValidationError
from simorph.core.factory import new_project
from simorph.core.migrations import migrate_payload
from simorph.core.models.profile import (
    CustomerSection,
    ProfileParameter,
    ProfileSection,
    TerritorySection,
)
from simorph.core.models.world import WorldScene, WorldSection, Zone
from simorph.core.profile import (
    completeness,
    profile_hash,
    project_profile,
    project_territory,
    territory_completeness,
)
from simorph.core.profile.importing import import_profile_payload
from simorph.core.repository import BACKUP_SUFFIX, load_project, save_project
from simorph.core.schema_version import CURRENT_VERSION
from simorph.core.validation import validate_document
from simorph.core.world import build_layout, layout_hash, scene_status

CUSTOMER = CustomerSection(display_name="ПАО «Татнефть»", customer_id="CUST-TATNEFT")


def _parameter(
    pid: str,
    *,
    klass: str = "C",
    target: str = "P_gen",
    key: str = "k",
    value: float = 1.0,
    bounds: tuple[float, float] | None = None,
) -> ProfileParameter:
    payload: dict[str, object] = {
        "id": pid,
        "class": klass,
        "target": target,
        "projection": [key],
    }
    if bounds is None:
        payload["value"] = value
    else:
        payload["range"] = list(bounds)
    return ProfileParameter.model_validate(payload)


def _territory(
    territory_id: str,
    *,
    name: str | None = None,
    excluded: bool = False,
    parameters: list[ProfileParameter] | None = None,
) -> TerritorySection:
    return TerritorySection(
        territory_id=territory_id,
        display_name=name or territory_id,
        excluded=excluded,
        parameters=parameters or [_parameter(f"П-{territory_id}")],
    )


def _profile(*territories: TerritorySection) -> ProfileSection:
    return ProfileSection(
        schema_version=CURRENT_VERSION,
        customer=CUSTOMER,
        territories=list(territories),
    )


# --- G13-01: схема --------------------------------------------------------


@pytest.mark.unit
def test_profile_with_two_territories_validates() -> None:
    section = _profile(_territory("T-01"), _territory("T-02"))

    assert [item.territory_id for item in section.territories] == ["T-01", "T-02"]
    assert section.parameter_count == 2
    assert section.customer.display_name == "ПАО «Татнефть»"


@pytest.mark.unit
def test_missing_territory_id_is_rejected_with_path() -> None:
    with pytest.raises(ValidationError) as exc_info:
        TerritorySection.model_validate({"display_name": "Без номера"})

    location = exc_info.value.errors()[0]["loc"]
    assert location == ("territory_id",)


@pytest.mark.unit
def test_missing_display_name_is_rejected() -> None:
    with pytest.raises(ValidationError) as exc_info:
        TerritorySection.model_validate({"territory_id": "T-01"})

    assert exc_info.value.errors()[0]["loc"] == ("display_name",)


@pytest.mark.unit
def test_unknown_territory_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        TerritorySection.model_validate(
            {"territory_id": "T-01", "display_name": "Тест", "mystery": 1}
        )


@pytest.mark.unit
def test_excluded_territory_keeps_parameters() -> None:
    territory = _territory("T-02", excluded=True)

    assert territory.excluded
    assert territory.excluded_at is not None
    assert territory.parameters


@pytest.mark.unit
def test_active_territories_skip_excluded() -> None:
    section = _profile(_territory("T-01"), _territory("T-02", excluded=True))

    assert [item.territory_id for item in section.active_territories()] == ["T-01"]
    assert section.territory("T-02") is not None


# --- G13-02: проекция -----------------------------------------------------


@pytest.mark.unit
def test_projection_is_computed_per_territory() -> None:
    section = _profile(
        _territory("T-01", parameters=[_parameter("П-06", key="a")]),
        _territory("T-02", parameters=[_parameter("П-07", key="b")]),
    )

    first = project_territory(section.territories[0], index=0)
    second = project_territory(section.territories[1], index=1)

    assert first.counts()["P_gen"] == 1
    assert second.counts()["P_gen"] == 1
    assert first.vectors["P_gen"][0].keys == ("a",)
    assert second.vectors["P_gen"][0].keys == ("b",)


@pytest.mark.unit
def test_summary_is_union_of_active_territories() -> None:
    section = _profile(
        _territory("T-01", parameters=[_parameter("П-06", key="a")]),
        _territory("T-02", parameters=[_parameter("П-07", key="b")]),
    )

    summary = project_profile(section)

    assert summary.ready
    assert summary.counts()["P_gen"] == 2
    assert set(summary.territories) == {"T-01", "T-02"}


@pytest.mark.unit
def test_excluded_territory_does_not_affect_summary() -> None:
    active = _profile(_territory("T-01", parameters=[_parameter("П-06", key="a")]))
    with_excluded = _profile(
        _territory("T-01", parameters=[_parameter("П-06", key="a")]),
        _territory("T-02", excluded=True, parameters=[_parameter("П-07", key="b")]),
    )

    assert project_profile(active).counts() == project_profile(with_excluded).counts()
    assert "T-02" not in project_profile(with_excluded).territories


@pytest.mark.unit
def test_blocking_parameter_blocks_only_its_territory() -> None:
    section = _profile(
        _territory(
            "T-01",
            parameters=[ProfileParameter.model_validate({"id": "П-01", "value": 1.0})],
        ),
        _territory("T-02", parameters=[_parameter("П-02", key="b")]),
    )

    summary = project_profile(section)

    assert not summary.ready
    assert summary.counts() == {"P_gen": 0, "P_sim": 0, "P_hw": 0}
    assert any(item.path.startswith("profile.territories.0") for item in summary.issues)


@pytest.mark.unit
def test_completeness_counts_only_active_territories() -> None:
    section = _profile(
        _territory("T-01", parameters=[_parameter("П-06", klass="C")]),
        _territory("T-02", excluded=True, parameters=[_parameter("П-07", klass="E")]),
    )

    metrics = completeness(section)
    territory = territory_completeness(section.territories[1])

    assert metrics.total == 1
    assert metrics.kappa_text == "1/1"
    assert territory.total == 1
    assert territory.kappa_text == "1/1"


# --- G13-03: хэш ----------------------------------------------------------


@pytest.mark.unit
def test_hash_does_not_depend_on_territory_order() -> None:
    first = _profile(_territory("T-01"), _territory("T-02"))
    second = _profile(_territory("T-02"), _territory("T-01"))

    assert profile_hash(first) == profile_hash(second)


@pytest.mark.unit
def test_hash_does_not_depend_on_parameter_order() -> None:
    ordered = _profile(
        _territory("T-01", parameters=[_parameter("П-06"), _parameter("П-07", key="b")])
    )
    reversed_parameters = _profile(
        _territory("T-01", parameters=[_parameter("П-07", key="b"), _parameter("П-06")])
    )

    assert profile_hash(ordered) == profile_hash(reversed_parameters)


@pytest.mark.unit
def test_hash_ignores_exclusion_flag() -> None:
    active = _profile(_territory("T-01"), _territory("T-02"))
    excluded = _profile(_territory("T-01"), _territory("T-02", excluded=True))

    assert profile_hash(active) == profile_hash(excluded)


@pytest.mark.unit
def test_hash_changes_with_parameter_value() -> None:
    first = _profile(_territory("T-01", parameters=[_parameter("П-06")]))
    second = _profile(
        _territory(
            "T-01",
            parameters=[_parameter("П-06").model_copy(update={"value": 2.0})],
        )
    )

    assert profile_hash(first) != profile_hash(second)


# --- G13-04: миграция -----------------------------------------------------


def _legacy_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "project_id": "3f1c2a9e-7b1d-4c2a-9e6f-1a2b3c4d5e6f",
        "name": "legacy",
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
        "profile": {
            "schema_version": "1.0",
            "customer": "ООО «Старый»",
            "nda": False,
            "parameters": [
                {
                    "id": "П-06",
                    "value": 4.5,
                    "class": "C",
                    "target": "P_gen",
                    "projection": ["x"],
                }
            ],
        },
        "world": {
            "schema_version": "1.0",
            "world_id": "W-01",
            "seed": 42,
            "terrain": {"size_m": [100, 100], "elevation_m": [0, 5]},
            "zones": [{"id": "Z-01", "polygon": [[0, 0], [10, 0], [10, 10], [0, 10]]}],
        },
        "agents": [],
        "exercises": [],
        "pipelines": [],
        "reports": [],
    }


@pytest.mark.unit
def test_migration_builds_single_territory() -> None:
    result = migrate_payload(_legacy_payload())

    assert result.applied == ["project:1.0→1.1"]
    profile = result.payload["profile"]
    assert profile["customer"]["display_name"] == "ООО «Старый»"
    assert len(profile["territories"]) == 1
    territory = profile["territories"][0]
    assert territory["territory_id"] == "T-01"
    assert territory["display_name"] == "ООО «Старый»"
    assert len(territory["parameters"]) == 1
    assert "parameters" not in profile


@pytest.mark.unit
def test_migration_builds_single_scene() -> None:
    result = migrate_payload(_legacy_payload())
    world = result.payload["world"]

    assert len(world["scenes"]) == 1
    scene = world["scenes"][0]
    assert scene["territory_id"] == "T-01"
    assert scene["status"] == "stale"
    assert scene["terrain"]["size_m"] == [100, 100]
    assert scene["zones"][0]["id"] == "Z-01"
    assert "terrain" not in world


@pytest.mark.unit
def test_migration_is_idempotent_on_1_1() -> None:
    once = migrate_payload(_legacy_payload()).payload
    twice = migrate_payload(once)

    assert twice.applied == []
    assert twice.payload == once


@pytest.mark.unit
def test_migration_creates_backup_file(tmp_path: Path) -> None:
    import json

    target = tmp_path / "project.json"
    target.write_text(json.dumps(_legacy_payload(), ensure_ascii=False), encoding="utf-8")

    loaded = load_project(target)
    save_project(loaded.document, target)

    backup = target.with_name(target.name + BACKUP_SUFFIX)
    assert backup.exists()
    assert json.loads(backup.read_text(encoding="utf-8"))["schema_version"] == "1.0"
    assert loaded.applied_migrations == ["project:1.0→1.1"]


@pytest.mark.unit
def test_legacy_profile_import_is_migrated() -> None:
    imported = import_profile_payload(
        {
            "customer": "ООО «Старый»",
            "parameters": [{"id": "П-06", "value": 4.5, "class": "M"}],
        }
    )

    assert imported.section.schema_version == CURRENT_VERSION
    assert imported.section.customer.display_name == "ООО «Старый»"
    assert imported.section.territories[0].territory_id == "T-01"


@pytest.mark.unit
def test_invalid_territory_reports_path() -> None:
    with pytest.raises(ProjectValidationError) as exc_info:
        import_profile_payload(
            {
                "customer": {"display_name": "Заказчик"},
                "territories": [{"display_name": "Без номера", "parameters": []}],
            }
        )

    paths = {item.path for item in exc_info.value.issues}
    assert any(path.endswith("territory_id") for path in paths)


# --- G13-05: сцены --------------------------------------------------------


def _two_scene_world() -> WorldSection:
    return WorldSection(
        schema_version=CURRENT_VERSION,
        world_id="W-01",
        seed=42,
        scenes=[
            WorldScene(
                scene_id="S-01",
                territory_id="T-01",
                terrain={"size_m": [100, 100]},
                zones=[Zone(id="Z-01", polygon=[(0, 0), (10, 0), (10, 10), (0, 10)])],
            ),
            WorldScene(
                scene_id="S-02",
                territory_id="T-02",
                terrain={"size_m": [200, 200]},
            ),
        ],
    )


@pytest.mark.unit
def test_project_with_two_territories_keeps_two_scenes() -> None:
    document = new_project("two", seed=7)
    profile = _profile(_territory("T-01"), _territory("T-02"))
    world = _two_scene_world()
    document = document.model_copy(update={"profile": profile, "world": world})

    assert len(document.world.scenes) == 2
    second = document.world.scene_for("T-02")
    assert second is not None
    assert second.terrain.size_m == (200.0, 200.0)
    assert validate_document(document) == []


@pytest.mark.unit
def test_scene_status_is_missing_before_build() -> None:
    document = new_project("two", seed=7)
    profile = _profile(_territory("T-01"), _territory("T-02"))
    world = _two_scene_world()
    document = document.model_copy(update={"profile": profile, "world": world})

    for scene in document.world.scenes:
        assert scene_status(scene, document.world, document.profile) == "missing"


@pytest.mark.unit
def test_scene_status_becomes_actual_after_build() -> None:
    document = new_project("one", seed=7)
    world = document.world
    scene = world.scene
    digest = layout_hash(build_layout(world, document.profile, territory_id=scene.territory_id))
    scene = scene.model_copy(update={"layout_hash": digest})
    world = world.model_copy(update={"scenes": [scene, *world.scenes[1:]]})

    assert scene_status(scene, world, document.profile) == "actual"

    changed_profile = _profile(
        _territory(
            "T-01",
            parameters=[_parameter("П-06", key="buildings_per_zone_range", bounds=(5.0, 5.0))],
        )
    )
    assert scene_status(scene, world, changed_profile) == "stale"


@pytest.mark.unit
def test_scene_pointing_to_unknown_territory_is_reported() -> None:
    document = new_project("one", seed=7)
    world = _two_scene_world()
    document = document.model_copy(update={"world": world})

    paths = {item.path for item in validate_document(document)}
    assert "world.scenes.1.territory_id" in paths


@pytest.mark.unit
def test_layout_is_built_for_selected_territory() -> None:
    profile = _profile(_territory("T-01"), _territory("T-02"))
    world = _two_scene_world()

    first = build_layout(world, profile, territory_id="T-01")
    second = build_layout(world, profile, territory_id="T-02")

    assert first.objects[0].size[0] == 100.0
    assert second.objects[0].size[0] == 200.0
