"""Тесты окна «Имитационная модель» (T19-01…T19-08, G19-01…G19-06).

Проверяется рабочее место словаря: две панели и строки команд, таблица
ключей со статусами, карточка записи, проверка с блокировкой сохранения,
undo/redo одной командой, перестроение мира через словарь и режим «только
чтение». Окно не дублирует пульт симуляции: перестроение не пишет прогон.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QHeaderView

from simorph.core.iml import (
    ImlDocument,
    ImlEntry,
    ImlProfileLink,
    ImlTerritory,
    ImlTransform,
    build_layout_with_iml,
    iml_path,
    load_definition,
)
from simorph.core.models.profile import (
    CustomerSection,
    ProfileParameter,
    ProfileSection,
    TerritorySection,
)
from simorph.core.models.project import ProjectDocument
from simorph.core.repository import save_project
from simorph.core.schema_version import CURRENT_VERSION
from simorph.core.world.status import scene_status
from simorph.settings import ApplicationSettings
from simorph.ui.commands import DocumentStore
from simorph.ui.iml_model import COLUMN_TITLES, COLUMN_WIDTHS, EntryStatus, ImlKeyModel
from simorph.ui.iml_store import ImlDocumentStore
from simorph.ui.iml_view import ImlView
from simorph.ui.json_tree import TreeDensity
from simorph.ui.main_window import IML_KEY, IML_TITLE, MainWindow

#: Ключ, который действительно влияет на раскладку.
WORLD_KEY = "water_bodies_count"

#: Ключ, который не участвует в генерации: статус «не сопоставлено».
MANUAL_KEY = "manual_key"


def _parameter(
    identifier: str,
    projection: str,
    *,
    value: object = 4,
    klass: str | None = "C",
) -> ProfileParameter:
    """Параметр профиля с проекцией; ``klass=None`` не попадает в генерацию."""
    payload: dict[str, object] = {
        "id": identifier,
        "value": value,
        "projection": [projection],
    }
    if klass is not None:
        payload["class"] = klass
    return ProfileParameter.model_validate(payload)


def _territory(
    territory_id: str,
    name: str,
    parameters: list[ProfileParameter],
) -> TerritorySection:
    return TerritorySection(
        territory_id=territory_id,
        display_name=name,
        parameters=parameters,
    )


def two_territories(document: ProjectDocument) -> ProjectDocument:
    """Проект с двумя территориями, параметрами и сценами."""
    profile = ProfileSection(
        schema_version=CURRENT_VERSION,
        customer=CustomerSection(display_name="АО «Тест»"),
        territories=[
            _territory(
                "T-01",
                "Поле",
                [
                    _parameter("П-01", WORLD_KEY, value=1),
                    _parameter("П-02", "wind_speed_mps", value=5, klass="E"),
                    _parameter("П-04", MANUAL_KEY, value=1, klass=None),
                ],
            ),
            _territory("T-02", "Ферма", [_parameter("П-03", WORLD_KEY, value=2)]),
        ],
    )
    scene = document.world.scenes[0]
    scenes = [
        scene.model_copy(
            update={
                "scene_id": "S-01",
                "territory_id": "T-01",
                "layout_hash": None,
                "status": "stale",
            }
        ),
        scene.model_copy(
            update={
                "scene_id": "S-02",
                "territory_id": "T-02",
                "layout_hash": None,
                "status": "stale",
            }
        ),
    ]
    return document.model_copy(
        update={
            "profile": profile,
            "world": document.world.model_copy(update={"scenes": scenes}),
        }
    )


@pytest.fixture
def document(project_document: ProjectDocument) -> ProjectDocument:
    return two_territories(project_document)


@pytest.fixture
def store(document: ProjectDocument) -> DocumentStore:
    return DocumentStore(document)


@pytest.fixture
def view(
    qtbot: object,
    store: DocumentStore,
    isolated_settings: ApplicationSettings,
) -> Iterator[ImlView]:
    created = ImlView(store, isolated_settings)
    qtbot.addWidget(created)  # type: ignore[attr-defined]
    yield created
    created.dispose()


@pytest.fixture
def window(qtbot: object, isolated_settings: ApplicationSettings) -> MainWindow:
    created = MainWindow(isolated_settings)
    created.confirmations_enabled = False
    qtbot.addWidget(created)  # type: ignore[attr-defined]
    return created


# --- G19-01: каркас окна и переключение территории ------------------------


@pytest.mark.ui
def test_window_has_table_form_and_command_rows(view: ImlView) -> None:
    assert view.table.model() is view.model
    assert view.table.model().columnCount() == 6
    assert view.form is not None
    assert view._territory_combo.count() == 2
    assert view._id_label.text().startswith("iml_id:")
    assert view._hash_label.text().startswith("хэш:")
    assert view._search_edit is not None
    assert view._save_button.text() == "Сохранить"
    assert view._rebuild_button.text() == "Перестроить мир"
    assert "ключей" in view.summary_text


@pytest.mark.ui
def test_territory_switches_without_restart(view: ImlView) -> None:
    assert view.territory_id == "T-01"

    assert view.select_territory("T-02")

    assert view.territory_id == "T-02"
    definition = view.definition("T-02")
    assert definition is not None
    assert view.model.rowCount() == len(definition.entries)
    assert {view.model.entry_at(row).key for row in range(view.model.rowCount())} == set(
        definition.keys
    )
    assert view.document.territory("T-02") is not None


# --- G19-02: все ключи и статусы ------------------------------------------


@pytest.mark.ui
def test_table_shows_all_keys_with_status(view: ImlView) -> None:
    definition = view.definition()
    assert definition is not None
    assert view.model.rowCount() == len(definition.entries)

    statuses = {
        view.model.entry_at(row).key: view.model.status_at(row)
        for row in range(view.model.rowCount())
    }
    assert statuses[WORLD_KEY] is EntryStatus.MATCHED
    assert statuses[MANUAL_KEY] is EntryStatus.UNMATCHED
    assert view.model.counts()[EntryStatus.MATCHED] >= 1


@pytest.mark.ui
def test_key_table_columns_are_resizable(view: ImlView) -> None:
    header = view.table.header()

    assert header.sectionsMovable()
    for column in range(len(COLUMN_TITLES)):
        assert header.sectionResizeMode(column) is QHeaderView.ResizeMode.Interactive
        assert header.sectionSize(column) == COLUMN_WIDTHS[column]


@pytest.mark.ui
def test_errors_mark_key_and_field(view: ImlView) -> None:
    broken = ImlEntry(
        key="bad.key",
        profile=ImlProfileLink(parameter_id="П-404"),
        rule="derived",
    )
    assert view.store.set_entry("T-01", broken)

    assert view.model.status_at(view.model.row_for_key("bad.key")) is EntryStatus.ERROR
    paths = {item.path for item in view.issues}
    assert "entries.bad.key.profile.parameter_id" in paths


@pytest.mark.ui
def test_filter_narrows_table_by_key(view: ImlView) -> None:
    view._search_edit.setText("manual")

    assert view.model.rowCount() == 1
    assert view.model.entry_at(0).key == MANUAL_KEY

    view._search_edit.setText("")
    assert view.model.rowCount() > 1


@pytest.mark.ui
def test_compact_density_keeps_key_and_status(view: ImlView) -> None:
    view.set_density(TreeDensity.COMPACT)

    assert view.table.isColumnHidden(1)
    assert view.table.isColumnHidden(4)
    assert not view.table.isColumnHidden(0)
    assert not view.table.isColumnHidden(5)


@pytest.mark.ui
def test_density_switcher_changes_rows_and_syncs(view: ImlView) -> None:
    assert view.density_box.count() == len(TreeDensity)
    assert view.density_box.currentData() == TreeDensity.NORMAL.value

    index = view.density_box.findData(TreeDensity.COMPACT.value)
    view.density_box.setCurrentIndex(index)

    assert view.table.isColumnHidden(2)
    assert view.density_box.currentData() == TreeDensity.COMPACT.value

    view.set_density(TreeDensity.DETAILED)
    assert view.density_box.currentData() == TreeDensity.DETAILED.value
    assert not view.table.isColumnHidden(2)


@pytest.mark.ui
def test_sorting_by_status_puts_errors_first(view: ImlView) -> None:
    broken = ImlEntry(
        key="aaa.broken",
        profile=ImlProfileLink(parameter_id="П-404"),
        rule="derived",
    )
    assert view.store.set_entry("T-01", broken)

    view.sort_by_column(5, descending=False)

    assert view.model.entry_at(0).key == "aaa.broken"
    assert view.model.status_at(0) is EntryStatus.ERROR


@pytest.mark.perf
def test_thousand_keys_filter_fast() -> None:
    entries = [ImlEntry(key=f"key.{index:04d}", rule="manual") for index in range(1000)]
    model = ImlKeyModel()
    model.set_territory(ImlTerritory(territory_id="T-01", entries=entries))

    started = time.perf_counter()
    model.set_filter("key.0500")
    elapsed_ms = (time.perf_counter() - started) * 1000

    assert model.rowCount() == 1
    assert model.entry_at(0).key == "key.0500"
    assert elapsed_ms < 200


# --- G19-03: правка записи и проверка -------------------------------------


@pytest.mark.ui
def test_edit_is_one_undo_command(view: ImlView) -> None:
    assert view.select_key(WORLD_KEY)
    definition = view.definition()
    assert definition is not None
    before = definition.entry(WORLD_KEY)
    assert before is not None

    view.form.note_edit.setText("новое примечание")
    assert view.apply_form()

    changed = view.definition()
    assert changed is not None
    assert changed.entry(WORLD_KEY) is not None
    assert changed.entry(WORLD_KEY).note == "новое примечание"  # type: ignore[union-attr]
    assert view.store.stack.count() == 1

    view.undo()
    reverted = view.definition()
    assert reverted is not None
    assert reverted.entry(WORLD_KEY) is not None
    assert reverted.entry(WORLD_KEY).note == before.note  # type: ignore[union-attr]

    view.redo()
    again = view.definition()
    assert again is not None
    assert again.entry(WORLD_KEY) is not None
    assert again.entry(WORLD_KEY).note == "новое примечание"  # type: ignore[union-attr]


@pytest.mark.ui
def test_save_writes_definition(view: ImlView, tmp_path: Path) -> None:
    view.set_project_path(tmp_path / "project.json")
    assert view.select_key(WORLD_KEY)
    view.form.note_edit.setText("сохранённое")
    assert view.apply_form()

    assert view.save()

    path = iml_path(tmp_path, "project")
    assert path.exists()
    loaded = load_definition(path)
    assert loaded.document.definition("T-01").entry(WORLD_KEY).note == "сохранённое"  # type: ignore[union-attr]


@pytest.mark.ui
def test_invalid_edit_blocks_save(view: ImlView, tmp_path: Path) -> None:
    view.set_project_path(tmp_path / "project.json")
    broken = ImlEntry(
        key="bad.key",
        profile=ImlProfileLink(parameter_id="П-404"),
        rule="derived",
    )
    assert view.store.set_entry("T-01", broken)

    assert view.save() is False

    assert not iml_path(tmp_path, "project").exists()
    assert "заблокировано" in view.status_text
    assert any(item.path == "entries.bad.key.profile.parameter_id" for item in view.check())


@pytest.mark.ui
def test_nda_definition_outside_protected_directory_blocks_save(
    qtbot: object,
    store: DocumentStore,
    isolated_settings: ApplicationSettings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    nda_profile = store.document.profile.model_copy(update={"nda": True})
    nda_document = store.document.model_copy(update={"profile": nda_profile})
    nda_store = DocumentStore(nda_document)
    view = ImlView(nda_store, isolated_settings)
    qtbot.addWidget(view)  # type: ignore[attr-defined]
    try:
        protected = tmp_path / "protected"
        protected.mkdir()
        monkeypatch.setenv("SIMORPH_NDA_ROOTS", str(protected))
        view.set_project_path(tmp_path / "project.json")

        assert any(item.path == "iml.path" for item in view.check())
        assert view.save() is False
        assert not iml_path(tmp_path, "project").exists()

        view.set_project_path(protected / "project.json")
        assert view.save()
        assert iml_path(protected, "project").exists()
    finally:
        view.dispose()


# --- G19-04: перестроение мира --------------------------------------------


@pytest.mark.ui
def test_rebuild_uses_dictionary_and_saves_definition(
    window: MainWindow,
    document: ProjectDocument,
    tmp_path: Path,
) -> None:
    target = tmp_path / "project.json"
    save_project(document, target, make_backup=False)
    assert window.open_project(target, confirm=False)
    assert window.open_iml("T-01") >= 0

    view = window.iml_view
    assert view is not None
    scene = window.store.document.world.scene_for("T-01")
    assert scene is not None
    before = scene.layout_hash
    entry = view.definition().entry(WORLD_KEY)
    assert entry is not None
    updated = entry.model_copy(
        update={"transform": ImlTransform(op="scale", params={"factor": 3.0})}
    )
    assert view.store.set_entry("T-01", updated)

    assert view.rebuild_world()

    after = window.store.document.world.scene_for("T-01")
    assert after is not None
    assert after.layout_hash != before
    assert after.status == "actual"
    assert iml_path(tmp_path, "project").exists()
    assert not (tmp_path / "run.sqlite").exists()
    assert window.tabs.index_of("simulation") == -1


@pytest.mark.ui
def test_rebuild_keeps_scene_actual_and_changes_layout(
    window: MainWindow,
    document: ProjectDocument,
    tmp_path: Path,
) -> None:
    target = tmp_path / "project.json"
    save_project(document, target, make_backup=False)
    assert window.open_project(target, confirm=False)
    assert window.open_iml("T-01") >= 0

    view = window.iml_view
    assert view is not None
    entry = view.definition().entry(WORLD_KEY)
    assert entry is not None
    updated = entry.model_copy(
        update={"transform": ImlTransform(op="count", params={"min": 2, "max": 5})}
    )
    assert view.store.set_entry("T-01", updated)
    assert view.rebuild_world()

    stored = window.store.document
    scene = stored.world.scene_for("T-01")
    definition = view.definition("T-01")
    assert scene is not None and definition is not None
    assert scene_status(scene, stored.world, stored.profile, definition) == "actual"
    assert "сцена: actual" in view._state_label.text()

    layout = build_layout_with_iml(stored.world, stored.profile, definition, territory_id="T-01")
    assert len(layout.by_category("water")) == 2


# --- G20-01…G20-04: экспорт определения из окна ---------------------------


@pytest.mark.ui
def test_export_writes_markdown(
    window: MainWindow,
    document: ProjectDocument,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "project.json"
    save_project(document, target, make_backup=False)
    assert window.open_project(target, confirm=False)
    assert window.open_iml("T-01") >= 0
    out = tmp_path / "project.iml.md"
    monkeypatch.setattr(
        "simorph.ui.main_window.QFileDialog.getSaveFileName",
        lambda *_args, **_kwargs: (str(out), "Markdown (*.md)"),
    )

    window._export_iml("T-01")

    assert out.exists()
    text = out.read_text(encoding="utf-8")
    assert "| Ключ |" in text
    assert WORLD_KEY in text
    assert "## Сводка" in text
    assert "экспортировано: project.iml.md" in window.status_text


@pytest.mark.ui
def test_export_model_writes_every_territory(
    window: MainWindow,
    document: ProjectDocument,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "project.json"
    save_project(document, target, make_backup=False)
    assert window.open_project(target, confirm=False)
    assert window.open_iml("T-01") >= 0
    out = tmp_path / "model.iml.md"
    monkeypatch.setattr(
        "simorph.ui.main_window.QFileDialog.getSaveFileName",
        lambda *_args, **_kwargs: (str(out), "Markdown (*.md)"),
    )

    window._export_iml_model()

    assert out.exists()
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# Имитационная модель")
    assert "## Территория T-01" in text
    assert "## Территория T-02" in text
    assert "## Сводка по модели" in text
    assert WORLD_KEY in text
    assert "экспортировано: model.iml.md" in window.status_text


@pytest.mark.ui
def test_export_model_request_has_its_own_button(view: ImlView) -> None:
    calls: list[bool] = []
    view.export_model_requested.connect(lambda: calls.append(True))

    view.request_export_model()

    assert calls == [True]
    assert view._export_model_button.text() == "Экспорт всей ИМ…"


@pytest.mark.ui
def test_export_nda_definition_is_refused_outside_root(
    window: MainWindow,
    document: ProjectDocument,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    nda = document.model_copy(update={"profile": document.profile.model_copy(update={"nda": True})})
    target = tmp_path / "project.json"
    save_project(nda, target, make_backup=False)
    assert window.open_project(target, confirm=False)
    assert window.open_iml("T-01") >= 0
    out = tmp_path / "leak.md"
    monkeypatch.setattr(
        "simorph.ui.main_window.QFileDialog.getSaveFileName",
        lambda *_args, **_kwargs: (str(out), "Markdown (*.md)"),
    )
    shown: list[str] = []
    monkeypatch.setattr(
        "simorph.ui.main_window.QMessageBox.warning",
        lambda _parent, _title, text: shown.append(text),
    )

    window._export_iml("T-01")

    assert shown
    assert not out.exists()


# --- G19-05: открытие из раздела и меню территории ------------------------


@pytest.mark.ui
def test_opens_from_world_section(window: MainWindow) -> None:
    window.open_section("world")

    window.action_iml.trigger()

    assert window.tabs.current_key() == IML_KEY
    index = window.tabs.currentIndex()
    assert window.tabs.tabText(index) == IML_TITLE
    assert window.iml_view is not None


@pytest.mark.ui
def test_world_and_profile_menus_open_iml(window: MainWindow) -> None:
    world_menu = window.context_menu_for(window.tree_model.node_for_path("world.scenes.0"))
    assert world_menu is not None
    world_menu.actions()[1].trigger()
    assert window.tabs.current_key() == IML_KEY
    assert window.iml_view is not None
    assert window.iml_view.territory_id == "T-01"

    window.tabs.close_editor(IML_KEY, confirm=False)
    profile_menu = window.context_menu_for(window.tree_model.node_for_path("profile.territories.0"))
    assert profile_menu is not None
    profile_menu.actions()[2].trigger()
    assert window.tabs.current_key() == IML_KEY


# --- G19-06: только чтение и клавиатура -----------------------------------


@pytest.mark.ui
def test_read_only_disables_editing_but_keeps_view(view: ImlView) -> None:
    view.set_read_only(True)

    assert view.read_only
    assert not view._add_button.isEnabled()
    assert not view._remove_button.isEnabled()
    assert not view._save_button.isEnabled()
    assert not view._rebuild_button.isEnabled()
    assert view._check_button.isEnabled()
    assert view._export_button.isEnabled()

    assert view.model.rowCount() > 0
    assert view.select_key(WORLD_KEY)
    assert view.add_entry() is False
    assert view.apply_form() is False
    assert view.save() is False
    assert view.rebuild_world() is False


@pytest.mark.ui
def test_shortcuts_cover_window_actions(view: ImlView) -> None:
    sequences = {shortcut.key().toString() for shortcut in view.findChildren(QShortcut)}

    assert {"F2", "F5", "Ctrl+S", "Ctrl+E"} <= sequences


# --- T19-03: документ определения -----------------------------------------


@pytest.mark.unit
def test_iml_store_undo_restores_previous_document() -> None:
    original = ImlDocument(
        schema_version="1.0",
        iml_id="IML-T-09-0001",
        territories=[
            ImlTerritory(
                territory_id="T-09",
                entries=[ImlEntry(key="a.key", rule="manual")],
            )
        ],
    )
    store = ImlDocumentStore(original)
    changed = original.model_copy(
        update={
            "territories": [
                original.territories[0].model_copy(
                    update={"entries": [ImlEntry(key="b.key", rule="manual")]}
                )
            ]
        }
    )

    store.set_document(changed)

    assert store.document.territories[0].keys == ["b.key"]
    assert store.can_undo()

    store.undo()

    assert store.document.territories[0].keys == ["a.key"]
    assert not store.can_undo()
