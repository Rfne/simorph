"""Тесты подачи словаря в генерацию и bootstrap (этап 18, G18-04, G18-06).

Ключевое свойство: пустой словарь не меняет раскладку — ``layout_hash``
совпадает с прямым вызовом ``build_layout``. Автоматически построенный
словарь тоже ничего не меняет, потому что все его преобразования —
``identity``. Отдельно проверяются перечислимые операции и то, что
несопоставленные ключи видны как ``manual``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from simorph.core.factory import build_world
from simorph.core.iml import (
    AUTO_NOTE,
    KEY_PATTERN,
    UNMATCHED_NOTE,
    ImlDefinition,
    ImlEntry,
    ImlProfileLink,
    ImlTerritory,
    ImlTransform,
    apply_definition,
    bootstrap_definition,
    build_layout_with_iml,
    check_definition,
    iml_path,
    load_definition,
    normalize_key,
    parse_iml_payload,
    save_definition,
    transform_value,
    validate_iml_payload,
)
from simorph.core.models.profile import (
    CustomerSection,
    ProfileParameter,
    ProfileSection,
    TerritorySection,
)
from simorph.core.models.world import Terrain, WorldScene, WorldSection
from simorph.core.profile.reference import build_reference_profile
from simorph.core.schema_version import CURRENT_VERSION
from simorph.core.world.layout import build_layout, generation_values, layout_hash
from simorph.core.world.scene import Scene
from simorph.core.world.status import mark_scene_built, scene_status

TERRITORY = "T-01"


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


def parameter(
    identifier: str,
    projection: str,
    *,
    value: Any = 4,
    klass: str | None = "C",
) -> ProfileParameter:
    """Параметр профиля с одной проекцией."""
    payload: dict[str, Any] = {
        "id": identifier,
        "value": value,
        "projection": [projection],
    }
    if klass is not None:
        payload["class"] = klass
    return ProfileParameter.model_validate(payload)


def range_parameter(
    identifier: str,
    projection: str,
    low: float,
    high: float,
) -> ProfileParameter:
    """Параметр-диапазон: в ``generation_values`` попадает парой."""
    return ProfileParameter.model_validate(
        {
            "id": identifier,
            "range": [low, high],
            "class": "C",
            "projection": [projection],
        }
    )


def empty_world(seed: int = 42) -> WorldSection:
    """Мир без явных зон: раскладка строится из профиля."""
    return WorldSection(
        schema_version=CURRENT_VERSION,
        world_id="W-01",
        seed=seed,
        scenes=[
            WorldScene(
                scene_id="S-01",
                territory_id=TERRITORY,
                terrain=Terrain(size_m=(500.0, 500.0), elevation_m=(0.0, 0.0)),
            )
        ],
    )


def entry(
    key: str,
    *,
    projection: str | None = None,
    op: str = "identity",
    params: dict[str, Any] | None = None,
    rule: str = "derived",
) -> ImlEntry:
    """Запись словаря для проверок преобразований."""
    return ImlEntry(
        key=key,
        profile=ImlProfileLink(parameter_id="П-12", projection=projection or key),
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


# --- G18-06: неизменность генератора --------------------------------------


@pytest.mark.unit
def test_empty_dictionary_keeps_layout_hash() -> None:
    world = build_world(42)
    profile = profile_with(parameter("П-12", "zone_partition_count"))
    empty = definition()

    direct = build_layout(world, profile)
    mapped = build_layout_with_iml(world, profile, empty)
    absent = build_layout_with_iml(world, profile, None)

    assert layout_hash(mapped) == layout_hash(direct)
    assert layout_hash(absent) == layout_hash(direct)
    assert mapped.generation == direct.generation


@pytest.mark.unit
def test_apply_definition_returns_copy() -> None:
    values = {"zone_count": 4}

    assert apply_definition(values, None) == values
    assert apply_definition(values, None) is not values
    assert apply_definition(values, definition()) == values


@pytest.mark.unit
def test_dictionary_transform_changes_layout_without_new_pipeline() -> None:
    world = empty_world()
    profile = profile_with(parameter("П-12", "zone_partition_count", value=6))

    direct = build_layout(world, profile)
    mapped = build_layout_with_iml(
        world,
        profile,
        definition(
            entry(
                "zone_partition_count",
                op="count",
                params={"min": 1, "max": 2},
            )
        ),
    )

    assert len(direct.by_category("zone")) == 6
    assert len(mapped.by_category("zone")) == 2
    assert mapped.generation["zone_partition_count"] == 2


@pytest.mark.unit
def test_bootstrap_dictionary_keeps_layout_hash() -> None:
    world = build_world(42)
    profile = profile_with(
        parameter("П-12", "zone_partition_count", value=3),
        range_parameter("П-20", "tree_density_range", 1.0, 5.0),
    )

    direct = build_layout(world, profile)
    result = bootstrap_definition(profile)
    mapped = build_layout_with_iml(world, profile, result.definition)

    assert layout_hash(mapped) == layout_hash(direct)


# --- перечислимые преобразования -------------------------------------------


@pytest.mark.unit
def test_count_clamps_and_rounds() -> None:
    assert transform_value("count", {"min": 1, "max": 12}, 20) == 12
    assert transform_value("count", {"min": 1, "max": 12}, 0) == 1
    assert transform_value("count", {"min": 1, "max": 12}, [2, 6]) == 4
    assert transform_value("count", {}, "7") == 7
    assert transform_value("count", {}, "не число") == "не число"


@pytest.mark.unit
def test_range_and_scale() -> None:
    assert transform_value("range", {"min": 1, "max": 5}, [0, 9]) == [1.0, 5.0]
    assert transform_value("scale", {"factor": 2.0}, 3.0) == 6.0
    assert transform_value("scale", {"factor": 0.5}, [2.0, 4.0]) == [1.0, 2.0]


@pytest.mark.unit
def test_enum_map_and_passthrough_ops() -> None:
    mapping = {"pump": "pump_01", "tank": "tank_02"}
    assert transform_value("enum_map", {"mapping": mapping}, "pump") == "pump_01"
    assert transform_value("enum_map", {"mapping": mapping}, "column") == "column"
    assert transform_value("identity", {}, 5) == 5
    assert transform_value("asset_hint", {}, "pump") == "pump"
    assert transform_value("polygon", {}, [[0.0, 0.0]]) == [[0.0, 0.0]]


@pytest.mark.unit
def test_manual_entry_does_not_feed_generation() -> None:
    values = {"zone_count": 4}
    manual = entry("manual.zone", projection="zone_count", rule="manual")

    result = apply_definition(values, definition(manual))

    assert result == values


@pytest.mark.unit
def test_projection_alias_updates_both_keys() -> None:
    values = {"zone_count": 4}
    renamed = entry("zone.count", projection="zone_count", op="count", params={"max": 2})

    result = apply_definition(values, definition(renamed))

    assert result["zone.count"] == 2
    assert result["zone_count"] == 2


# --- G18-04: bootstrap -----------------------------------------------------


def conflict_profile() -> ProfileSection:
    """Профиль с конфликтом проекций и параметром без класса."""
    return profile_with(
        parameter("П-12", "zone_count", value=4),
        parameter("П-77", "zone_count", value=9),
        parameter("П-90", "wind_speed_mps", value=7.5, klass=None),
    )


@pytest.mark.unit
def test_bootstrap_marks_readable_keys_derived() -> None:
    result = bootstrap_definition(conflict_profile())
    by_key = {item.key: item for item in result.entries}

    assert result.definition.territory_id == TERRITORY
    assert result.matched == 1
    assert result.unmatched == 2
    assert by_key["zone_count"].rule == "derived"
    assert by_key["zone_count"].note == AUTO_NOTE
    assert by_key["zone_count"].profile.parameter_id == "П-77", "побеждает последний параметр"
    assert by_key["zone_count"].transform is not None
    assert by_key["zone_count"].transform.op == "identity"


@pytest.mark.unit
def test_bootstrap_marks_conflict_and_unclassified_manual() -> None:
    result = bootstrap_definition(conflict_profile())
    by_key = {item.key: item for item in result.entries}

    loser = by_key["zone_count.2"]
    assert loser.rule == "manual"
    assert loser.note == UNMATCHED_NOTE
    assert loser.profile.parameter_id == "П-12"

    unclassified = by_key["wind_speed_mps"]
    assert unclassified.rule == "manual"
    assert unclassified.note == UNMATCHED_NOTE
    assert unclassified.profile.parameter_id == "П-90"

    assert result.issues, "конфликт обязан быть виден, а не скрыт"


@pytest.mark.unit
def test_bootstrap_result_validates_and_checks_clean() -> None:
    profile = conflict_profile()
    result = bootstrap_definition(profile, source_profile_hash="sha256:" + "d" * 64)
    payload = result.definition.model_dump(by_alias=True, mode="json")

    assert validate_iml_payload(payload) == []
    assert check_definition(result.definition, profile=profile) == []
    assert result.definition.source_profile_hash == "sha256:" + "d" * 64


@pytest.mark.unit
def test_bootstrap_is_deterministic() -> None:
    first = bootstrap_definition(conflict_profile())
    second = bootstrap_definition(conflict_profile())

    assert first.definition.model_dump() == second.definition.model_dump()


@pytest.mark.integration
def test_bootstrap_fills_absent_file(tmp_path: Path) -> None:
    profile = conflict_profile()
    path = iml_path(tmp_path, "project")
    assert not path.exists()

    result = bootstrap_definition(profile)
    document = parse_iml_payload(result.definition.model_dump(by_alias=True, mode="json"))
    save_definition(document, path)

    loaded = load_definition(path)
    assert loaded.document.territory_ids == [TERRITORY]
    assert loaded.document.territories[0].keys == [item.key for item in result.entries]
    assert loaded.document.territories[0].manual_count == 2


@pytest.mark.unit
def test_normalize_key_matches_schema_pattern() -> None:
    for projection in ("Q_max", "TC-CMP-01", "tc_sen_01", "1st.value", "поле"):
        key = normalize_key(projection)
        assert re.fullmatch(KEY_PATTERN, key), key

    assert normalize_key("Q_max") == "q_max"
    assert normalize_key("TC-CMP-01") == "tc_cmp_01"


@pytest.mark.unit
def test_bootstrap_reference_profile_keeps_original_projections() -> None:
    profile = build_reference_profile("agroforce")
    result = bootstrap_definition(profile)

    payload = result.definition.model_dump(by_alias=True, mode="json")
    assert validate_iml_payload(payload) == []
    assert check_definition(result.definition, profile=profile) == []

    keys = {item.key for item in result.entries}
    projections = {item.profile.projection for item in result.entries}
    assert all(re.fullmatch(KEY_PATTERN, key) for key in keys)
    assert "q_max" in keys and "tc_cmp_01" in keys
    assert "Q_max" in projections and "TC-CMP-01" in projections


@pytest.mark.integration
def test_demo_project_has_non_empty_dictionary() -> None:
    from simorph.core.repository import load_project

    root = Path(__file__).resolve().parents[1]
    document = load_project(root / "examples" / "demo" / "project.json").document
    result = bootstrap_definition(document.profile)

    assert result.matched >= 5, "демо-профиль обязан давать читаемые ключи"
    assert check_definition(result.definition, profile=document.profile, world=document.world) == []


@pytest.mark.unit
def test_scene_layout_uses_definition() -> None:
    world = empty_world()
    profile = profile_with(parameter("П-12", "zone_partition_count", value=6))
    counted = definition(
        entry("zone_partition_count", op="count", params={"max": 2}),
    )

    scene = Scene(world, profile, definition=counted)
    try:
        scene.build()
        assert len(scene.layout.by_category("zone")) == 2
    finally:
        scene.close()


@pytest.mark.unit
def test_scene_status_matches_dictionary_hash() -> None:
    world = empty_world()
    profile = profile_with(parameter("П-12", "zone_partition_count", value=6))
    counted = definition(
        entry("zone_partition_count", op="count", params={"max": 2}),
    )
    scene = world.scenes[0].model_copy()

    mark_scene_built(scene, world, profile, counted)

    assert scene_status(scene, world, profile, counted) == "actual"
    assert scene_status(scene, world, profile) == "stale", "без словаря хэш другой"


@pytest.mark.unit
def test_bootstrap_without_territory_raises() -> None:
    empty = ProfileSection(
        schema_version=CURRENT_VERSION,
        customer=CustomerSection(display_name="АО «Тест»"),
        territories=[],
    )

    with pytest.raises(ValueError):
        bootstrap_definition(empty)


@pytest.mark.unit
def test_generation_values_are_sorted_in_bootstrap() -> None:
    profile = profile_with(
        range_parameter("П-20", "tree_density_range", 1.0, 5.0),
        parameter("П-12", "zone_count", value=4),
    )

    result = bootstrap_definition(profile)

    assert [item.key for item in result.entries] == sorted(
        generation_values(profile.territory(TERRITORY))
    )


@pytest.mark.unit
def test_territory_form_is_accepted_by_bootstrap() -> None:
    territory = conflict_profile().territory(TERRITORY)
    assert territory is not None

    result = bootstrap_definition(territory)

    assert result.definition.territory_id == TERRITORY


@pytest.mark.unit
def test_iml_territory_entries_are_sorted() -> None:
    territory = ImlTerritory(
        territory_id=TERRITORY, entries=[entry("zone.count"), entry("a.first")]
    )

    assert territory.keys == ["a.first", "zone.count"]
