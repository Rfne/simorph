"""Тесты реестра профилей заказчика и источника импорта (T3-01, FR-PRF-01).

Реестр — второй входной формат: заказчик присылает не 75 параметров, а
список профилей объектов с вложенными разделами. Тесты фиксируют, что
конвертация детерминирована, значения попадают в параметры по ``field_map``,
а неизвестные разделы не теряются.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from simorph.core.profile.import_source import load_import_source, load_import_source_text
from simorph.core.profile.registry import (
    is_registry_payload,
    parse_registry,
    registry_to_section,
    territory_from_registry,
)


def _profile(
    profile_id: str,
    name: str,
    *,
    area: float = 12.5,
    relief: str = "flat",
    size: int = 240,
) -> dict[str, object]:
    return {
        "profile_id": profile_id,
        "name_mock": name,
        "asset_type": "refinery",
        "prototype_hint": "крупный НПЗ",
        "identification": {
            "production_class": "continuous",
            "work_mode": "continuous_24_7",
            "digitalization": ["АСУ ТП", "ТОиР"],
        },
        "territory": {
            "area_km2": area,
            "perimeter_km": 22.0,
            "shape": "multi_contour",
            "relief": relief,
            "water_bodies": ["2 пруда-испарителя", "1 канал"],
            "segments": ["установки", "товарный парк"],
            "coverage": ["асфальт", "щебень"],
            "magistrals_km": 60.0,
            "vegetation": "газоны",
            "buildings": "60 зданий, этажерки до 90 м",
        },
        "objects": {
            "registry_size": size,
            "classes": {"tank_rvs": 60, "column": 210},
            "criticality": "категории 1–4, 120 объектов категории 1",
            "dynamics": "непрерывное движение сред",
        },
        "tasks": {"patrol_interval_h": 4, "false_alarm_share_max": 0.08},
        "fleet": {
            "nrtk": 4,
            "uav": 6,
            "stations": 4,
            "battery_wh": 2400,
            "comm": ["Wi-Fi 6", "LTE"],
        },
        "environment": {"climate": "умеренно континентальный", "wind_ms": [0, 22]},
        "organization": {"source_data_quality": "высокое: BIM"},
        "completeness_estimate": {"kappa": 0.59, "kappa_plus": 0.79},
        "arrays_enabled": ["Д-01", "Д-02"],
    }


def _registry(profiles: list[dict[str, object]] | None = None) -> dict[str, object]:
    return {
        "schema": "customer-profile-registry/mock",
        "schema_version": "1.0.0",
        "customer": {
            "display_name": "ПАО «Татнефть»",
            "customer_id": "CUST-TATNEFT-MOCK",
            "region": "Республика Татарстан",
            "sector": ["нефтегаз"],
        },
        "profiles": profiles if profiles is not None else [_profile("P-01", "НПЗ")],
        "field_map": {
            "identification.production_class": "П-03",
            "territory.area_km2": "П-06",
            "territory.perimeter_km": "П-06",
            "territory.relief": "П-08",
            "territory.water_bodies": "П-09",
            "territory.buildings": "П-14, П-16",
            "objects.registry_size": "П-15",
            "objects.criticality": "П-17",
            "tasks.patrol_interval_h": "П-26",
            "tasks.false_alarm_share_max": "П-31",
            "fleet.battery_wh": "П-52",
            "fleet.comm": "П-53",
            "environment.climate": "П-57",
            "organization.source_data_quality": "П-73",
        },
    }


def test_registry_payload_is_detected() -> None:
    assert is_registry_payload(_registry())
    assert not is_registry_payload({"schema_version": "1.1", "territories": []})
    assert not is_registry_payload([1, 2, 3])


def test_parse_registry_reads_customer_and_profiles() -> None:
    registry = parse_registry(_registry([_profile("P-01", "НПЗ"), _profile("P-02", "ЦПС")]))

    assert registry.customer.display_name == "ПАО «Татнефть»"
    assert registry.customer.customer_id == "CUST-TATNEFT-MOCK"
    assert registry.customer.region == "Республика Татарстан"
    assert [item.profile_id for item in registry.profiles] == ["P-01", "P-02"]
    assert registry.profile("P-02").display_name == "ЦПС"
    assert registry.profile("нет") is None
    assert registry.field_map["objects.registry_size"] == "П-15"
    assert registry.issues == []


def test_parse_registry_keeps_bad_records_as_warnings() -> None:
    payload = _registry([{"profile_id": "P-01"}, "строка"])
    registry = parse_registry(payload)

    assert registry.profiles == []
    assert len(registry.issues) == 2
    assert all(item.severity.value == "warning" for item in registry.issues)


def test_parse_registry_without_field_map_warns() -> None:
    payload = _registry()
    payload["field_map"] = {}
    registry = parse_registry(payload)

    assert registry.field_map == {}
    assert any(item.path == "field_map" for item in registry.issues)


def test_customer_section_carries_unknown_fields() -> None:
    registry = parse_registry(_registry())
    section = registry.customer.to_section()

    assert section.display_name == "ПАО «Татнефть»"
    assert section.customer_id == "CUST-TATNEFT-MOCK"
    assert section.region == "Республика Татарстан"
    assert section.extra["sector"] == ["нефтегаз"]


def test_territory_from_registry_maps_fields_to_parameters() -> None:
    registry = parse_registry(_registry())
    territory = territory_from_registry(
        registry.profiles[0],
        field_map=registry.field_map,
        territory_id="T-01",
        source="registry.json",
    )

    assert len(territory.parameters) == 75
    assert [item.id for item in territory.parameters][:2] == ["П-01", "П-02"]
    by_id = {item.id: item for item in territory.parameters}
    assert by_id["П-03"].value == "continuous"
    assert by_id["П-06"].value == 12.5
    assert by_id["П-08"].range == (0.0, 8.0)
    assert by_id["П-09"].value == 3.0
    assert by_id["П-15"].value == 240.0
    assert by_id["П-17"].value == 1.0
    assert by_id["П-26"].value == 240.0
    assert by_id["П-31"].value == 8.0
    assert by_id["П-52"].value == 2400.0
    assert by_id["П-53"].value == "wifi6"
    assert by_id["П-57"].value == "continental"
    assert by_id["П-73"].value == "high"
    assert territory.source == "registry.json"
    assert territory.extra["registry_profile_id"] == "P-01"
    assert territory.extra["registry_arrays_enabled"] == ["Д-01", "Д-02"]


def test_territory_range_from_registry_is_ordered() -> None:
    registry = parse_registry(_registry())
    territory = territory_from_registry(
        registry.profiles[0],
        field_map=registry.field_map,
        territory_id="T-01",
    )
    by_id = {item.id: item for item in territory.parameters}

    assert by_id["П-16"].range == (60.0, 90.0)
    assert by_id["П-16"].range[0] <= by_id["П-16"].range[1]


def test_registry_to_section_selects_profiles_and_numbering() -> None:
    registry = parse_registry(_registry([_profile("P-01", "НПЗ"), _profile("P-02", "ЦПС")]))

    section = registry_to_section(registry, profile_ids=["P-02"], source="registry.json")

    assert section.customer.display_name == "ПАО «Татнефть»"
    assert [item.territory_id for item in section.territories] == ["T-01"]
    assert section.territories[0].display_name == "ЦПС"


def test_registry_to_section_accepts_territory_ids() -> None:
    registry = parse_registry(_registry([_profile("P-01", "НПЗ")]))

    section = registry_to_section(
        registry,
        territory_ids={"P-01": "T-07"},
    )

    assert section.territories[0].territory_id == "T-07"


def test_load_import_source_reads_registry(tmp_path: Path) -> None:
    target = tmp_path / "registry.json"
    target.write_text(json.dumps(_registry(), ensure_ascii=False), encoding="utf-8")

    source = load_import_source(target)

    assert source.kind == "registry"
    assert source.format_title == "реестр профилей заказчика"
    assert source.territory_count == 1
    assert source.parameter_count == 75
    assert [entry.key for entry in source.entries] == ["T-01"]
    assert source.entries[0].note.startswith("реестр P-01")


def test_load_import_source_reads_profile_text() -> None:
    payload = {
        "schema_version": "1.1",
        "customer": {"display_name": "АО «Ромашка»"},
        "territories": [
            {
                "territory_id": "T-01",
                "display_name": "Площадка",
                "parameters": [{"id": "П-01", "value": "x", "class": "N"}],
            }
        ],
    }

    source = load_import_source_text(json.dumps(payload, ensure_ascii=False))

    assert source.kind == "profile"
    assert source.format_title == "профиль Симурфа"
    assert source.customer.display_name == "АО «Ромашка»"
    assert source.entries[0].parameter_count == 1
    assert source.build(["T-01"]).territories[0].display_name == "Площадка"


def test_import_source_build_filters_territories() -> None:
    payload = _registry([_profile("P-01", "НПЗ"), _profile("P-02", "ЦПС")])
    source = load_import_source_text(json.dumps(payload, ensure_ascii=False))

    assert [item.territory_id for item in source.build().territories] == ["T-01", "T-02"]
    assert [item.territory_id for item in source.build(["T-02"]).territories] == ["T-02"]
    assert source.build([]).territories == []


def test_import_source_rejects_broken_json() -> None:
    from simorph.core.profile.importing import JsonPositionError

    with pytest.raises(JsonPositionError):
        load_import_source_text("{")
