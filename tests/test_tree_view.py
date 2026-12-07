"""Тесты дерева, контекстных меню и имени проекта (T16-01…T16-08, G16-01…G16-07).

Проверяется то, что видит пользователь: одна колонка «Объект» с направляющими,
состав «Профиля» и «Мира», меню разделов и территорий, двойной щелчок,
подстановка имени проекта и подпись «Тестовые миссии».
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QStyleOptionViewItem

from simorph.core.mission.validation import exercise_issues
from simorph.core.models.profile import (
    CustomerSection,
    ProfileParameter,
    ProfileSection,
    TerritorySection,
)
from simorph.core.models.project import ProjectDocument
from simorph.core.naming import (
    NO_NAME,
    NO_TERRITORIES_NOTE,
    apply_default_name,
    default_project_name,
    has_no_active_territories,
    is_default_name,
)
from simorph.core.profile.spec import BLOCK_TITLES
from simorph.core.repository import load_project
from simorph.core.schema_version import CURRENT_VERSION
from simorph.settings import ApplicationSettings
from simorph.ui.json_editor import JsonEditor
from simorph.ui.json_tree import (
    CHEVRON_WIDTH,
    DENSITY_HEIGHT,
    DENSITY_TITLES,
    INDENT_WIDTH,
    ROW_MARGIN,
    JsonTreeView,
    TreeDensity,
    chevron_rect,
)
from simorph.ui.main_window import (
    IML_KEY,
    SCENE_KEY,
    SECTION_TITLES,
    SIMULATION_KEY,
    MainWindow,
)
from simorph.ui.profile_editor import ProfileEditor
from simorph.ui.section_editor import SectionEditor
from simorph.ui.tree_model import (
    EXCLUDED_ROLE,
    LABEL_ROLE,
    STATUS_ROLE,
    VALUE_ROLE,
    WORLD_LETTERS,
)


@pytest.fixture
def window(qtbot: object, isolated_settings: ApplicationSettings) -> Iterator[MainWindow]:
    """Окно без модальных вопросов; 3D-вид освобождается после теста."""
    created = MainWindow(isolated_settings)
    created.confirmations_enabled = False
    qtbot.addWidget(created)  # type: ignore[attr-defined]
    yield created
    view = created.scene_view
    if view is not None:
        view.dispose()


def _territory(
    territory_id: str,
    name: str,
    *,
    excluded: bool = False,
    parameters: list[dict[str, object]] | None = None,
) -> TerritorySection:
    return TerritorySection(
        territory_id=territory_id,
        display_name=name,
        excluded=excluded,
        parameters=[ProfileParameter.model_validate(item) for item in parameters or []],
    )


def _document(
    document: ProjectDocument,
    territories: list[TerritorySection],
    *,
    customer: str = "АО «Заказчик»",
) -> ProjectDocument:
    profile = ProfileSection(
        schema_version=CURRENT_VERSION,
        customer=CustomerSection(display_name=customer),
        territories=territories,
    )
    return document.model_copy(update={"profile": profile})


def _action_texts(menu: object) -> list[str]:
    return [action.text() for action in menu.actions()]  # type: ignore[attr-defined]


# --- G16-01: одна колонка, направляющие, плотности -----------------------


@pytest.mark.ui
def test_tree_has_single_object_column(window: MainWindow) -> None:
    model = window.tree_model

    assert model.columnCount() == 1
    assert model.HEADERS == ("Объект",)
    assert model.headerData(0, Qt.Orientation.Horizontal) == "Объект"


@pytest.mark.ui
def test_view_uses_guides_instead_of_indentation(window: MainWindow) -> None:
    view = window.tree_view

    assert isinstance(view, JsonTreeView)
    assert view.indentation() == 0
    assert view.rootIsDecorated() is False
    assert view.alternatingRowColors() is False


@pytest.mark.ui
def test_value_is_drawn_in_the_same_row(window: MainWindow) -> None:
    index = window.tree_model.index_for_path("world.seed")

    assert index.isValid()
    assert index.column() == 0
    assert index.data(LABEL_ROLE) == "seed"
    assert index.data(VALUE_ROLE) == "42"


@pytest.mark.unit
def test_density_titles_are_compact_normal_detailed() -> None:
    assert [DENSITY_TITLES[density] for density in TreeDensity] == [
        "Компактный",
        "Обычный",
        "Подробный",
    ]
    assert DENSITY_HEIGHT[TreeDensity.COMPACT] < DENSITY_HEIGHT[TreeDensity.NORMAL]


@pytest.mark.ui
def test_density_switches_without_rebuilding_model(window: MainWindow) -> None:
    model = window.tree_model
    root_before = model.node_for_path("")
    rows_before = model.rowCount()
    assert window.open_section("world") == 0
    editor = window.tabs.widget(0)
    assert isinstance(editor, SectionEditor)
    assert window.tree_density is TreeDensity.NORMAL

    window._density_box.setCurrentIndex(window._density_box.findData("detailed"))

    assert window.tree_density is TreeDensity.DETAILED
    assert editor.view.density is TreeDensity.DETAILED
    assert model.node_for_path("") is root_before
    assert model.rowCount() == rows_before


@pytest.mark.unit
def test_chevron_zone_follows_depth() -> None:
    row = QRect(0, 0, 300, 24)

    assert chevron_rect(row, 0).left() == ROW_MARGIN
    assert chevron_rect(row, 2).left() == ROW_MARGIN + 2 * INDENT_WIDTH
    assert chevron_rect(row, 2).width() == CHEVRON_WIDTH
    assert chevron_rect(row, 2).height() == row.height()


@pytest.mark.ui
def test_delegate_paints_rows(window: MainWindow) -> None:
    view = window.tree_view
    option = QStyleOptionViewItem()
    option.rect = QRect(0, 0, 400, DENSITY_HEIGHT[TreeDensity.NORMAL])
    option.palette = view.palette()
    option.font = view.font()
    option.widget = view
    pixmap = QPixmap(400, option.rect.height())
    pixmap.fill(Qt.GlobalColor.white)
    painter = QPainter(pixmap)
    try:
        for path in ("world.seed", "agents.0", "profile.territories.0"):
            index = window.tree_model.index_for_path(path)
            view.delegate.paint(painter, option, index)
    finally:
        painter.end()

    assert not pixmap.isNull()


@pytest.mark.ui
def test_profile_keeps_json_source_panel(window: MainWindow) -> None:
    assert window.open_section("profile") == 0
    editor = window.tabs.widget(0)

    assert isinstance(editor, ProfileEditor)
    assert isinstance(editor.editor, JsonEditor)
    assert editor.editor.toPlainText().startswith("{")


# --- G16-02: «Профиль» — территории и группы A–J -------------------------


@pytest.mark.ui
def test_profile_territory_lists_ten_blocks(window: MainWindow) -> None:
    node = window.tree_model.node_for_path("profile.territories.0")

    assert node is not None
    assert node.territory_id == "T-01"
    assert len(node.children) == len(BLOCK_TITLES) == 10
    assert [child.block for child in node.children] == list(BLOCK_TITLES)
    assert [child.label for child in node.children] == list(BLOCK_TITLES.values())
    assert all(child.path.startswith("profile.territories.0.groups.") for child in node.children)
    assert not any(".parameters." in child.path for child in node.children)


@pytest.mark.ui
def test_parameter_path_resolves_to_block_group(window: MainWindow) -> None:
    node = window.tree_model.node_for_path("profile.territories.0.parameters.0")

    assert node is not None
    assert node.path == "profile.territories.0.groups.A"
    assert node.value_text == "1"


@pytest.mark.ui
def test_excluded_territory_is_marked(window: MainWindow) -> None:
    assert window.toggle_territory("T-01")
    index = window.tree_model.index_for_path("profile.territories.0")

    assert index.data(EXCLUDED_ROLE) is True
    assert "T-01" in str(index.data(LABEL_ROLE))
    assert "исключена" in str(index.data(LABEL_ROLE))


# --- G16-03: «Мир» — территории и элементы сцен --------------------------


@pytest.mark.ui
def test_world_lists_scene_elements(window: MainWindow) -> None:
    node = window.tree_model.node_for_path("world.scenes.0")

    assert node is not None
    assert node.label == "T-01 · Демо-территория"
    keys = [child.path.rsplit(".", 1)[-1] for child in node.children]
    for key in ("zones", "buildings", "equipment", "trees", "water"):
        assert key in keys
    zones = next(child for child in node.children if child.path.endswith(".zones"))
    assert zones.children
    assert zones.children[0].type_letter == WORLD_LETTERS["zones"]


@pytest.mark.ui
def test_world_hides_excluded_territory(window: MainWindow) -> None:
    assert window.toggle_territory("T-01")

    scenes = window.tree_model.node_for_path("world.scenes")
    assert scenes is not None
    assert scenes.children == []
    assert window.tree_model.index_for_path("world.scenes.0").isValid() is False


@pytest.mark.ui
def test_world_status_follows_profile_edits(
    window: MainWindow, project_document: ProjectDocument
) -> None:
    parameters = [
        {
            "id": "П-09",
            "block": "B",
            "value": 2.0,
            "class": "C",
            "projection": ["water_bodies_count"],
        }
    ]
    document = _document(project_document, [_territory("T-01", "Поле", parameters=parameters)])
    window.store.reset(document)

    assert window.build_models() == ["T-01"]
    assert window.tree_model.node_for_path("world.scenes.0").status == "actual"  # type: ignore[union-attr]

    window.store.set_value("profile.territories.0.parameters.0.value", 4.0)

    assert window.tree_model.node_for_path("world.scenes.0").status == "stale"  # type: ignore[union-attr]
    assert window.tree_model.node_for_path("profile.territories.0").status == "stale"  # type: ignore[union-attr]
    index = window.tree_model.index_for_path("world.scenes.0")
    assert index.data(STATUS_ROLE) == "stale"


@pytest.mark.ui
def test_profile_menu_builds_all_models(
    window: MainWindow, project_document: ProjectDocument
) -> None:
    document = _document(
        project_document,
        [_territory("T-01", "Поле"), _territory("T-02", "Ферма")],
    )
    window.store.reset(document)
    menu = window.context_menu_for(window.tree_model.node_for_path("profile"))
    assert menu is not None
    assert _action_texts(menu) == ["Создать „3D-модели“"]

    menu.actions()[0].trigger()

    world = window.store.document.world
    assert world.scene_for("T-02") is not None
    hashes = {scene.territory_id: scene.layout_hash for scene in world.scenes}
    assert all(scene.status == "actual" for scene in world.scenes)
    assert window.store.stack.count() == 1
    assert window.tabs.current_key() == SCENE_KEY

    menu.actions()[0].trigger()

    after = {scene.territory_id: scene.layout_hash for scene in window.store.document.world.scenes}
    assert after == hashes
    assert window.store.stack.count() == 1


# --- G16-04: меню «Профиля» и территории ---------------------------------


@pytest.mark.ui
def test_territory_menu_actions(window: MainWindow) -> None:
    menu = window.context_menu_for(window.tree_model.node_for_path("profile.territories.0"))

    assert menu is not None
    assert _action_texts(menu) == [
        "Редактор",
        "Создать 3D-модель",
        "Имитационная модель",
        "Исключить из проекта",
    ]


@pytest.mark.ui
def test_territory_menu_opens_profile(window: MainWindow) -> None:
    menu = window.context_menu_for(window.tree_model.node_for_path("profile.territories.0"))
    assert menu is not None

    menu.actions()[0].trigger()

    assert window.tabs.current_key() == "profile"
    editor = window.tabs.widget(window.tabs.currentIndex())
    assert isinstance(editor, ProfileEditor)
    assert editor.territory is not None
    assert editor.territory.territory_id == "T-01"


@pytest.mark.ui
def test_territory_menu_builds_single_scene(window: MainWindow) -> None:
    menu = window.context_menu_for(window.tree_model.node_for_path("profile.territories.0"))
    assert menu is not None

    menu.actions()[1].trigger()

    scene = window.store.document.world.scene_for("T-01")
    assert scene is not None
    assert scene.status == "actual"
    assert window.tabs.current_key() == SCENE_KEY
    assert window.scene_view is not None
    assert window.scene_view.territory_id == "T-01"


@pytest.mark.ui
def test_territory_menu_opens_iml(window: MainWindow) -> None:
    menu = window.context_menu_for(window.tree_model.node_for_path("profile.territories.0"))
    assert menu is not None

    menu.actions()[2].trigger()

    assert window.tabs.current_key() == IML_KEY
    assert window.iml_view is not None
    assert window.iml_view.territory_id == "T-01"


@pytest.mark.ui
def test_territory_menu_toggles_exclusion(window: MainWindow) -> None:
    menu = window.context_menu_for(window.tree_model.node_for_path("profile.territories.0"))
    assert menu is not None
    menu.actions()[3].trigger()

    territory = window.store.document.profile.territory("T-01")
    assert territory is not None
    assert territory.excluded is True
    assert NO_TERRITORIES_NOTE in window.status_text

    again = window.context_menu_for(window.tree_model.node_for_path("profile.territories.0"))
    assert again is not None
    assert _action_texts(again)[3] == "Вернуть в проект"

    again.actions()[3].trigger()

    restored = window.store.document.profile.territory("T-01")
    assert restored is not None
    assert restored.excluded is False
    assert NO_TERRITORIES_NOTE not in window.status_text


@pytest.mark.ui
def test_double_click_opens_profile(window: MainWindow) -> None:
    window._on_tree_activated(window.tree_model.index_for_path("profile.territories.0"))

    assert window.tabs.current_key() == "profile"
    editor = window.tabs.widget(window.tabs.currentIndex())
    assert isinstance(editor, ProfileEditor)
    assert editor.territory is not None
    assert editor.territory.territory_id == "T-01"


@pytest.mark.ui
def test_unknown_node_has_no_menu(window: MainWindow) -> None:
    assert window.context_menu_for(None) is None
    assert window.context_menu_for(window.tree_model.node_for_path("world.seed")) is None


# --- G16-05: меню «Мира» и двойной щелчок --------------------------------


@pytest.mark.ui
def test_world_menu_actions(window: MainWindow) -> None:
    menu = window.context_menu_for(window.tree_model.node_for_path("world.scenes.0"))

    assert menu is not None
    assert _action_texts(menu) == [
        "Просмотр",
        "Имитационная модель",
        "Перестроить 3D-модель",
    ]


@pytest.mark.ui
def test_world_menu_preview_matches_double_click(window: MainWindow) -> None:
    menu = window.context_menu_for(window.tree_model.node_for_path("world.scenes.0"))
    assert menu is not None
    menu.actions()[0].trigger()

    assert window.tabs.current_key() == SCENE_KEY
    assert window.scene_view is not None
    assert window.scene_view.territory_id == "T-01"

    window.tabs.close_editor(SCENE_KEY, confirm=False)
    window._on_tree_activated(window.tree_model.index_for_path("world.scenes.0"))

    assert window.tabs.current_key() == SCENE_KEY


@pytest.mark.ui
def test_world_menu_opens_iml(window: MainWindow) -> None:
    menu = window.context_menu_for(window.tree_model.node_for_path("world.scenes.0"))
    assert menu is not None

    menu.actions()[1].trigger()

    assert window.tabs.current_key() == IML_KEY
    assert window.iml_view is not None
    assert window.iml_view.territory_id == "T-01"


@pytest.mark.ui
def test_world_menu_rebuild_does_not_run_simulation(window: MainWindow) -> None:
    menu = window.context_menu_for(window.tree_model.node_for_path("world.scenes.0"))
    assert menu is not None

    menu.actions()[2].trigger()

    scene = window.store.document.world.scene_for("T-01")
    assert scene is not None
    assert scene.status == "actual"
    assert window.tabs.index_of(SIMULATION_KEY) == -1
    assert window.tabs.current_key() == SCENE_KEY


# --- G16-06: имя проекта по умолчанию ------------------------------------


@pytest.mark.unit
def test_default_name_uses_single_territory(project_document: ProjectDocument) -> None:
    assert default_project_name(project_document) == "Демо-территория"


@pytest.mark.unit
def test_default_name_uses_customer_for_several(project_document: ProjectDocument) -> None:
    document = _document(
        project_document,
        [_territory("T-01", "Поле"), _territory("T-02", "Ферма")],
    )

    assert default_project_name(document) == document.profile.customer.display_name


@pytest.mark.unit
def test_default_name_skips_excluded_territories(project_document: ProjectDocument) -> None:
    document = _document(
        project_document,
        [_territory("T-01", "Поле", excluded=True), _territory("T-02", "Ферма")],
    )

    assert default_project_name(document) == "Ферма"


@pytest.mark.unit
def test_all_excluded_flags_no_territories(project_document: ProjectDocument) -> None:
    document = _document(project_document, [_territory("T-01", "Поле", excluded=True)])

    assert has_no_active_territories(document) is True
    assert default_project_name(document) == document.profile.customer.display_name


@pytest.mark.unit
def test_apply_default_name_keeps_manual_name(project_document: ProjectDocument) -> None:
    document = project_document.model_copy(update={"name": "Мой проект"})

    assert apply_default_name(document) is document
    assert is_default_name(NO_NAME) is True
    assert is_default_name("") is True
    assert is_default_name("Мой проект") is False


@pytest.mark.ui
def test_save_applies_default_name(window: MainWindow, tmp_path: Path) -> None:
    assert window.store.document.name == NO_NAME
    target = tmp_path / "project.json"

    assert window._save_to(target)

    assert window.store.document.name == "Демо-территория"
    assert load_project(target).document.name == "Демо-территория"


@pytest.mark.ui
def test_save_keeps_entered_name(window: MainWindow, tmp_path: Path) -> None:
    document = window.store.document.model_copy(update={"name": "Мой проект"})
    window.store.reset(document)
    target = tmp_path / "project.json"

    assert window._save_to(target)

    assert load_project(target).document.name == "Мой проект"
    assert window.store.stack.count() == 0


# --- G16-07: «Тестовые миссии» -------------------------------------------


@pytest.mark.ui
def test_exercises_section_is_test_missions(window: MainWindow) -> None:
    assert SECTION_TITLES["exercises"] == "Тестовые миссии"
    node = window.tree_model.node_for_path("exercises")
    assert node is not None
    assert node.label == "Тестовые миссии"
    assert node.icon_letter == "Т"

    index = window.open_section("exercises")

    assert window.tabs.tabText(index) == "Тестовые миссии"
    assert window.tabs.current_key() == "exercises"


@pytest.mark.ui
def test_old_project_keeps_exercises_key(window: MainWindow, project_path: Path) -> None:
    assert window.open_project(project_path, confirm=False)

    assert window.store.document.exercises
    assert window.store.document.model_dump(by_alias=True)["exercises"]


@pytest.mark.unit
def test_validator_mentions_test_missions(project_document: ProjectDocument) -> None:
    exercise = project_document.exercises[0]
    broken = exercise.model_copy(update={"agents": ["OTHER-1"]})

    issues = exercise_issues(
        broken,
        world=project_document.world,
        agents=project_document.agents,
        prefix="exercises.0",
    )

    messages = [item.message for item in issues if item.path.endswith("missions.0.agent_id")]
    assert any("тестовой миссии" in message for message in messages)


# --- Режим «только чтение» ------------------------------------------------


@pytest.mark.ui
def test_actions_are_disabled_in_read_only(
    window: MainWindow,
    isolated_settings: ApplicationSettings,
    project_path: Path,
    qtbot: object,
) -> None:
    assert window.open_project(project_path, confirm=False)
    other = MainWindow(isolated_settings)
    other.confirmations_enabled = False
    qtbot.addWidget(other)  # type: ignore[attr-defined]
    assert other.open_project(project_path, confirm=False)
    assert other.session.read_only is True

    assert other.action_build_models.isEnabled() is False
    assert other.action_territory_scene.isEnabled() is False
    assert other.action_world_rebuild.isEnabled() is False
    assert other.action_territory_exclude.isEnabled() is False
    assert other.build_models() == []
    assert "только для чтения" in other.status_text
    assert other.toggle_territory("T-01") is False
