"""Вкладка профиля заказчика: JSON, таблица параметров и проекция (T3-02…T3-05).

Вкладка показывает раздел ``profile`` в трёх видах:

- JSON профиля с подсветкой, сворачиванием блоков и переходом к ошибке;
- таблицу параметров выбранной территории: класс и целевой вектор правятся
  прямо в ней и сразу попадают в документ (одна команда undo на правку);
- проекцию в ``P_gen``/``P_sim``/``P_hw`` и показатели κ/κ+ по территории.

Территория выбирается в тулбаре; исключённые территории видны с пометкой
и не участвуют в сводных κ/κ+ и векторах проекта (TRD 16.3.3).

Правка JSON применяется к документу целиком: раздел проходит ту же проверку
схемой, что и при открытии проекта, поэтому невалидный JSON не может попасть
в файл (G3-02). Неизвестные поля при импорте не теряются — они уходят в
``extra`` и возвращаются при экспорте (T3-01).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from simorph.core.errors import ProjectError, ProjectValidationError
from simorph.core.factory import DEMO_CUSTOMER_ID
from simorph.core.issues import Issue, Severity
from simorph.core.models.profile import (
    CustomerSection,
    ProfileParameter,
    ProfileSection,
    TerritorySection,
)
from simorph.core.profile import (
    BLOCK_TITLES,
    ConflictAction,
    CustomerMatch,
    MergeConflictError,
    MergeError,
    MergeResult,
    NdaViolation,
    ProjectionResult,
    SchemaIssue,
    TerritoryConflict,
    TerritoryNotFoundError,
    UnknownField,
    completeness,
    exclude_territory,
    export_profile_payload,
    import_profile_payload,
    is_registry_payload,
    load_import_source_text,
    merge_profiles,
    parse_profile_json,
    project_profile,
    restore_territory,
    territory_completeness,
    validate_profile_payload,
)
from simorph.core.profile.exporting import dump_profile_export
from simorph.core.profile.import_source import ImportSource
from simorph.core.profile.projection import project_territory
from simorph.core.tree import build_profile_tree, leaf_paths, render_tree_markdown
from simorph.core.world import ensure_scenes
from simorph.settings import ApplicationSettings
from simorph.ui.commands import DocumentStore
from simorph.ui.import_wizard import ImportWizard
from simorph.ui.json_editor import JsonEditor
from simorph.ui.profile_import import ImportIssuesDialog

__all__ = ["ProfileEditor"]

#: Задержка проверки JSON после правки, мс.
CHECK_DELAY_MS = 300

#: Подписи колонок таблицы параметров.
_PARAMETER_COLUMNS = ("№", "Блок", "Класс", "Вектор", "Ключи проекции", "Значение", "Ед.")

#: Подписи колонок таблицы проекции.
_PROJECTION_COLUMNS = ("Параметр", "Класс", "Вектор", "Ключи", "Значение", "Ед.")

#: Пустой вариант в выпадающих списках класса и вектора.
_EMPTY = "—"

#: Фон параметра без класса.
_UNMARKED_COLOR = QColor("#7a3a37")
_UNMARKED_COLOR.setAlpha(90)

#: Цвет текста ошибки.
_ERROR_STYLE = "color: #e5534b;"


class ProfileEditor(QWidget):
    """Редактор раздела ``profile``."""

    def __init__(
        self,
        store: DocumentStore,
        settings: ApplicationSettings,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._store = store
        self._settings = settings
        self._suppress = False
        self._dirty = False
        self._unknown: list[UnknownField] = []
        self._issues: list[Issue] = []
        self._projection = ProjectionResult()
        self._territory_index = 0
        self._combo_suppress = False
        self.setObjectName("editor_profile")

        self._editor = JsonEditor()
        self._editor.textChanged.connect(self._on_text_changed)

        self._table = QTableWidget(0, len(_PARAMETER_COLUMNS))
        self._table.setHorizontalHeaderLabels(list(_PARAMETER_COLUMNS))
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)

        self._projection_table = QTableWidget(0, len(_PROJECTION_COLUMNS))
        self._projection_table.setHorizontalHeaderLabels(list(_PROJECTION_COLUMNS))
        self._projection_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._projection_table.verticalHeader().setVisible(False)

        self._report = QPlainTextEdit()
        self._report.setReadOnly(True)
        self._report.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)

        right = QTabWidget()
        right.addTab(self._table, "Параметры")
        right.addTab(self._projection_table, "Проекция")
        right.addTab(self._report, "Отчёт")

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._editor)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

        self._kappa_label = QLabel("")
        self._kappa_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        self._status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addLayout(self._build_toolbar())
        layout.addWidget(splitter, 1)
        layout.addWidget(self._kappa_label)
        layout.addWidget(self._status_label)

        self._check_timer = QTimer(self)
        self._check_timer.setSingleShot(True)
        self._check_timer.setInterval(CHECK_DELAY_MS)
        self._check_timer.timeout.connect(self.check_text)

        self._store.add_listener(self._on_document_changed)
        self.destroyed.connect(self._on_destroyed)
        saved = settings.territory_id
        self.refresh()
        if saved is not None:
            self.select_territory(saved)

    # --- построение -----------------------------------------------------

    def _build_toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self._apply_button = QPushButton("Применить JSON")
        self._apply_button.setToolTip("Проверить JSON и записать профиль в проект")
        self._apply_button.clicked.connect(self.apply_text)

        self._territory_combo = QComboBox()
        self._territory_combo.setToolTip("Территория, параметры которой показывает таблица")
        self._territory_combo.currentIndexChanged.connect(self._on_territory_changed)
        self._territory_combo.setMinimumWidth(220)

        import_button = QPushButton("Импорт…")
        import_button.clicked.connect(lambda: self.import_file())
        export_button = QPushButton("Экспорт…")
        export_button.clicked.connect(lambda: self.export_file())

        self._exclude_button = QPushButton("Исключить из проекта")
        self._exclude_button.setToolTip(
            "Территория останется в файле, но не попадёт в сцены, проекцию и сводки"
        )
        self._exclude_button.clicked.connect(self.toggle_exclusion)

        fold_button = QPushButton("Свернуть блоки")
        fold_button.clicked.connect(lambda: self._editor.fold_all())
        unfold_button = QPushButton("Развернуть")
        unfold_button.clicked.connect(lambda: self._editor.unfold_all())

        self._nda_badge = QLabel("NDA")
        self._nda_badge.setStyleSheet(
            "color: #ffffff; background-color: #8b3a3a; padding: 2px 8px; border-radius: 3px;"
        )
        self._nda_badge.setVisible(False)

        for widget in (
            self._apply_button,
            self._territory_combo,
            import_button,
            export_button,
            self._exclude_button,
            fold_button,
            unfold_button,
            self._nda_badge,
        ):
            row.addWidget(widget)
        row.addStretch(1)
        return row

    # --- состояние ------------------------------------------------------

    @property
    def section(self) -> ProfileSection:
        return self._store.document.profile

    @property
    def territory(self) -> TerritorySection | None:
        """Территория, выбранная в тулбаре."""
        territories = self.section.territories
        if not territories:
            return None
        index = min(max(0, self._territory_index), len(territories) - 1)
        return territories[index]

    @property
    def territory_index(self) -> int:
        return self._territory_index

    @property
    def editor(self) -> JsonEditor:
        return self._editor

    @property
    def table(self) -> QTableWidget:
        return self._table

    @property
    def projection_table(self) -> QTableWidget:
        return self._projection_table

    @property
    def projection(self) -> ProjectionResult:
        return self._projection

    @property
    def unknown_fields(self) -> list[UnknownField]:
        return list(self._unknown)

    @property
    def status_text(self) -> str:
        return self._status_label.text()

    @property
    def metrics_text(self) -> str:
        """Строка κ/κ+ и числа параметров в векторах."""
        return self._kappa_label.text()

    def _on_document_changed(self, _document: object) -> None:
        self.refresh()

    def _on_destroyed(self) -> None:
        self._store.remove_listener(self._on_document_changed)

    def dispose(self) -> None:
        """Отписывается от документа: вкладка закрыта."""
        self._check_timer.stop()
        self._store.remove_listener(self._on_document_changed)

    def refresh(self) -> None:
        """Перестраивает таблицы и, если JSON не правился, текст редактора."""
        if not self._dirty:
            self._suppress = True
            self._editor.setPlainText(_section_text(self.section))
            self._suppress = False
        self._nda_badge.setVisible(self.section.nda)
        self._fill_territories()
        self._remember_territory()
        self._rebuild_table()
        self.check_text()

    def _fill_territories(self) -> None:
        """Обновляет список территорий, сохраняя выбранную."""
        territories = self.section.territories
        if not territories:
            self._territory_index = 0
            self._combo_suppress = True
            self._territory_combo.clear()
            self._combo_suppress = False
            self._update_exclusion_button()
            return
        self._territory_index = min(self._territory_index, len(territories) - 1)
        self._combo_suppress = True
        self._territory_combo.clear()
        for item in territories:
            title = item.display_name
            if item.excluded:
                title = f"{title} (исключена)"
            self._territory_combo.addItem(f"{item.territory_id} · {title}")
        self._territory_combo.setCurrentIndex(self._territory_index)
        self._combo_suppress = False
        self._update_exclusion_button()

    def _update_exclusion_button(self) -> None:
        """Подпись кнопки зависит от состояния выбранной территории."""
        territory = self.territory
        if territory is None:
            self._exclude_button.setEnabled(False)
            self._exclude_button.setText("Исключить из проекта")
            return
        self._exclude_button.setEnabled(True)
        if territory.excluded:
            self._exclude_button.setText("Вернуть в проект")
            self._exclude_button.setToolTip("Снять признак исключения и пересобрать сцену")
        else:
            self._exclude_button.setText("Исключить из проекта")
            self._exclude_button.setToolTip(
                "Территория останется в файле, но не попадёт в сцены, проекцию и сводки"
            )

    def _on_territory_changed(self, index: int) -> None:
        if self._combo_suppress or index < 0:
            return
        self._territory_index = index
        self._remember_territory()
        self._update_exclusion_button()
        self._rebuild_table()
        territory = self.territory
        if territory is not None:
            self._update_territory_preview(territory)

    def _remember_territory(self) -> None:
        """Запоминает выбор территории: он же задаёт словарь ИМ для журнала."""
        territory = self.territory
        if territory is not None:
            self._settings.territory_id = territory.territory_id

    def select_territory(self, territory_id: str) -> bool:
        """Показывает территорию по идентификатору (TRD 16.6)."""
        for index, item in enumerate(self.section.territories):
            if item.territory_id != territory_id:
                continue
            self._territory_index = index
            self._remember_territory()
            self._fill_territories()
            self._rebuild_table()
            self._update_territory_preview(item)
            return True
        return False

    # --- JSON -----------------------------------------------------------

    def _on_text_changed(self) -> None:
        if self._suppress:
            return
        self._dirty = True
        self._check_timer.start()

    def check_text(self) -> bool:
        """Проверяет текст без записи в документ; ``False`` при ошибке."""
        try:
            payload = parse_profile_json(self._editor.toPlainText())
            imported = import_profile_payload(payload)
        except ProjectValidationError as exc:
            self._editor.clear_error()
            self._set_error(_describe_issues(exc.issues))
            return False
        except ProjectError as exc:
            line = getattr(exc, "line", None)
            if line is not None:
                self._editor.highlight_error(line, getattr(exc, "column", 1))
            self._set_error(str(exc))
            return False

        self._editor.clear_error()
        self._unknown = list(imported.unknown)
        self._issues = list(imported.issues)
        self._apply_button.setEnabled(True)
        self._update_preview(imported.section)
        return True

    def apply_text(self) -> bool:
        """Записывает профиль из JSON в документ одной командой undo."""
        try:
            payload = parse_profile_json(self._editor.toPlainText())
            imported = import_profile_payload(payload)
        except ProjectError as exc:
            line = getattr(exc, "line", None)
            if line is not None:
                self._editor.highlight_error(line, getattr(exc, "column", 1))
            self._set_error(str(exc))
            return False

        current = {item.territory_id: item for item in self.section.territories}
        affected = [
            item.territory_id
            for item in imported.section.territories
            if current.get(item.territory_id) != item
        ]
        self._apply_profile(imported.section, affected=affected, text="изменение профиля")
        self._status_label.setStyleSheet("")
        self._status_label.setText(self._report_text(self.section, applied=True))
        return True

    # --- таблица параметров ---------------------------------------------

    def _rebuild_table(self) -> None:
        territory = self.territory
        parameters = territory.parameters if territory is not None else []
        self._table.blockSignals(True)
        self._table.setRowCount(len(parameters))
        for row, parameter in enumerate(parameters):
            self._table.setItem(row, 0, _cell(parameter.id, parameter))
            block = parameter.block
            self._table.setItem(
                row, 1, _cell(BLOCK_TITLES.get(block or "", block or _EMPTY), parameter)
            )
            self._table.setCellWidget(row, 2, self._class_combo(row, parameter.klass))
            self._table.setCellWidget(row, 3, self._target_combo(row, parameter.target))
            self._table.setItem(row, 4, _cell(", ".join(parameter.projection) or _EMPTY, parameter))
            self._table.setItem(row, 5, _cell(_value_text(parameter), parameter))
            self._table.setItem(row, 6, _cell(parameter.unit or _EMPTY, parameter))
        self._table.blockSignals(False)
        self._table.resizeColumnsToContents()
        self._table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)

    def _class_combo(self, row: int, value: str | None) -> QComboBox:
        combo = _combo((None, "C", "E", "M", "N"), value)
        if value is None:
            combo.setStyleSheet(f"background-color: {_UNMARKED_COLOR.name()};")
        combo.currentIndexChanged.connect(
            lambda _index, target=row, widget=combo: self._set_parameter_value(
                target, "class", widget.currentData()
            )
        )
        return combo

    def _target_combo(self, row: int, value: str | None) -> QComboBox:
        combo = _combo((None, "P_gen", "P_sim", "P_hw"), value)
        combo.currentIndexChanged.connect(
            lambda _index, target=row, widget=combo: self._set_parameter_value(
                target, "target", widget.currentData()
            )
        )
        return combo

    def _set_parameter_value(self, row: int, field: str, value: Any) -> None:
        path = f"profile.territories.{self._territory_index}.parameters.{row}.{field}"
        try:
            self._store.set_value(path, value)
        except ProjectError as exc:
            self._rebuild_table()
            self._set_error(str(exc), blocking=False)

    # --- предпросмотр ---------------------------------------------------

    def _update_preview(self, section: ProfileSection) -> None:
        metrics = completeness(section)
        self._projection = project_profile(section)
        counts = self._projection.counts()
        self._kappa_label.setText(
            f"κ {metrics.kappa_text} ({metrics.kappa_percent:.1f} %)"
            f" · κ+ {metrics.kappa_plus_text} ({metrics.kappa_plus_percent:.1f} %)"
            f" · векторы P_gen {counts['P_gen']} / P_sim {counts['P_sim']}"
            f" / P_hw {counts['P_hw']}"
        )
        self._fill_projection_table(self._projection)
        report = self._report_text(section)
        self._report.setPlainText(report)
        self._status_label.setText(report)
        self._status_label.setStyleSheet("" if self._projection.ready else _ERROR_STYLE)

    def _update_territory_preview(self, territory: TerritorySection) -> None:
        """Показатели одной территории при переключении в тулбаре."""
        metrics = territory_completeness(territory)
        projection = project_territory(territory, index=self._territory_index)
        counts = projection.counts()
        self._kappa_label.setText(
            f"территория {territory.territory_id}: κ {metrics.kappa_text}"
            f" ({metrics.kappa_percent:.1f} %)"
            f" · κ+ {metrics.kappa_plus_text} ({metrics.kappa_plus_percent:.1f} %)"
            f" · векторы P_gen {counts['P_gen']} / P_sim {counts['P_sim']}"
            f" / P_hw {counts['P_hw']}"
        )
        self._fill_projection_table(projection)

    def _fill_projection_table(self, projection: ProjectionResult) -> None:
        rows = [
            entry
            for target in ("P_gen", "P_sim", "P_hw")
            for entry in projection.vectors.get(target, [])
        ]
        self._projection_table.setRowCount(len(rows))
        for row, entry in enumerate(rows):
            self._projection_table.setItem(row, 0, _plain(entry.parameter_id))
            self._projection_table.setItem(row, 1, _plain(entry.klass))
            self._projection_table.setItem(row, 2, _plain(entry.target))
            self._projection_table.setItem(row, 3, _plain(", ".join(entry.keys) or _EMPTY))
            self._projection_table.setItem(row, 4, _plain(str(entry.value)))
            self._projection_table.setItem(row, 5, _plain(entry.unit or _EMPTY))
        self._projection_table.resizeColumnsToContents()
        self._projection_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Stretch
        )

    def _report_text(self, section: ProfileSection, *, applied: bool = False) -> str:
        metrics = completeness(section)
        active = section.active_territories()
        lines = [
            f"заказчик: {section.customer.display_name or _EMPTY}",
            f"NDA: {'да' if section.nda else 'нет'}",
            f"территорий: {len(section.territories)} (в проекте {len(active)})",
            f"параметров: {metrics.total}, без класса: {metrics.unmarked}",
            f"κ = {metrics.kappa_text}, κ+ = {metrics.kappa_plus_text}",
        ]
        if self._unknown:
            lines.append(f"неизвестных полей сохранено: {len(self._unknown)}")
            lines.extend(f"  {item.path}.{item.name}" for item in self._unknown)
        if self._projection.uncovered:
            lines.append(f"не покрыто векторами: {len(self._projection.uncovered)}")
        for item in self._projection.issues:
            lines.append(f"  {item.path}: {item.message}")
        for item in self._issues:
            lines.append(f"  {item.path}: {item.message}")
        if not self._projection.ready:
            lines.append("проекция заблокирована: разметьте классы и векторы")
        elif applied:
            lines.append("профиль записан в проект")
        return "\n".join(lines)

    def _set_error(self, message: str, *, blocking: bool = True) -> None:
        if blocking:
            self._apply_button.setEnabled(False)
        self._status_label.setText(message)
        self._status_label.setStyleSheet(_ERROR_STYLE)

    # --- слияние и исключение -------------------------------------------

    def _apply_profile(
        self,
        section: ProfileSection,
        *,
        affected: list[str] | tuple[str, ...] = (),
        text: str,
    ) -> None:
        """Заменяет профиль одной командой undo и помечает сцены stale.

        Слияние и исключение затрагивают сразу два раздела: профиль и статус
        сцены. Одна команда — один шаг отмены, поэтому документ собирается
        целиком до записи в историю.
        """
        document = self._store.document
        changed = set(affected)
        scenes = [
            scene.model_copy(update={"status": "stale"}) if scene.territory_id in changed else scene
            for scene in document.world.scenes
        ]
        world = ensure_scenes(document.world.model_copy(update={"scenes": scenes}), section)
        after = document.model_copy(update={"profile": section, "world": world})
        self._dirty = False
        if after == document:
            self.refresh()
            return
        self._store.set_document(after, text=text)

    def _restore_editor(self) -> None:
        """Возвращает редактор к профилю проекта после отменённого импорта."""
        self._dirty = False
        self.refresh()

    def _confirm_exclusion(self, territory: TerritorySection) -> bool:
        answer = QMessageBox.question(
            self,
            "Исключить территорию",
            f"Исключить {territory.territory_id} · {territory.display_name} из проекта?\n\n"
            "Территория останется в файле, но не попадёт в проекцию, сцены, датасет, "
            "отчёты и сводные κ/κ+. Вернуть её можно той же кнопкой.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _confirm_name_only(self, match: CustomerMatch) -> bool:
        missing = ", ".join(match.missing) or "customer_id, inn, region"
        answer = QMessageBox.question(
            self,
            "Подтверждение заказчика",
            "Имя заказчика совпало, но подтверждающих полей нет: "
            f"{missing}.\n\nСлить профили в один проект?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _ask_conflict(self, conflict: TerritoryConflict) -> ConflictAction | None:
        """Исход одного конфликта территории; ``None`` — отмена импорта."""
        box = QMessageBox(self)
        box.setWindowTitle("Конфликт территории")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(
            f"Территория {conflict.display_name!r} уже есть в проекте ({conflict.territory_id})."
        )
        box.setInformativeText("Заменить её, добавить копию с новым именем или пропустить?")
        replace = box.addButton("Заменить", QMessageBox.ButtonRole.AcceptRole)
        rename = box.addButton("Переименовать", QMessageBox.ButtonRole.AcceptRole)
        skip = box.addButton("Пропустить", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Отмена", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(rename)
        box.exec()
        clicked = box.clickedButton()
        if clicked is replace:
            return "replace"
        if clicked is rename:
            return "rename"
        if clicked is skip:
            return "skip"
        return None

    def _ask_conflict_resolutions(
        self, conflicts: list[TerritoryConflict]
    ) -> dict[int, ConflictAction] | None:
        """Спрашивает исход по каждому конфликту; ``None`` — отмена."""
        resolutions: dict[int, ConflictAction] = {}
        for conflict in conflicts:
            action = self._ask_conflict(conflict)
            if action is None:
                return None
            resolutions[conflict.incoming_index] = action
        return resolutions

    def _show_merge_error(self, error: MergeError) -> None:
        QMessageBox.warning(self, "Слияние запрещено", str(error))
        self._set_error(str(error))

    def _merge_import(
        self,
        incoming: ProfileSection,
        *,
        base: ProfileSection | None = None,
    ) -> MergeResult | None:
        """Сливает импортируемый профиль с открытым; ``None`` — отказ."""
        current = base if base is not None else self.section
        try:
            result = merge_profiles(current, incoming)
        except MergeConflictError as exc:
            resolutions = self._ask_conflict_resolutions(exc.conflicts)
            if resolutions is None:
                self._restore_editor()
                return None
            try:
                result = merge_profiles(current, incoming, resolutions=resolutions)
            except MergeError as merge_exc:
                self._show_merge_error(merge_exc)
                self._restore_editor()
                return None
        except MergeError as exc:
            if exc.match is None or not exc.match.needs_confirmation:
                self._show_merge_error(exc)
                self._restore_editor()
                return None
            if not self._confirm_name_only(exc.match):
                self._restore_editor()
                return None
            try:
                result = merge_profiles(current, incoming, confirm_name_only=True)
            except MergeError as merge_exc:
                self._show_merge_error(merge_exc)
                self._restore_editor()
                return None
        self._apply_profile(
            result.section,
            affected=result.affected_territory_ids,
            text="слияние профиля",
        )
        return result

    def _merge_summary(self, name: str, result: MergeResult) -> str:
        parts = [f"импортировано: {name}"]
        if result.added:
            parts.append("добавлено " + ", ".join(result.added))
        if result.replaced:
            parts.append("заменено " + ", ".join(result.replaced))
        if result.renamed:
            parts.append("переименовано " + ", ".join(result.renamed))
        if result.skipped:
            parts.append("пропущено " + ", ".join(result.skipped))
        return "; ".join(parts)

    def toggle_exclusion(self) -> bool:
        """Исключает выбранную территорию или возвращает её в проект."""
        territory = self.territory
        if territory is None:
            return False
        try:
            if territory.excluded:
                result = restore_territory(self.section, territory.territory_id)
                text = f"возврат территории {territory.territory_id}"
            else:
                if not self._confirm_exclusion(territory):
                    return False
                result = exclude_territory(self.section, territory.territory_id)
                text = f"исключение территории {territory.territory_id}"
        except TerritoryNotFoundError as exc:
            self._set_error(str(exc), blocking=False)
            return False
        self._apply_profile(result.section, affected=[result.territory_id], text=text)
        return True

    # --- файлы ----------------------------------------------------------

    def import_file(self, path: Path | None = None) -> bool:
        """Импортирует профиль: без пути открывает мастер, с путём — сразу.

        Мастер нужен человеку: он показывает заказчика, территории и задание
        до записи в проект. Явный путь используется тестами и сценариями,
        где выбор файла уже сделан.
        """
        if path is None:
            return self.open_import_wizard()
        target = path
        try:
            text = target.read_text(encoding="utf-8")
        except OSError as exc:
            self._set_error(f"не удалось прочитать {target}: {exc}")
            return False

        self._settings.last_dir = target.parent
        if _is_registry_text(text):
            # Реестр — не профиль: его территории собирает конвертер, а не
            # редактор JSON, поэтому путь без мастера идёт через источник.
            return self._import_registry(target, text)
        self._suppress = True
        self._editor.setPlainText(text)
        self._suppress = False
        self._dirty = True
        try:
            payload = parse_profile_json(text)
        except ProjectError as exc:
            line = getattr(exc, "line", None)
            if line is not None:
                self._editor.highlight_error(line, getattr(exc, "column", 1))
            self._set_error(str(exc))
            return False
        issues = validate_profile_payload(payload)
        if any(item.severity is Severity.ERROR for item in issues):
            self._report_schema_issues(issues, text)
            return False
        if not self.check_text():
            return False
        imported = import_profile_payload(payload)
        if self.section.territories:
            merged = self._merge_import(imported.section)
            if merged is None:
                return False
            self._unknown = list(imported.unknown)
            self._status_label.setStyleSheet("")
            self._status_label.setText(self._merge_summary(target.name, merged))
            return True
        if not self.apply_text():
            return False
        self._unknown = list(imported.unknown)
        self._status_label.setStyleSheet("")
        self._status_label.setText(
            f"импортировано: {target.name}; неизвестных полей {len(self._unknown)}"
        )
        return True

    def open_import_wizard(self) -> bool:
        """Открывает мастер импорта и применяет выбранные территории.

        Заказчик переносится из файла, если это подтверждено в мастере:
        имя компании общее для проекта, поэтому замена выполняется в базовом
        профиле до слияния — иначе правило совпадения заказчиков не пустило
        бы территории реестра в демо-проект.
        """
        wizard = ImportWizard(settings=self._settings, current=self.section, parent=self)
        if wizard.exec() != int(QDialog.DialogCode.Accepted):
            return False
        section = wizard.section
        source = wizard.source
        if section is None or source is None:
            return False
        return self._apply_import_source(source, section=section, override=wizard.customer_override)

    def _apply_import_source(
        self,
        source: ImportSource,
        *,
        section: ProfileSection,
        override: CustomerSection | None = None,
    ) -> bool:
        """Записывает выбранные территории в проект одной командой undo."""
        base = self.section
        if override is not None:
            base = base.model_copy(update={"customer": override})
        unknown = list(source.unknown)
        name = source.path.name
        if base.territories:
            merged = self._merge_import(section, base=base)
            if merged is None:
                return False
            self._unknown = unknown
            self.refresh()
            text = self._merge_summary(name, merged)
            if override is not None:
                text += f"; заказчик: {override.display_name}"
            self._status_label.setStyleSheet("")
            self._status_label.setText(text)
            return True
        self._dirty = False
        affected = [item.territory_id for item in section.territories]
        self._apply_profile(section, affected=affected, text="импорт профиля")
        self._unknown = unknown
        self.refresh()
        self._status_label.setStyleSheet("")
        self._status_label.setText(
            f"импортировано: {name}; территорий {len(section.territories)}"
            f"; неизвестных полей {len(unknown)}"
        )
        return True

    def _import_registry(self, target: Path, text: str) -> bool:
        """Импортирует реестр заказчика без мастера: все профили реестра.

        Заказчик переносится по тому же правилу, что и в мастере: в
        демо-проекте и проекте без территорий — всегда, иначе слияние
        отвергло бы территории реестра из-за другого имени заказчика.
        """
        try:
            source = load_import_source_text(text, name=target.name, path=target)
        except ProjectError as exc:
            self._set_error(str(exc))
            return False
        current = self.section.customer
        demo = current.customer_id == DEMO_CUSTOMER_ID or not self.section.territories
        override = source.customer if demo else None
        return self._apply_import_source(source, section=source.section, override=override)

    def _report_schema_issues(self, issues: list[SchemaIssue], text: str) -> None:
        """Показывает ошибки схемы; проект при этом не меняется."""
        errors = [item for item in issues if item.severity is Severity.ERROR]
        self._set_error("\n".join(f"{item.pointer}: {item.message}" for item in errors))
        ImportIssuesDialog(errors, editor=self._editor, text=text, parent=self).exec()

    def export_file(self, path: Path | None = None, *, fmt: str = "json") -> bool:
        """Пишет профиль с версией и хэшем либо выгружает дерево в Markdown.

        ``fmt="json"`` — экспорт профиля (как раньше), ``fmt="md"`` —
        выгрузка дерева тем же обходом, что у экрана (16.5.3). Изоляция NDA
        действует для обоих форматов: путь проверяется до записи.
        """
        target = path
        if target is None:
            suggested_dir = self._settings.last_dir or Path.cwd()
            suggested = suggested_dir / ("profile.md" if fmt == "md" else "profile.json")
            chosen, selected = QFileDialog.getSaveFileName(
                self,
                "Экспорт профиля",
                str(suggested),
                "Профиль (JSON);;Дерево (Markdown);;JSON (*.json);;Markdown (*.md)",
            )
            if not chosen:
                return False
            target = Path(chosen)
            if "Markdown" in selected or target.suffix.lower() == ".md":
                fmt = "md"
        if fmt == "md":
            return self._export_tree(target)
        try:
            payload = export_profile_payload(self.section, destination=target)
        except NdaViolation as exc:
            QMessageBox.warning(self, "Экспорт запрещён", str(exc))
            self._set_error(str(exc), blocking=False)
            return False
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(dump_profile_export(payload), encoding="utf-8", newline="\n")
        self._settings.last_dir = target.parent
        self._status_label.setStyleSheet("")
        self._status_label.setText(f"экспортировано: {target} · {payload['hash']}")
        return True

    def _export_tree(self, target: Path) -> bool:
        """Выгрузка дерева профиля в Markdown с проверкой NDA-каталога."""
        try:
            payload = export_profile_payload(self.section, destination=target)
        except NdaViolation as exc:
            QMessageBox.warning(self, "Экспорт запрещён", str(exc))
            self._set_error(str(exc), blocking=False)
            return False
        tree = build_profile_tree(self.section, self._store.document.world)
        text = render_tree_markdown(tree, title=f"Профиль: {self._store.document.name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        self._settings.last_dir = target.parent
        self._status_label.setStyleSheet("")
        self._status_label.setText(
            f"выгружено дерево: {target} · листьев {len(leaf_paths(tree))} · {payload['hash']}"
        )
        return True


def _combo(options: tuple[str | None, ...], value: str | None) -> QComboBox:
    combo = QComboBox()
    for option in options:
        combo.addItem(option or _EMPTY, option)
    index = combo.findData(value)
    combo.setCurrentIndex(index if index >= 0 else 0)
    return combo


def _plain(text: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


def _cell(text: str, parameter: ProfileParameter) -> QTableWidgetItem:
    item = _plain(text)
    if parameter.klass is None:
        item.setBackground(_UNMARKED_COLOR)
        item.setToolTip("класс не указан: проекция заблокирована")
    return item


def _value_text(parameter: ProfileParameter) -> str:
    if parameter.range is not None:
        return f"{parameter.range[0]}…{parameter.range[1]}"
    return str(parameter.value)


def _is_registry_text(text: str) -> bool:
    """Текст файла — реестр заказчика, а не профиль Симурфа."""
    try:
        payload = parse_profile_json(text)
    except ProjectError:
        return False
    return is_registry_payload(payload)


def _describe_issues(issues: list[Issue]) -> str:
    return "\n".join(f"{item.path}: {item.message}" for item in issues)


def _section_text(section: ProfileSection) -> str:
    """Читаемый JSON раздела для редактора."""
    payload = section.model_dump(mode="json", by_alias=True)
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
