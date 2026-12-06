"""Слияние профилей и исключение территорий (этап 15, G15-01…G15-06).

Проверяются четыре правила TRD 16.3.2 и три правила 16.3.3:

1. заказчик совпадает по имени и подтверждающему полю; одного имени мало,
   а различающееся поле запрещает слияние;
2. территории добавляются в конец и получают свободные ``T-01``, ``T-02``;
   существующие идентификаторы не меняются;
3. конфликт территории решается явно: «Заменить», «Переименовать»,
   «Пропустить»;
4. NDA-профиль не сливается с открытым;
5. исключение и возврат меняют только признаки, данные остаются в файле;
6. исключённая территория исчезает из сцен, проекции и сводных κ/κ+.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from simorph.core.models.profile import (
    CustomerSection,
    ProfileParameter,
    ProfileSection,
    TerritorySection,
)
from simorph.core.models.world import Terrain, WorldScene, WorldSection
from simorph.core.profile import (
    MergeConflictError,
    MergeError,
    TerritoryNotFoundError,
    completeness,
    exclude_territory,
    match_customer,
    merge_profiles,
    next_territory_id,
    normalize_name,
    normalize_value,
    project_profile,
    restore_territory,
    territory_key,
    unique_display_name,
)
from simorph.core.schema_version import CURRENT_VERSION
from simorph.core.world import active_scenes, ensure_scenes, mark_scene_stale


def _customer(
    name: str = "ПАО «Татнефть»",
    *,
    customer_id: str | None = "CUST-TATNEFT",
    inn: str | None = None,
    region: str | None = None,
) -> CustomerSection:
    return CustomerSection(
        display_name=name,
        customer_id=customer_id,
        inn=inn,
        region=region,
    )


def _parameter(pid: str = "П-06", value: float = 1.0) -> ProfileParameter:
    return ProfileParameter.model_validate(
        {
            "id": pid,
            "value": value,
            "class": "C",
            "target": "P_gen",
            "projection": ["k"],
        }
    )


def _territory(
    territory_id: str,
    name: str,
    *,
    source: str | None = None,
    value: float = 1.0,
    excluded: bool = False,
) -> TerritorySection:
    return TerritorySection(
        territory_id=territory_id,
        display_name=name,
        source=source,
        excluded=excluded,
        parameters=[_parameter(value=value)],
    )


def _profile(
    *territories: TerritorySection,
    customer: CustomerSection | None = None,
    nda: bool = False,
) -> ProfileSection:
    return ProfileSection(
        schema_version=CURRENT_VERSION,
        customer=customer or _customer(),
        nda=nda,
        territories=list(territories),
    )


def _world(*territory_ids: str) -> WorldSection:
    return WorldSection(
        schema_version=CURRENT_VERSION,
        world_id="W-01",
        seed=42,
        scenes=[
            WorldScene(
                scene_id=f"S-{index:02d}",
                territory_id=territory_id,
                terrain=Terrain(size_m=(100.0, 100.0)),
            )
            for index, territory_id in enumerate(territory_ids, start=1)
        ],
    )


# --- G15-01: нормализация и совпадение заказчика --------------------------


@pytest.mark.unit
def test_normalize_name_unifies_quotes_case_and_spaces() -> None:
    assert normalize_name("  ПАО «Татнефть» ") == normalize_name('пао "татнефть"')
    assert normalize_name("АО  Ромашка") == "ао ромашка"


@pytest.mark.unit
def test_normalize_name_keeps_punctuation_significant() -> None:
    assert normalize_name("АО «Ромашка»") != normalize_name("АО Ромашка")


@pytest.mark.unit
def test_inn_is_compared_by_digits() -> None:
    assert normalize_value("inn", "165-000 12 34") == "1650001234"
    assert normalize_value("inn", "1650001234") == "1650001234"


@pytest.mark.unit
def test_same_name_and_confirming_field_is_match() -> None:
    match = match_customer(_customer(), _customer())

    assert match.status == "match"
    assert match.allowed
    assert match.matching == ("customer_id",)


@pytest.mark.unit
def test_same_name_only_needs_confirmation() -> None:
    match = match_customer(_customer(customer_id=None), _customer(customer_id=None))

    assert match.status == "confirm"
    assert match.needs_confirmation
    assert set(match.missing) == {"customer_id", "inn", "region"}


@pytest.mark.unit
def test_different_name_is_a_different_customer() -> None:
    match = match_customer(_customer(), _customer("ООО «Другая»"))

    assert match.status == "different"
    assert not match.allowed


@pytest.mark.unit
def test_different_confirming_field_blocks_merge() -> None:
    match = match_customer(
        _customer(inn="1650001234"),
        _customer(inn="1650009999"),
    )

    assert match.status == "conflict"
    assert match.conflicting == ("inn",)
    assert not match.allowed


@pytest.mark.unit
def test_conflict_wins_over_matching_field() -> None:
    match = match_customer(
        _customer(inn="1650001234"),
        _customer(inn="1650009999", region="Татарстан"),
    )

    assert match.status == "conflict"


# --- G15-02: матрица поведения слияния ------------------------------------


@pytest.mark.unit
def test_second_file_adds_territory_at_the_end() -> None:
    section = _profile(_territory("T-01", "Площадка А"))
    incoming = _profile(_territory("T-09", "Площадка Б"))

    result = merge_profiles(section, incoming)

    assert [item.territory_id for item in result.section.territories] == ["T-01", "T-02"]
    assert result.added == ["T-02"]
    assert result.changed
    assert result.section.territories[0] is section.territories[0]


@pytest.mark.unit
def test_repeat_merge_does_not_renumber_territories() -> None:
    section = _profile(_territory("T-01", "Площадка А"))
    incoming = _profile(_territory("T-01", "Площадка Б"))
    first = merge_profiles(section, incoming)

    second = merge_profiles(first.section, incoming, on_conflict="skip")

    assert [item.territory_id for item in second.section.territories] == ["T-01", "T-02"]
    assert second.skipped == ["T-02"]
    assert not second.changed


@pytest.mark.unit
def test_different_customer_is_refused() -> None:
    with pytest.raises(MergeError) as exc_info:
        merge_profiles(
            _profile(_territory("T-01", "А")),
            _profile(_territory("T-01", "Б"), customer=_customer("ООО «Другая»")),
        )

    assert "отдельный проект" in str(exc_info.value)


@pytest.mark.unit
def test_name_only_merge_requires_confirmation() -> None:
    section = _profile(_territory("T-01", "А"), customer=_customer(customer_id=None))
    incoming = _profile(_territory("T-09", "Б"), customer=_customer(customer_id=None))

    with pytest.raises(MergeError) as exc_info:
        merge_profiles(section, incoming)

    assert exc_info.value.match is not None
    assert exc_info.value.match.needs_confirmation

    result = merge_profiles(section, incoming, confirm_name_only=True)
    assert result.added == ["T-02"]


@pytest.mark.unit
def test_conflicting_confirming_field_is_refused() -> None:
    section = _profile(_territory("T-01", "А"), customer=_customer(inn="111"))
    incoming = _profile(_territory("T-09", "Б"), customer=_customer(inn="222"))

    with pytest.raises(MergeError) as exc_info:
        merge_profiles(section, incoming)

    assert "inn" in str(exc_info.value)


# --- G15-03: territory_id и порядок ---------------------------------------


@pytest.mark.unit
def test_next_territory_id_skips_used_numbers() -> None:
    section = _profile(
        _territory("T-01", "А"),
        _territory("T-03", "В"),
    )

    assert next_territory_id(section) == "T-02"


@pytest.mark.unit
def test_unique_display_name_appends_number() -> None:
    section = _profile(_territory("T-01", "Площадка"))

    assert unique_display_name(section, "Площадка") == "Площадка (2)"
    assert unique_display_name(section, "Другая") == "Другая"


@pytest.mark.unit
def test_territory_key_uses_normalized_name_and_source() -> None:
    left = _territory("T-01", "ПАО «Татнефть»", source="anketa.xlsx")
    right = _territory("T-02", 'пао "татнефть"', source="  ANKETA.XLSX ")

    assert territory_key(left) == territory_key(right)


# --- G15-04: конфликт территории ------------------------------------------


@pytest.mark.unit
def test_conflict_is_reported_with_existing_id() -> None:
    section = _profile(_territory("T-01", "Площадка"))
    incoming = _profile(_territory("T-09", "площадка"))

    with pytest.raises(MergeConflictError) as exc_info:
        merge_profiles(section, incoming)

    assert [item.territory_id for item in exc_info.value.conflicts] == ["T-01"]


@pytest.mark.unit
def test_replace_keeps_territory_id_and_changes_parameters() -> None:
    section = _profile(_territory("T-01", "Площадка", value=1.0))
    incoming = _profile(_territory("T-09", "Площадка", value=2.0))

    result = merge_profiles(section, incoming, on_conflict="replace")

    assert result.replaced == ["T-01"]
    assert [item.territory_id for item in result.section.territories] == ["T-01"]
    assert result.section.territories[0].parameters[0].value == 2.0


@pytest.mark.unit
def test_rename_adds_copy_with_new_name() -> None:
    section = _profile(_territory("T-01", "Площадка"))
    incoming = _profile(_territory("T-09", "Площадка"))

    result = merge_profiles(section, incoming, on_conflict="rename")

    assert result.renamed == ["T-02"]
    assert result.section.territories[1].display_name == "Площадка (2)"
    assert result.section.territories[0].parameters[0].value == 1.0


@pytest.mark.unit
def test_skip_leaves_profile_unchanged() -> None:
    section = _profile(_territory("T-01", "Площадка"))
    incoming = _profile(_territory("T-09", "Площадка"))

    result = merge_profiles(section, incoming, on_conflict="skip")

    assert result.skipped == ["T-01"]
    assert not result.changed
    assert result.section.territories == section.territories
    assert result.issues


@pytest.mark.unit
def test_resolutions_are_applied_per_territory() -> None:
    section = _profile(_territory("T-01", "А"), _territory("T-02", "Б"))
    incoming = _profile(_territory("T-09", "А", value=3.0), _territory("T-10", "Б"))

    result = merge_profiles(
        section,
        incoming,
        resolutions={0: "replace", 1: "skip"},
    )

    assert result.replaced == ["T-01"]
    assert result.skipped == ["T-02"]
    assert result.section.territories[0].parameters[0].value == 3.0


# --- G15-05: NDA ----------------------------------------------------------


@pytest.mark.unit
def test_nda_profile_is_not_merged_with_open() -> None:
    with pytest.raises(MergeError) as exc_info:
        merge_profiles(
            _profile(_territory("T-01", "А"), nda=False),
            _profile(_territory("T-09", "Б"), nda=True),
        )

    assert "NDA" in str(exc_info.value)


# --- G15-05: исключение и возврат -----------------------------------------


@pytest.mark.unit
def test_exclusion_keeps_territory_and_sets_date() -> None:
    section = _profile(_territory("T-01", "А"), _territory("T-02", "Б"))

    result = exclude_territory(section, "T-02", reason="не в проекте")

    assert [item.territory_id for item in result.section.territories] == ["T-01", "T-02"]
    excluded = result.section.territories[1]
    assert excluded.excluded
    assert excluded.excluded_at is not None
    assert excluded.exclusion_reason == "не в проекте"
    assert excluded.parameters


@pytest.mark.unit
def test_exclusion_accepts_explicit_date() -> None:
    moment = datetime(2026, 5, 1, 12, 0, tzinfo=UTC)

    result = exclude_territory(_profile(_territory("T-01", "А")), "T-01", at=moment)

    assert result.section.territories[0].excluded_at == moment


@pytest.mark.unit
def test_restore_clears_exclusion_flags() -> None:
    section = _profile(_territory("T-01", "А", excluded=True))

    result = restore_territory(section, "T-01")

    restored = result.section.territories[0]
    assert not restored.excluded
    assert restored.excluded_at is None
    assert restored.exclusion_reason is None
    assert restored.territory_id == "T-01"


@pytest.mark.unit
def test_exclusion_of_unknown_territory_is_reported() -> None:
    with pytest.raises(TerritoryNotFoundError):
        exclude_territory(_profile(_territory("T-01", "А")), "T-99")


# --- G15-06: потребители --------------------------------------------------


@pytest.mark.unit
def test_excluded_territory_is_absent_from_scenes_and_summary() -> None:
    section = _profile(
        _territory("T-01", "А"),
        _territory("T-02", "Б", excluded=True),
    )
    world = _world("T-01", "T-02")

    assert [scene.territory_id for scene in active_scenes(world, section)] == ["T-01"]
    assert "T-02" not in project_profile(section).territories
    assert completeness(section).total == 1


@pytest.mark.unit
def test_ensure_scenes_adds_missing_scene() -> None:
    section = _profile(_territory("T-01", "А"), _territory("T-02", "Б"))
    world = _world("T-01")

    updated = ensure_scenes(world, section)

    assert [scene.territory_id for scene in updated.scenes] == ["T-01", "T-02"]
    assert updated.scenes[1].scene_id == "S-02"
    assert updated.scenes[1].status == "missing"
    assert updated.scenes[1].zones == []
    assert updated.scenes[1].terrain.size_m == (100.0, 100.0)


@pytest.mark.unit
def test_ensure_scenes_is_idempotent() -> None:
    section = _profile(_territory("T-01", "А"))
    world = _world("T-01")

    assert ensure_scenes(world, section) == world


@pytest.mark.unit
def test_mark_scene_stale_changes_status_only() -> None:
    scene = _world("T-01").scenes[0]

    mark_scene_stale(scene)

    assert scene.status == "stale"
    assert scene.territory_id == "T-01"
