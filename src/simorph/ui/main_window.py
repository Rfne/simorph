"""Главное окно конфигуратора (T2-01, T2-06).

Окно собирает рабочее место: дерево проекта слева, инспектор справа,
панель валидации и поиск внизу, вкладки редакторов в центре. Все панели
подписаны на один ``DocumentStore``, поэтому правка в инспекторе сразу
видна в дереве, а ошибка валидатора — в бейдже узла.

Жизненный цикл проекта — открытие, сохранение, недавние, автосохранение
и восстановление после падения — вынесен в ``ProjectSession``; окно только
спрашивает пользователя и переключает состояние.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDockWidget,
    QFileDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QWidget,
)
from shiboken6 import isValid

from simorph.core.errors import (
    ProjectError,
    ProjectFormatError,
    ProjectNotFoundError,
    StaleLockError,
)
from simorph.core.factory import new_project
from simorph.core.iml import (
    ImlDefinition,
    check_definition,
    check_export_location,
    definition_of,
    export_name,
    iml_path,
    load_definition,
    render_definition_markdown,
    render_model_markdown,
)
from simorph.core.issues import Issue
from simorph.core.models.project import ProjectDocument
from simorph.core.naming import NO_TERRITORIES_NOTE, apply_default_name, has_no_active_territories
from simorph.core.profile import exclude_territory, restore_territory
from simorph.core.validation import validate_document
from simorph.core.world import ensure_scenes, mark_scene_built, scene_status
from simorph.settings import THEMES, ApplicationSettings
from simorph.ui import theme
from simorph.ui.agent_view import AgentView
from simorph.ui.commands import DocumentStore
from simorph.ui.iml_view import ImlView
from simorph.ui.inspector import InspectorPanel
from simorph.ui.json_tree import DENSITY_TITLES, JsonTreeView, TreeDensity
from simorph.ui.logs_view import LogsView
from simorph.ui.mission_view import MissionView
from simorph.ui.pipeline_view import PipelineView
from simorph.ui.profile_editor import ProfileEditor
from simorph.ui.report_view import ReportView
from simorph.ui.scene_view import SceneView
from simorph.ui.search_panel import SearchPanel
from simorph.ui.section_editor import SectionEditor
from simorph.ui.session import ProjectSession
from simorph.ui.simulation_view import SimulationView
from simorph.ui.tabs import EditorTabs
from simorph.ui.tree_model import PATH_ROLE, ProjectTreeModel, TreeNode
from simorph.ui.validation_panel import ValidationPanel

__all__ = [
    "AGENT_KEY",
    "AGENT_TITLE",
    "IML_KEY",
    "IML_TITLE",
    "LOGS_KEY",
    "LOGS_TITLE",
    "MISSION_KEY",
    "MISSION_TITLE",
    "PIPELINE_KEY",
    "PIPELINE_TITLE",
    "SCENE_KEY",
    "SCENE_TITLE",
    "SECTION_TITLES",
    "SIMULATION_KEY",
    "SIMULATION_TITLE",
    "MainWindow",
]

#: Заголовки вкладок разделов.
SECTION_TITLES: dict[str, str] = {
    "profile": "Профиль",
    "world": "Мир",
    "agents": "Агенты",
    "exercises": "Тестовые миссии",
    "pipelines": "Конвейеры",
    "reports": "Отчёты",
}

#: Ключ и заголовок вкладки 3D-сцены: это не раздел, а вид мира.
SCENE_KEY = "scene"
SCENE_TITLE = "3D-сцена"

#: Ключ и заголовок вкладки имитационной модели: словарь «профиль → мир».
IML_KEY = "iml"
IML_TITLE = "Имитационная модель"

#: Ключ и заголовок вкладки агента: состав и предпросмотр.
AGENT_KEY = "agent"
AGENT_TITLE = "Агент"

#: Ключ и заголовок вкладки миссии: граф, элемент и тайминги.
MISSION_KEY = "mission"
MISSION_TITLE = "Миссия"

#: Ключ и заголовок вкладки симуляции: прогон, метрики и события.
SIMULATION_KEY = "simulation"
SIMULATION_TITLE = "Симуляция"

#: Ключ и заголовок вкладки конвейеров: граф, метрики и исходники.
PIPELINE_KEY = "pipeline"
PIPELINE_TITLE = "Конвейеры"

#: Ключ и заголовок вкладки журналов: прогоны, ряды, фильтры и экспорт.
LOGS_KEY = "logs"
LOGS_TITLE = "Журналы"

#: Интервал автосохранения, мс.
AUTOSAVE_INTERVAL_MS = 30_000

#: Задержка пересчёта валидации после правки, мс.
VALIDATION_DELAY_MS = 250


class MainWindow(QMainWindow):
    """Главное окно конфигуратора."""

    def __init__(
        self,
        settings: ApplicationSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings if settings is not None else ApplicationSettings()
        self._session = ProjectSession(self._settings)
        self._store = DocumentStore(new_project("без имени"))
        self._issues: list[Issue] = []
        self._section_editors: dict[str, QWidget] = {}
        self._iml_cache: tuple[int, dict[str, ImlDefinition]] | None = None
        self._current_theme = theme.apply_theme(_app(), self._settings.theme)
        self._confirmations_enabled = True
        self._context_territory = ""

        self.setWindowTitle("simorph")
        self.resize(1280, 800)

        self._model = ProjectTreeModel(self)
        self._tree = JsonTreeView()
        self._tree.setModel(self._model)
        self._tree.setSortingEnabled(False)

        self._inspector = InspectorPanel(self._store)
        self._validation = ValidationPanel()
        self._search = SearchPanel(self._settings)
        self._tabs = EditorTabs(self._settings)
        self._status_label = QLabel("готово")

        self._build_docks()
        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self.statusBar().addWidget(self._status_label, 1)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(AUTOSAVE_INTERVAL_MS)
        self._autosave_timer.timeout.connect(self.autosave)
        self._autosave_timer.start()

        self._validation_timer = QTimer(self)
        self._validation_timer.setSingleShot(True)
        self._validation_timer.setInterval(VALIDATION_DELAY_MS)
        self._validation_timer.timeout.connect(self.validate_project)

        self._connect_signals()
        self._tabs.set_dirty_checker(lambda _key: self._store.is_modified)
        self._bind_document(self._store.document)
        self._restore_layout()
        self._update_title()

    # --- построение интерфейса ------------------------------------------

    def _build_docks(self) -> None:
        self._tree_dock = QDockWidget("Проект", self)
        self._tree_dock.setObjectName("dock_tree")
        self._tree_dock.setWidget(self._tree)
        self._tree_dock.setAllowedAreas(
            Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea
        )
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self._tree_dock)

        self._inspector_dock = QDockWidget("Свойства", self)
        self._inspector_dock.setObjectName("dock_inspector")
        self._inspector_dock.setWidget(self._inspector)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self._inspector_dock)

        self._validation_dock = QDockWidget("Валидация", self)
        self._validation_dock.setObjectName("dock_validation")
        self._validation_dock.setWidget(self._validation)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self._validation_dock)

        self._search_dock = QDockWidget("Поиск", self)
        self._search_dock.setObjectName("dock_search")
        self._search_dock.setWidget(self._search)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self._search_dock)
        self._search_dock.hide()

        self.setCentralWidget(self._tabs)
        self.resizeDocks(
            [self._tree_dock, self._inspector_dock],
            [320, 380],
            Qt.Orientation.Horizontal,
        )

    def _build_actions(self) -> None:
        self.action_new = QAction("Новый проект", self)
        self.action_new.setShortcut(QKeySequence.StandardKey.New)
        self.action_new.triggered.connect(self.new_project)

        self.action_open = QAction("Открыть…", self)
        self.action_open.setShortcut(QKeySequence.StandardKey.Open)
        self.action_open.triggered.connect(lambda: self.open_project())

        self.action_save = QAction("Сохранить", self)
        self.action_save.setShortcut(QKeySequence.StandardKey.Save)
        self.action_save.triggered.connect(self.save_project)

        self.action_save_as = QAction("Сохранить как…", self)
        self.action_save_as.setShortcut(QKeySequence.StandardKey.SaveAs)
        self.action_save_as.triggered.connect(self.save_project_as)

        self.action_close = QAction("Закрыть проект", self)
        self.action_close.triggered.connect(self.close_project)

        self.action_quit = QAction("Выход", self)
        self.action_quit.setShortcut(QKeySequence.StandardKey.Quit)
        self.action_quit.triggered.connect(self.close)

        self.action_undo = QAction("Отменить", self)
        self.action_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.action_undo.triggered.connect(self._store.undo)
        self.action_redo = QAction("Повторить", self)
        self.action_redo.setShortcut(QKeySequence.StandardKey.Redo)
        self.action_redo.triggered.connect(self._store.redo)

        self.action_validate = QAction("Проверить проект", self)
        self.action_validate.setShortcut(QKeySequence("F5"))
        self.action_validate.triggered.connect(self.validate_project)

        self.action_search = QAction("Поиск", self)
        self.action_search.setShortcut(QKeySequence.StandardKey.Find)
        self.action_search.triggered.connect(self.toggle_search)

        self.action_scene = QAction(SCENE_TITLE, self)
        self.action_scene.setShortcut(QKeySequence("F6"))
        self.action_scene.setToolTip("Обзор мира: орбита, зум, освещение, снимок")
        self.action_scene.triggered.connect(lambda: self.open_scene())

        self.action_iml = QAction(IML_TITLE, self)
        self.action_iml.setShortcut(QKeySequence("F12"))
        self.action_iml.setToolTip("Словарь ключей «профиль → мир» и перестроение мира")
        self.action_iml.triggered.connect(lambda: self.open_iml())

        self.action_agent = QAction(AGENT_TITLE, self)
        self.action_agent.setShortcut(QKeySequence("F7"))
        self.action_agent.setToolTip("Состав агента и 3D-предпросмотр")
        self.action_agent.triggered.connect(lambda: self.open_agent())

        self.action_mission = QAction(MISSION_TITLE, self)
        self.action_mission.setShortcut(QKeySequence("F8"))
        self.action_mission.setToolTip("Граф миссии, элемент и тайминги")
        self.action_mission.triggered.connect(lambda: self.open_mission())

        self.action_simulation = QAction(SIMULATION_TITLE, self)
        self.action_simulation.setShortcut(QKeySequence("F9"))
        self.action_simulation.setToolTip("Headless-прогон: масштаб времени, кадры и события")
        self.action_simulation.triggered.connect(lambda: self.open_simulation())

        self.action_pipeline = QAction(PIPELINE_TITLE, self)
        self.action_pipeline.setShortcut(QKeySequence("F10"))
        self.action_pipeline.setToolTip("Граф конвейера, метрики и исходники узлов")
        self.action_pipeline.triggered.connect(lambda: self.open_pipeline())

        self.action_logs = QAction(LOGS_TITLE, self)
        self.action_logs.setShortcut(QKeySequence("F11"))
        self.action_logs.setToolTip("Журнал прогонов: ряды, фильтры и экспорт")
        self.action_logs.triggered.connect(lambda: self.open_logs())

        # Действия контекстных меню дерева (TRD 16.6): раздел «Профиль»,
        # территория в «Профиле» и территория в «Мире».
        self.action_build_models = QAction("Создать „3D-модели“", self)
        self.action_build_models.setToolTip(
            "Построить 3D-модели всех неисключённых территорий раздела"
        )
        self.action_build_models.triggered.connect(lambda: self.build_models(open_scene=True))

        self.action_territory_editor = QAction("Редактор", self)
        self.action_territory_editor.triggered.connect(self._open_context_territory)

        self.action_territory_scene = QAction("Создать 3D-модель", self)
        self.action_territory_scene.triggered.connect(self._build_context_territory)

        self.action_territory_simulation = QAction(IML_TITLE, self)
        self.action_territory_simulation.triggered.connect(
            lambda: self.open_iml(self._context_territory or None)
        )

        self.action_territory_exclude = QAction("Исключить из проекта", self)
        self.action_territory_exclude.triggered.connect(self._toggle_context_territory)

        self.action_world_preview = QAction("Просмотр", self)
        self.action_world_preview.triggered.connect(self._open_context_scene)

        self.action_world_rebuild = QAction("Перестроить 3D-модель", self)
        self.action_world_rebuild.triggered.connect(self._rebuild_context_scene)

        self._theme_group = QActionGroup(self)
        self._theme_actions: dict[str, QAction] = {}
        for name in THEMES:
            action = QAction(name, self, checkable=True)
            action.setChecked(name == self._settings.theme)
            action.triggered.connect(lambda _checked=False, value=name: self.switch_theme(value))
            self._theme_group.addAction(action)
            self._theme_actions[name] = action

    def _build_menus(self) -> None:
        menu_bar = self.menuBar()

        file_menu = menu_bar.addMenu("Файл")
        file_menu.addAction(self.action_new)
        file_menu.addAction(self.action_open)
        self._recent_menu = file_menu.addMenu("Недавние")
        file_menu.addSeparator()
        file_menu.addAction(self.action_save)
        file_menu.addAction(self.action_save_as)
        file_menu.addSeparator()
        file_menu.addAction(self.action_close)
        file_menu.addAction(self.action_quit)

        edit_menu = menu_bar.addMenu("Правка")
        edit_menu.addAction(self.action_undo)
        edit_menu.addAction(self.action_redo)

        view_menu = menu_bar.addMenu("Вид")
        theme_menu = view_menu.addMenu("Тема")
        for action in self._theme_actions.values():
            theme_menu.addAction(action)
        view_menu.addSeparator()
        view_menu.addAction(self._tree_dock.toggleViewAction())
        view_menu.addAction(self._inspector_dock.toggleViewAction())
        view_menu.addAction(self._validation_dock.toggleViewAction())
        view_menu.addAction(self._search_dock.toggleViewAction())

        project_menu = menu_bar.addMenu("Проект")
        project_menu.addAction(self.action_validate)
        project_menu.addAction(self.action_search)
        project_menu.addAction(self.action_scene)
        project_menu.addAction(self.action_iml)
        project_menu.addAction(self.action_agent)
        project_menu.addAction(self.action_mission)
        project_menu.addAction(self.action_simulation)
        project_menu.addAction(self.action_pipeline)
        project_menu.addAction(self.action_logs)

        self._rebuild_recent_menu()

    def _build_toolbar(self) -> None:
        toolbar = self.addToolBar("Основное")
        toolbar.setObjectName("toolbar_main")
        toolbar.setMovable(False)
        toolbar.addAction(self.action_new)
        toolbar.addAction(self.action_open)
        toolbar.addAction(self.action_save)
        toolbar.addSeparator()
        toolbar.addAction(self.action_undo)
        toolbar.addAction(self.action_redo)
        toolbar.addSeparator()
        toolbar.addAction(self.action_validate)
        toolbar.addAction(self.action_scene)
        toolbar.addAction(self.action_iml)
        toolbar.addAction(self.action_agent)
        toolbar.addAction(self.action_mission)
        toolbar.addAction(self.action_simulation)
        toolbar.addAction(self.action_pipeline)
        toolbar.addAction(self.action_logs)

        self._filter_edit = QLineEdit()
        self._filter_edit.setPlaceholderText("фильтр дерева")
        self._filter_edit.setClearButtonEnabled(True)
        self._filter_edit.setMaximumWidth(240)
        self._filter_edit.textChanged.connect(self._on_filter_changed)
        toolbar.addWidget(self._filter_edit)

        self._density_box = QComboBox()
        self._density_box.setToolTip("Плотность строк дерева")
        for density in TreeDensity:
            self._density_box.addItem(DENSITY_TITLES[density], density.value)
        self._density_box.setCurrentIndex(self._density_box.findData(TreeDensity.NORMAL.value))
        self._density_box.currentIndexChanged.connect(self._on_density_changed)
        toolbar.addWidget(self._density_box)

    def _connect_signals(self) -> None:
        self._tree.selectionModel().currentChanged.connect(self._on_tree_current_changed)
        self._tree.doubleClicked.connect(self._on_tree_activated)
        self._tree.customContextMenuRequested.connect(self._on_tree_context_menu)
        self._inspector.navigate_requested.connect(self.navigate_to)
        self._validation.navigate_requested.connect(self.navigate_to)
        self._search.navigate_requested.connect(self.navigate_to)
        self._tabs.editor_closed.connect(self._on_editor_closed)
        self._store.add_listener(self._on_document_changed)
        self._store.stack.canUndoChanged.connect(self.action_undo.setEnabled)
        self._store.stack.canRedoChanged.connect(self.action_redo.setEnabled)
        self._store.stack.undoTextChanged.connect(self._on_history_changed)
        self._store.stack.redoTextChanged.connect(self._on_history_changed)
        self._store.stack.cleanChanged.connect(self._on_clean_changed)
        self.action_undo.setEnabled(False)
        self.action_redo.setEnabled(False)

    def _on_history_changed(self, _text: str = "") -> None:
        """Обновляет заголовок окна при смене истории правок."""
        self._update_title()

    def _on_clean_changed(self, _clean: bool = True) -> None:
        """Обновляет отметку несохранённых изменений."""
        self._update_title()

    # --- документ --------------------------------------------------------

    def _iml_definitions(self) -> dict[str, ImlDefinition]:
        """Словари территорий из sidecar-файла: от них зависит статус сцен.

        Файл читается один раз на версию: правка в инспекторе не должна
        перечитывать определение на каждое нажатие клавиши (T19-05).
        """
        path = self._session.path
        if path is None:
            return {}
        target = iml_path(path.parent, path.stem)
        try:
            mtime = target.stat().st_mtime_ns
        except OSError:
            self._iml_cache = None
            return {}
        if self._iml_cache is not None and self._iml_cache[0] == mtime:
            return self._iml_cache[1]
        try:
            loaded = load_definition(target)
        except (ProjectFormatError, ProjectNotFoundError):
            return {}
        definitions = {
            territory.territory_id: definition_of(loaded.document, territory)
            for territory in loaded.document.territories
        }
        self._iml_cache = (mtime, definitions)
        return definitions

    def _bind_document(self, document: ProjectDocument) -> None:
        self._model.set_document(document, self._iml_definitions())
        self._search.set_document(document)
        self._refresh_editors()
        self._tree.expandToDepth(0)
        self._refresh_issues()
        self._apply_access_mode()
        self._update_title()
        self._update_status()

    def _apply_access_mode(self) -> None:
        """Включает или выключает правку в зависимости от занятости проекта."""
        read_only = self._session.read_only
        self._inspector.set_read_only(read_only)
        self.action_save.setEnabled(not read_only)
        self.action_save_as.setEnabled(not read_only)
        self.action_build_models.setEnabled(not read_only)
        self.action_territory_scene.setEnabled(not read_only)
        self.action_world_rebuild.setEnabled(not read_only)
        self.action_territory_exclude.setEnabled(not read_only)
        iml = self._section_editors.get(IML_KEY)
        if isinstance(iml, ImlView):
            iml.set_read_only(read_only)

    def _on_document_changed(self, document: ProjectDocument) -> None:
        self._model.set_document(document, self._iml_definitions())
        self._search.set_document(document)
        self._refresh_editors()
        self._inspector.refresh()
        self._validation_timer.start()
        self._update_title()
        self._update_status()

    def _refresh_editors(self) -> None:
        """Переставляет корни вкладок после перестройки модели."""
        for index in range(self._tabs.count()):
            widget = self._tabs.widget(index)
            if isinstance(widget, SectionEditor):
                widget.refresh()
        scene = self._section_editors.get(SCENE_KEY)
        if isinstance(scene, SceneView):
            scene.rebuild(self._store.document)
        agent = self._section_editors.get(AGENT_KEY)
        if isinstance(agent, AgentView):
            agent.rebuild(self._store.document)
        mission = self._section_editors.get(MISSION_KEY)
        if isinstance(mission, MissionView):
            mission.rebuild(self._store.document)
        simulation = self._section_editors.get(SIMULATION_KEY)
        if isinstance(simulation, SimulationView):
            simulation.rebuild(self._store.document)
        pipeline = self._section_editors.get(PIPELINE_KEY)
        if isinstance(pipeline, PipelineView):
            pipeline.set_project_path(self._session.path)
            pipeline.rebuild(self._store.document)
        logs = self._section_editors.get(LOGS_KEY)
        if isinstance(logs, LogsView):
            logs.set_project_path(self._session.path)
        iml = self._section_editors.get(IML_KEY)
        if isinstance(iml, ImlView):
            iml.set_project_path(self._session.path)
            iml.set_read_only(self._session.read_only)
            iml.rebuild(self._store.document)

    def _refresh_issues(self) -> None:
        self._issues = validate_document(self._store.document)
        self._model.set_issues(self._issues)
        self._validation.set_issues(self._issues)
        self._update_status()

    def validate_project(self) -> list[Issue]:
        """Пересчитывает замечания и раскладывает их по дереву."""
        self._refresh_issues()
        errors = sum(1 for item in self._issues if item.severity == "error")
        self._status_label.setText(
            f"{self._read_only_prefix()}проверка: замечаний {len(self._issues)}, ошибок {errors}"
        )
        return self._issues

    def _read_only_prefix(self) -> str:
        """Пометка статус-бара, если проект занят другим экземпляром."""
        if not self._session.read_only:
            return ""
        holder = self._session.lock_holder
        detail = f" ({holder.description})" if holder is not None else ""
        return f"только чтение{detail} · "

    @property
    def issues(self) -> list[Issue]:
        return list(self._issues)

    @property
    def status_text(self) -> str:
        """Текст статус-бара: доступ, пометки и счётчики."""
        return self._status_label.text()

    @property
    def store(self) -> DocumentStore:
        return self._store

    @property
    def session(self) -> ProjectSession:
        return self._session

    @property
    def confirmations_enabled(self) -> bool:
        """Спрашивать ли подтверждение при потере несохранённых правок."""
        return self._confirmations_enabled

    @confirmations_enabled.setter
    def confirmations_enabled(self, value: bool) -> None:
        """Выключает модальные вопросы: нужно headless-прогонам и тестам."""
        self._confirmations_enabled = bool(value)

    @property
    def tree_model(self) -> ProjectTreeModel:
        return self._model

    @property
    def tree_view(self) -> JsonTreeView:
        return self._tree

    @property
    def inspector(self) -> InspectorPanel:
        return self._inspector

    @property
    def validation_panel(self) -> ValidationPanel:
        return self._validation

    @property
    def search_panel(self) -> SearchPanel:
        return self._search

    @property
    def tabs(self) -> EditorTabs:
        return self._tabs

    @property
    def scene_view(self) -> SceneView | None:
        """Открытый 3D-вид или ``None``."""
        view = self._section_editors.get(SCENE_KEY)
        return view if isinstance(view, SceneView) else None

    @property
    def iml_view(self) -> ImlView | None:
        """Открытая вкладка имитационной модели или ``None``."""
        view = self._section_editors.get(IML_KEY)
        return view if isinstance(view, ImlView) else None

    @property
    def agent_view(self) -> AgentView | None:
        """Открытый вид агента или ``None``."""
        view = self._section_editors.get(AGENT_KEY)
        return view if isinstance(view, AgentView) else None

    @property
    def mission_view(self) -> MissionView | None:
        """Открытый редактор миссии или ``None``."""
        view = self._section_editors.get(MISSION_KEY)
        return view if isinstance(view, MissionView) else None

    @property
    def simulation_view(self) -> SimulationView | None:
        """Открытая вкладка симуляции или ``None``."""
        view = self._section_editors.get(SIMULATION_KEY)
        return view if isinstance(view, SimulationView) else None

    @property
    def pipeline_view(self) -> PipelineView | None:
        """Открытая вкладка конвейеров или ``None``."""
        view = self._section_editors.get(PIPELINE_KEY)
        return view if isinstance(view, PipelineView) else None

    @property
    def logs_view(self) -> LogsView | None:
        """Открытая вкладка журналов или ``None``."""
        view = self._section_editors.get(LOGS_KEY)
        return view if isinstance(view, LogsView) else None

    # --- навигация -------------------------------------------------------

    def navigate_to(self, path: str) -> None:
        """Раскрывает путь в дереве и показывает свойства объекта."""
        index = self._model.index_for_path(path)
        if index.isValid():
            parent = index.parent()
            while parent.isValid():
                self._tree.expand(parent)
                parent = parent.parent()
            self._tree.setCurrentIndex(index)
            self._tree.scrollTo(index)
        self._inspector.show_path(path)

    def _on_tree_current_changed(self, current: Any, _previous: Any = None) -> None:
        if current is None or not current.isValid():
            return
        path = current.data(PATH_ROLE)
        if isinstance(path, str):
            self._inspector.show_path(path)

    def _node_for_index(self, index: Any) -> TreeNode | None:
        """Узел дерева по индексу Qt."""
        if index is None or not index.isValid():
            return None
        path = index.data(PATH_ROLE)
        if not isinstance(path, str):
            return None
        return self._model.node_for_path(path)

    def _on_tree_activated(self, index: Any) -> None:
        """Двойной клик: раздел, территория «Профиля» или сцена «Мира»."""
        node = self._node_for_index(index)
        if node is None:
            return
        if node.path in SECTION_TITLES:
            self.open_section(node.path)
        elif node.territory_id and node.section == "profile":
            self.open_territory(node.territory_id)
        elif node.territory_id and node.section == "world":
            self.open_scene(territory_id=node.territory_id)

    def _on_tree_context_menu(self, position: Any) -> None:
        """Контекстное меню зависит от узла (TRD 16.6)."""
        node = self._node_for_index(self._tree.indexAt(position))
        menu = self.context_menu_for(node)
        if menu is None:
            return
        menu.exec(self._tree.viewport().mapToGlobal(position))

    def context_menu_for(self, node: TreeNode | None) -> QMenu | None:
        """Меню узла: раздел, территория «Профиля» или сцена «Мира»."""
        if node is None:
            return None
        menu = QMenu(self)
        if node.path == "profile":
            menu.addAction(self.action_build_models)
        elif node.path == "world":
            menu.addAction(self.action_territory_simulation)
        elif node.section == "profile" and node.territory_id:
            self._prepare_exclusion_action(node.territory_id)
            menu.addAction(self.action_territory_editor)
            menu.addAction(self.action_territory_scene)
            menu.addAction(self.action_territory_simulation)
            menu.addAction(self.action_territory_exclude)
        elif node.section == "world" and node.territory_id:
            menu.addAction(self.action_world_preview)
            menu.addAction(self.action_territory_simulation)
            menu.addAction(self.action_world_rebuild)
        else:
            return None
        self._context_territory = node.territory_id
        return menu

    def _prepare_exclusion_action(self, territory_id: str) -> None:
        """Подпись «Исключить» / «Вернуть» по состоянию территории."""
        territory = self._store.document.profile.territory(territory_id)
        excluded = bool(territory is not None and territory.excluded)
        self.action_territory_exclude.setText(
            "Вернуть в проект" if excluded else "Исключить из проекта"
        )
        self.action_territory_exclude.setEnabled(not self._session.read_only)

    def _open_context_territory(self) -> None:
        if self._context_territory:
            self.open_territory(self._context_territory)

    def _build_context_territory(self) -> None:
        if not self._context_territory:
            return
        self.build_models(territory_ids=[self._context_territory])
        self.open_scene(territory_id=self._context_territory)

    def _open_context_scene(self) -> None:
        if self._context_territory:
            self.open_scene(territory_id=self._context_territory)

    def _rebuild_context_scene(self) -> None:
        if not self._context_territory:
            return
        self.build_models(territory_ids=[self._context_territory], force=True)
        self.open_scene(territory_id=self._context_territory)

    def _toggle_context_territory(self) -> None:
        if self._context_territory:
            self.toggle_territory(self._context_territory)

    def _on_density_changed(self, _index: int = -1) -> None:
        """Плотность строк меняется без перестройки модели."""
        value = self._density_box.currentData()
        if not isinstance(value, str):
            return
        self._tree.set_density(value)
        for editor in self._section_editors.values():
            if isinstance(editor, SectionEditor):
                editor.view.set_density(value)
            elif isinstance(editor, ImlView):
                editor.set_density(value)

    @property
    def tree_density(self) -> TreeDensity:
        return self._tree.density

    # --- территории и сцены ----------------------------------------------

    def build_models(
        self,
        *,
        territory_ids: list[str] | None = None,
        force: bool = False,
        open_scene: bool = False,
    ) -> list[str]:
        """Строит 3D-модели неисключённых территорий (TRD 16.6).

        Актуальные сцены не трогаются, отсутствующие создаются, устаревшие
        пересобираются. ``force`` пересобирает и актуальные — это
        «Перестроить 3D-модель». Возвращает идентификаторы собранных сцен.
        """
        if self._session.read_only:
            self._status_label.setText("проект открыт только для чтения")
            return []
        document = self._store.document
        profile = document.profile
        world = ensure_scenes(document.world, profile)
        targets = {item.territory_id for item in profile.active_territories()}
        if territory_ids is not None:
            targets &= set(territory_ids)

        scenes = []
        built: list[str] = []
        definitions = self._iml_definitions()
        for scene in world.scenes:
            if scene.territory_id not in targets:
                scenes.append(scene)
                continue
            definition = definitions.get(scene.territory_id)
            if not force and scene_status(scene, world, profile, definition) == "actual":
                scenes.append(scene)
                continue
            updated = scene.model_copy()
            mark_scene_built(updated, world, profile, definition)
            scenes.append(updated)
            built.append(updated.territory_id)

        if built:
            after = document.model_copy(
                update={"world": world.model_copy(update={"scenes": scenes})}
            )
            self._store.set_document(after, text="сборка 3D-моделей")
            self._status_label.setText(
                "3D-модели собраны: " + ", ".join(built) if built else "нечего собирать"
            )
        elif not targets:
            self._status_label.setText("нечего собирать: все территории исключены")
        if open_scene:
            first = built[0] if built else (sorted(targets)[0] if targets else None)
            if first is not None:
                self.open_scene(territory_id=first)
        return built

    def _rebuild_iml_world(self, territory_id: str) -> bool:
        """Перестраивает мир территории по словарю (T19-05, G19-04).

        Сцена получает хэш раскладки, посчитанный через словарь, и статус
        «актуальна». Симуляция не запускается и прогон не пишется: это
        отдельное действие пульта.
        """
        if self._session.read_only:
            self._status_label.setText("проект открыт только для чтения")
            return False
        view = self.iml_view
        definition = view.definition(territory_id) if view is not None else None
        if definition is None:
            self._status_label.setText(f"нет словаря территории {territory_id}")
            return False
        document = self._store.document
        world = ensure_scenes(document.world, document.profile)
        scenes = []
        for scene in world.scenes:
            if scene.territory_id != territory_id:
                scenes.append(scene)
                continue
            updated = scene.model_copy()
            mark_scene_built(updated, world, document.profile, definition)
            scenes.append(updated)
        after = document.model_copy(update={"world": world.model_copy(update={"scenes": scenes})})
        self._iml_cache = None
        self._store.set_document(after, text=f"перестроение мира {territory_id} по словарю")
        self._status_label.setText(f"мир перестроен по словарю территории {territory_id}")
        return True

    def _export_iml(self, territory_id: str) -> None:
        """Экспорт определения территории в Markdown (T20-01, T20-04).

        Экспортируется определение, а не экземпляр: таблица ключей, шапка
        с хэшами и сводка. Для NDA-проекта файл пишется только в защищённый
        каталог (``SIMORPH_NDA_ROOTS``), иначе экспорт отменяется.
        """
        view = self.iml_view
        definition = view.definition(territory_id) if view is not None else None
        if definition is None:
            self._status_label.setText(f"нет словаря территории {territory_id}")
            return
        document = self._store.document
        issues = view.issues if view is not None else []
        text = render_definition_markdown(
            definition,
            project_name=document.name,
            seed=document.world.seed,
            issues=issues,
        )
        self._write_iml_export(text, fallback_name=f"{definition.territory_id}.iml.md")

    def _export_iml_model(self) -> None:
        """Экспорт всей модели в Markdown: все территории и все их ключи.

        В отличие от экспорта территории выгружается весь документ
        ``<имя>.iml.json``: каждая территория отдельным разделом со своими
        ключами и сводкой, плюс общая сводка по модели.
        """
        view = self.iml_view
        model = view.document if view is not None else None
        if model is None or not model.territories:
            self._status_label.setText("словарь пуст: нечего экспортировать")
            return
        document = self._store.document
        issues = [
            item
            for territory in model.territories
            for item in check_definition(
                territory,
                profile=document.profile,
                world=document.world,
            )
        ]
        text = render_model_markdown(
            model,
            project_name=document.name,
            seed=document.world.seed,
            issues=issues,
        )
        self._write_iml_export(text, fallback_name=f"{model.iml_id}.iml.md")

    def _write_iml_export(self, text: str, *, fallback_name: str) -> None:
        """Общий шаг экспорта ИМ: диалог, проверка NDA и запись файла."""
        base = self._session.path
        suggested = (
            base.with_name(export_name(base, fmt="table"))
            if base is not None
            else (self._settings.last_dir or Path.cwd()) / fallback_name
        )
        chosen = QFileDialog.getSaveFileName(
            self,
            "Экспорт определения ИМ",
            str(suggested),
            "Markdown (*.md);;Все файлы (*)",
        )
        if not chosen or not chosen[0]:
            return
        target = Path(chosen[0])
        violations = check_export_location(
            nda=self._store.document.profile.nda,
            destination=target,
        )
        if violations:
            QMessageBox.warning(self, "Экспорт запрещён", "\n".join(i.message for i in violations))
            self._status_label.setText(violations[0].message)
            return
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="\n")
        except OSError as exc:
            QMessageBox.critical(self, "Не удалось записать файл", str(exc))
            self._status_label.setText(str(exc))
            return
        self._settings.last_dir = target.parent
        self._status_label.setText(f"определение выгружено: {target.name}")
        view = self.iml_view
        if view is not None:
            view.set_status_text(f"экспортировано: {target.name}")

    def toggle_territory(self, territory_id: str) -> bool:
        """Исключает территорию или возвращает её в проект (TRD 16.3.3)."""
        if self._session.read_only:
            self._status_label.setText("проект открыт только для чтения")
            return False
        document = self._store.document
        territory = document.profile.territory(territory_id)
        if territory is None:
            return False
        if not territory.excluded and not self._confirm_exclusion(territory_id):
            return False
        if territory.excluded:
            result = restore_territory(document.profile, territory_id)
            text = f"возврат территории {territory_id}"
        else:
            result = exclude_territory(document.profile, territory_id)
            text = f"исключение территории {territory_id}"
        scenes = [
            scene.model_copy(update={"status": "stale"})
            if scene.territory_id == territory_id
            else scene
            for scene in document.world.scenes
        ]
        after = document.model_copy(
            update={
                "profile": result.section,
                "world": document.world.model_copy(update={"scenes": scenes}),
            }
        )
        self._store.set_document(after, text=text)
        return True

    def _confirm_exclusion(self, territory_id: str) -> bool:
        if not self._confirmations_enabled:
            return True
        territory = self._store.document.profile.territory(territory_id)
        title = f"{territory_id} · {territory.display_name}" if territory else territory_id
        answer = QMessageBox.question(
            self,
            "Исключить территорию",
            f"Исключить {title} из проекта?\n\n"
            "Территория останется в файле, но не попадёт в проекцию, сцены, "
            "датасет, отчёты и сводные κ/κ+. Вернуть её можно из меню территории.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Yes

    # --- вкладки редакторов ----------------------------------------------

    def open_section(self, section: str) -> int:
        """Открывает раздел во вкладке редактора."""
        existing = self._tabs.index_of(section)
        if existing >= 0:
            self._tabs.setCurrentIndex(existing)
            return existing
        editor = self._make_section(section)
        return self._tabs.open_editor(section, SECTION_TITLES[section], editor)

    def _section_factories(self) -> dict[str, Any]:
        """Фабрики вкладок для восстановления раскладки."""
        factories: dict[str, Any] = {
            section: (lambda value=section: (SECTION_TITLES[value], self._make_section(value)))
            for section in SECTION_TITLES
        }
        factories[SCENE_KEY] = lambda: (SCENE_TITLE, self._make_scene_view())
        factories[IML_KEY] = lambda: (IML_TITLE, self._make_iml_view())
        factories[AGENT_KEY] = lambda: (AGENT_TITLE, self._make_agent_view())
        factories[MISSION_KEY] = lambda: (MISSION_TITLE, self._make_mission_view())
        factories[SIMULATION_KEY] = lambda: (
            SIMULATION_TITLE,
            self._make_simulation_view(),
        )
        factories[PIPELINE_KEY] = lambda: (PIPELINE_TITLE, self._make_pipeline_view())
        factories[LOGS_KEY] = lambda: (LOGS_TITLE, self._make_logs_view())
        return factories

    def _make_section(self, section: str) -> QWidget:
        """Создаёт редактор раздела: профиль — свой, отчёты — конструктор."""
        editor: QWidget
        if section == "profile":
            editor = ProfileEditor(self._store, self._settings)
        elif section == "reports":
            report_view = ReportView(self._settings)
            report_view.set_project_path(self._session.path)
            editor = report_view
        else:
            tree_editor = SectionEditor(self._model, section)
            tree_editor.navigate_requested.connect(self.navigate_to)
            editor = tree_editor
        self._section_editors[section] = editor
        return editor

    def _make_scene_view(self, territory_id: str | None = None) -> SceneView:
        view = SceneView(
            self._store.document,
            self._settings,
            territory_id=territory_id,
            project_path=self._session.path,
        )
        self._section_editors[SCENE_KEY] = view
        return view

    def open_scene(self, territory_id: str | None = None) -> int:
        """Открывает вкладку 3D-сцены или переключает её на территорию."""
        existing = self._tabs.index_of(SCENE_KEY)
        if existing >= 0:
            self._tabs.setCurrentIndex(existing)
            view = self._section_editors.get(SCENE_KEY)
            if territory_id and isinstance(view, SceneView):
                view.select_territory(territory_id)
            return existing
        return self._tabs.open_editor(
            SCENE_KEY,
            SCENE_TITLE,
            self._make_scene_view(territory_id),
        )

    def _make_iml_view(self, territory_id: str | None = None) -> ImlView:
        view = ImlView(
            self._store,
            self._settings,
            project_path=self._session.path,
            territory_id=territory_id,
        )
        view.scene_requested.connect(lambda tid: self.open_scene(territory_id=tid))
        view.rebuild_requested.connect(self._rebuild_iml_world)
        view.export_requested.connect(self._export_iml)
        view.export_model_requested.connect(self._export_iml_model)
        view.status_message.connect(self._status_label.setText)
        view.set_read_only(self._session.read_only)
        self._section_editors[IML_KEY] = view
        return view

    def open_iml(self, territory_id: str | None = None) -> int:
        """Открывает вкладку имитационной модели или переключает территорию."""
        existing = self._tabs.index_of(IML_KEY)
        if existing >= 0:
            self._tabs.setCurrentIndex(existing)
            view = self._section_editors.get(IML_KEY)
            if territory_id and isinstance(view, ImlView):
                view.select_territory(territory_id)
            return existing
        return self._tabs.open_editor(
            IML_KEY,
            IML_TITLE,
            self._make_iml_view(territory_id),
        )

    def open_territory(self, territory_id: str) -> int:
        """Открывает «Профиль» с выбранной территорией (TRD 16.6)."""
        index = self.open_section("profile")
        editor = self._section_editors.get("profile")
        if isinstance(editor, ProfileEditor):
            editor.select_territory(territory_id)
        return index

    def _make_agent_view(self) -> AgentView:
        view = AgentView(self._store.document, self._settings)
        self._section_editors[AGENT_KEY] = view
        return view

    def open_agent(self) -> int:
        """Открывает вкладку агента или активирует уже открытую."""
        existing = self._tabs.index_of(AGENT_KEY)
        if existing >= 0:
            self._tabs.setCurrentIndex(existing)
            return existing
        return self._tabs.open_editor(AGENT_KEY, AGENT_TITLE, self._make_agent_view())

    def _make_mission_view(self) -> MissionView:
        view = MissionView(self._store, self._settings)
        self._section_editors[MISSION_KEY] = view
        return view

    def open_mission(self) -> int:
        """Открывает вкладку миссии или активирует уже открытую."""
        existing = self._tabs.index_of(MISSION_KEY)
        if existing >= 0:
            self._tabs.setCurrentIndex(existing)
            return existing
        return self._tabs.open_editor(MISSION_KEY, MISSION_TITLE, self._make_mission_view())

    def _make_simulation_view(self) -> SimulationView:
        view = SimulationView(self._store, self._settings)
        self._section_editors[SIMULATION_KEY] = view
        return view

    def open_simulation(self) -> int:
        """Открывает вкладку симуляции или активирует уже открытую."""
        existing = self._tabs.index_of(SIMULATION_KEY)
        if existing >= 0:
            self._tabs.setCurrentIndex(existing)
            return existing
        return self._tabs.open_editor(
            SIMULATION_KEY,
            SIMULATION_TITLE,
            self._make_simulation_view(),
        )

    def _make_pipeline_view(self) -> PipelineView:
        view = PipelineView(self._store, self._settings)
        view.set_project_path(self._session.path)
        self._section_editors[PIPELINE_KEY] = view
        return view

    def open_pipeline(self) -> int:
        """Открывает вкладку конвейеров или активирует уже открытую."""
        existing = self._tabs.index_of(PIPELINE_KEY)
        if existing >= 0:
            self._tabs.setCurrentIndex(existing)
            return existing
        return self._tabs.open_editor(
            PIPELINE_KEY,
            PIPELINE_TITLE,
            self._make_pipeline_view(),
        )

    def _make_logs_view(self) -> LogsView:
        view = LogsView(self._settings)
        view.set_project_path(self._session.path)
        self._section_editors[LOGS_KEY] = view
        return view

    def open_logs(self) -> int:
        """Открывает вкладку журналов или активирует уже открытую."""
        existing = self._tabs.index_of(LOGS_KEY)
        if existing >= 0:
            self._tabs.setCurrentIndex(existing)
            return existing
        return self._tabs.open_editor(LOGS_KEY, LOGS_TITLE, self._make_logs_view())

    def _on_editor_closed(self, key: str) -> None:
        """Закрытая вкладка отписывается от документа и освобождает сцену."""
        editor = self._section_editors.pop(key, None)
        if isinstance(
            editor,
            (
                AgentView,
                ImlView,
                LogsView,
                MissionView,
                PipelineView,
                ProfileEditor,
                ReportView,
                SceneView,
                SimulationView,
            ),
        ):
            editor.dispose()

    def restore_layout(self) -> int:
        """Восстанавливает открытые вкладки прошлого сеанса."""
        return self._tabs.restore_layout(self._section_factories())

    def _restore_layout(self) -> None:
        """Восстанавливает раскладку, если в ней есть знакомые разделы."""
        factories = self._section_factories()
        for section in self._settings.layout:
            factory = factories.get(section)
            if factory is None:
                continue
            title, widget = factory()
            self._tabs.open_editor(section, title, widget)

    def _on_filter_changed(self, text: str) -> None:
        self._model.set_filter(text)
        if text.strip():
            self._tree.expandAll()
        else:
            self._tree.expandToDepth(0)

    def toggle_search(self) -> None:
        """Показывает или скрывает панель поиска."""
        visible = not self._search_dock.isVisible()
        self._search_dock.setVisible(visible)
        if visible:
            self._search_dock.raise_()

    # --- жизненный цикл --------------------------------------------------

    def new_project(self, *, confirm: bool = True) -> bool:
        """Создаёт новый проект в памяти."""
        if confirm and not self._confirm_discard():
            return False
        document = new_project("без имени")
        self._session.detach()
        self._store.reset(document)
        self._bind_document(document)
        self._update_title()
        return True

    def open_project(self, path: Path | None = None, *, confirm: bool = True) -> bool:
        """Открывает проект с диска, предлагая восстановление."""
        if confirm and not self._confirm_discard():
            return False
        target = path
        if target is None:
            chosen = QFileDialog.getOpenFileName(
                self,
                "Открыть проект",
                str(self._settings.last_dir or Path.cwd()),
                "Проект simorph (project.json);;JSON (*.json)",
            )
            if not chosen or not chosen[0]:
                return False
            target = Path(chosen[0])

        try:
            opened = self._session.open(Path(target))
        except StaleLockError as exc:
            answer = QMessageBox.question(
                self,
                "Устаревшая блокировка",
                f"{exc}\n\nСнять блокировку и открыть проект для правки?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            try:
                opened = self._session.open(
                    Path(target),
                    takeover_stale=answer == QMessageBox.StandardButton.Yes,
                    read_only=answer != QMessageBox.StandardButton.Yes,
                )
            except ProjectError as retry_error:
                QMessageBox.critical(self, "Не удалось открыть проект", str(retry_error))
                self._status_label.setText(str(retry_error))
                return False
        except ProjectError as exc:
            QMessageBox.critical(self, "Не удалось открыть проект", str(exc))
            self._status_label.setText(str(exc))
            return False

        document = opened.document
        if opened.recovery_available and not opened.read_only:
            answer = QMessageBox.question(
                self,
                "Восстановление",
                "Найдено автосохранение этого проекта. Восстановить несохранённые изменения?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer == QMessageBox.StandardButton.Yes:
                recovered = self._session.recover()
                if recovered is not None:
                    document = recovered
            self._session.discard_recovery()

        self._store.reset(document)
        self._bind_document(document)
        self._rebuild_recent_menu()
        if opened.read_only:
            holder = opened.lock_holder
            detail = holder.description if holder is not None else "другой экземпляр"
            self._status_label.setText(f"только чтение: проект занят ({detail})")
        elif opened.migrations:
            self._status_label.setText(f"применены миграции: {', '.join(opened.migrations)}")
        return True

    def save_project(self) -> bool:
        """Сохраняет проект; при отсутствии пути спрашивает его."""
        if self._session.read_only:
            self._status_label.setText("проект открыт только для чтения")
            return False
        if self._session.path is None:
            return self.save_project_as()
        return self._save_to(self._session.path)

    def save_project_as(self) -> bool:
        """Сохраняет проект под новым путём."""
        if self._session.read_only:
            self._status_label.setText("проект открыт только для чтения")
            return False
        suggested = self._session.path or (self._settings.last_dir or Path.cwd()) / "project.json"
        chosen = QFileDialog.getSaveFileName(
            self,
            "Сохранить проект",
            str(suggested),
            "Проект simorph (project.json);;JSON (*.json)",
        )
        if not chosen or not chosen[0]:
            return False
        return self._save_to(Path(chosen[0]))

    def _save_to(self, path: Path) -> bool:
        named = apply_default_name(self._store.document)
        if named is not self._store.document:
            self._store.set_document(named, text="имя проекта")
        try:
            self._session.save(self._store.document, path=path)
        except ProjectError as exc:
            QMessageBox.critical(self, "Не удалось сохранить проект", str(exc))
            self._status_label.setText(str(exc))
            return False
        self._store.mark_saved()
        self._update_title()
        self._rebuild_recent_menu()
        pipeline = self._section_editors.get(PIPELINE_KEY)
        if isinstance(pipeline, PipelineView):
            pipeline.set_project_path(self._session.path)
        logs = self._section_editors.get(LOGS_KEY)
        if isinstance(logs, LogsView):
            logs.set_project_path(self._session.path)
        self._status_label.setText(f"сохранено: {path}")
        return True

    def close_project(self) -> bool:
        """Закрывает проект, освобождая состояние окна и блокировку."""
        if not self._confirm_discard():
            return False
        document = new_project("без имени")
        self._session.detach()
        self._store.reset(document)
        self._bind_document(document)
        self._update_title()
        return True

    def autosave(self) -> None:
        """Пишет автосохранение, если есть несохранённые правки."""
        if self._session.read_only or not self._store.is_modified:
            return
        try:
            self._session.autosave(self._store.document)
        except OSError as exc:  # pragma: no cover - редкий сбой диска
            self._status_label.setText(f"автосохранение не удалось: {exc}")

    def _confirm_discard(self) -> bool:
        """Спрашивает подтверждение, если есть несохранённые правки."""
        if not self._confirmations_enabled:
            return True
        if not self._store.is_modified:
            return True
        answer = QMessageBox.question(
            self,
            "Несохранённые изменения",
            "В проекте есть несохранённые изменения. Сохранить перед продолжением?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        if answer == QMessageBox.StandardButton.Save:
            return self.save_project()
        return True

    # --- оформление ------------------------------------------------------

    def switch_theme(self, name: str) -> str:
        """Переключает тему без перезапуска приложения."""
        self._current_theme = theme.apply_theme(_app(), name)
        self._settings.theme = name
        action = self._theme_actions.get(name)
        if action is not None:
            action.setChecked(True)
        return self._current_theme

    @property
    def current_theme(self) -> str:
        return self._current_theme

    def _update_title(self) -> None:
        # При разрушении окна стек правок может умереть раньше сигнала.
        if not isValid(self._store.stack):
            return
        mark = " *" if self._store.is_modified else ""
        document_name = self._store.document.name
        file_name = self._session.path.name if self._session.path is not None else ""
        if file_name and file_name != document_name:
            name = f"{document_name} ({file_name})"
        else:
            name = document_name or "без имени"
        access = " [только чтение]" if self._session.read_only else ""
        self.setWindowTitle(f"simorph — {name}{mark}{access}")
        self.setWindowModified(self._store.is_modified)

    def _update_status(self) -> None:
        errors = sum(1 for item in self._issues if item.severity == "error")
        warnings = len(self._issues) - errors
        note = (
            f"{NO_TERRITORIES_NOTE} · " if has_no_active_territories(self._store.document) else ""
        )
        self._status_label.setText(
            f"{self._read_only_prefix()}{note}объектов: {len(self._model.walk())}"
            f" · ошибок: {errors} · предупреждений: {warnings}"
        )

    def _rebuild_recent_menu(self) -> None:
        self._recent_menu.clear()
        recent = self._settings.recent_projects
        if not recent:
            placeholder = self._recent_menu.addAction("пусто")
            placeholder.setEnabled(False)
            return
        for path in recent:
            action = self._recent_menu.addAction(str(path))
            action.triggered.connect(lambda _checked=False, target=path: self.open_project(target))
        self._recent_menu.addSeparator()
        clear = self._recent_menu.addAction("Очистить список")
        clear.triggered.connect(self._clear_recent)

    def _clear_recent(self) -> None:
        self._settings.clear_recent()
        self._rebuild_recent_menu()

    # --- закрытие --------------------------------------------------------

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._confirm_discard():
            event.ignore()
            return
        self._session.discard_recovery()
        self._session.close()
        self._tabs.save_layout()
        self._settings.sync()
        super().closeEvent(event)


def _app() -> QApplication:
    """Текущее приложение; создаётся, если окно строят вне ``main``."""
    existing = QApplication.instance()
    if isinstance(existing, QApplication):
        return existing
    return QApplication([])
