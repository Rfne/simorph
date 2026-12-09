"""Тесты мастера импорта профиля (FR-PRF-01).

Мастер — единственный путь импорта из интерфейса: он показывает формат,
заказчика, территории и задание до записи в проект. Тесты проверяют
разбор обоих форматов, отметку территорий и перенос заказчика.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from simorph.core.factory import build_profile
from simorph.core.models.profile import ProfileSection
from simorph.core.schema_version import CURRENT_VERSION
from simorph.settings import ApplicationSettings
from simorph.ui.import_wizard import ImportWizard


def _registry_payload() -> dict[str, object]:
    return {
        "schema": "customer-profile-registry/mock",
        "customer": {
            "display_name": "ПАО «Татнефть»",
            "customer_id": "CUST-TATNEFT-MOCK",
            "region": "Республика Татарстан",
        },
        "profiles": [
            {
                "profile_id": "P-01",
                "name_mock": "НПЗ",
                "asset_type": "refinery",
                "territory": {"area_km2": 15.0, "relief": "flat"},
            },
            {
                "profile_id": "P-02",
                "name_mock": "ЦПС",
                "asset_type": "gathering",
                "territory": {"area_km2": 3.0, "relief": "hilly"},
            },
        ],
        "field_map": {
            "territory.area_km2": "П-06",
            "territory.relief": "П-08",
        },
    }


def _profile_payload() -> dict[str, object]:
    return {
        "schema_version": CURRENT_VERSION,
        "customer": {"display_name": "АО «Ромашка»"},
        "territories": [
            {
                "territory_id": "T-01",
                "display_name": "Площадка",
                "parameters": [{"id": "П-01", "value": "x", "class": "N"}],
            },
            {
                "territory_id": "T-02",
                "display_name": "Склад",
                "parameters": [{"id": "П-01", "value": "y", "class": "N"}],
            },
        ],
    }


def _write(tmp_path: Path, name: str, payload: dict[str, object]) -> Path:
    target = tmp_path / name
    target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return target


@pytest.fixture
def demo_profile() -> ProfileSection:
    return build_profile()


@pytest.mark.ui
def test_wizard_starts_empty(
    qtbot: object, demo_profile: ProfileSection, isolated_settings: ApplicationSettings
) -> None:
    wizard = ImportWizard(settings=isolated_settings, current=demo_profile)
    qtbot.addWidget(wizard)  # type: ignore[attr-defined]

    assert wizard.tabs.count() == 3
    assert [wizard.tabs.tabText(i) for i in range(3)] == ["Файл", "Территории", "Выполнить"]
    assert wizard.source is None
    assert wizard.section is None
    assert wizard.summary_text == "файл не выбран"
    assert wizard.plan_text == ""


@pytest.mark.ui
def test_wizard_loads_registry_and_marks_all(
    qtbot: object,
    demo_profile: ProfileSection,
    isolated_settings: ApplicationSettings,
    tmp_path: Path,
) -> None:
    wizard = ImportWizard(settings=isolated_settings, current=demo_profile)
    qtbot.addWidget(wizard)  # type: ignore[attr-defined]
    source = _write(tmp_path, "registry.json", _registry_payload())

    assert wizard.load(source)

    assert wizard.source is not None
    assert wizard.source.kind == "registry"
    assert wizard.territory_table.rowCount() == 2
    assert wizard.selected_keys == ["T-01", "T-02"]
    assert wizard.section is not None
    assert [item.territory_id for item in wizard.section.territories] == ["T-01", "T-02"]
    assert "реестр профилей заказчика" in wizard.summary_text
    assert wizard.tabs.currentIndex() == 1


@pytest.mark.ui
def test_wizard_selection_filters_territories(
    qtbot: object,
    demo_profile: ProfileSection,
    isolated_settings: ApplicationSettings,
    tmp_path: Path,
) -> None:
    wizard = ImportWizard(settings=isolated_settings, current=demo_profile)
    qtbot.addWidget(wizard)  # type: ignore[attr-defined]
    wizard.load(_write(tmp_path, "registry.json", _registry_payload()))

    wizard.set_selection(["T-02"])

    assert wizard.selected_keys == ["T-02"]
    section = wizard.section
    assert section is not None
    assert [item.display_name for item in section.territories] == ["ЦПС"]
    assert "T-02" in wizard.plan_text
    assert "T-01" not in wizard.plan_text.split("территорий к импорту")[1]


@pytest.mark.ui
def test_wizard_transfers_customer_from_registry(
    qtbot: object,
    demo_profile: ProfileSection,
    isolated_settings: ApplicationSettings,
    tmp_path: Path,
) -> None:
    wizard = ImportWizard(settings=isolated_settings, current=demo_profile)
    qtbot.addWidget(wizard)  # type: ignore[attr-defined]
    wizard.load(_write(tmp_path, "registry.json", _registry_payload()))

    assert wizard.transfer_customer
    override = wizard.customer_override
    assert override is not None
    assert override.display_name == "ПАО «Татнефть»"
    assert override.customer_id == "CUST-TATNEFT-MOCK"
    assert "→" in wizard.plan_text

    wizard.set_transfer_customer(False)

    assert wizard.customer_override is None


@pytest.mark.ui
def test_wizard_keeps_real_customer_by_default(
    qtbot: object, isolated_settings: ApplicationSettings, tmp_path: Path
) -> None:
    current = build_profile().model_copy(
        update={
            "customer": build_profile().customer.model_copy(
                update={"display_name": "АО «Свой»", "customer_id": "CUST-OWN"}
            )
        }
    )
    wizard = ImportWizard(settings=isolated_settings, current=current)
    qtbot.addWidget(wizard)  # type: ignore[attr-defined]
    wizard.load(_write(tmp_path, "registry.json", _registry_payload()))

    assert not wizard.transfer_customer
    assert wizard.customer_override is None
    assert "заказчик проекта остаётся" in wizard.plan_text


@pytest.mark.ui
def test_wizard_reads_profile_format(
    qtbot: object,
    demo_profile: ProfileSection,
    isolated_settings: ApplicationSettings,
    tmp_path: Path,
) -> None:
    wizard = ImportWizard(settings=isolated_settings, current=demo_profile)
    qtbot.addWidget(wizard)  # type: ignore[attr-defined]

    assert wizard.load(_write(tmp_path, "profile.json", _profile_payload()))

    assert wizard.source is not None
    assert wizard.source.kind == "profile"
    assert wizard.selected_keys == ["T-01", "T-02"]
    wizard.set_selection(["T-02"])
    section = wizard.section
    assert section is not None
    assert [item.territory_id for item in section.territories] == ["T-02"]


@pytest.mark.ui
def test_wizard_reports_broken_file(
    qtbot: object,
    demo_profile: ProfileSection,
    isolated_settings: ApplicationSettings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shown: list[str] = []
    monkeypatch.setattr(
        "simorph.ui.import_wizard.QMessageBox.warning",
        lambda _parent, _title, text: shown.append(text),
    )
    wizard = ImportWizard(settings=isolated_settings, current=demo_profile)
    qtbot.addWidget(wizard)  # type: ignore[attr-defined]
    target = tmp_path / "broken.json"
    target.write_text("{", encoding="utf-8")

    assert not wizard.load(target)
    assert wizard.source is None
    assert shown
