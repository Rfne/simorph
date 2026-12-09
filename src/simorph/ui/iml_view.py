"""Вкладка «Имитационная модель»: таблица ключей и карточка записи (T19-01…T19-07).

Окно — рабочее место для словаря: слева таблица ключей территории со
статусом, справа карточка выбранной записи, снизу команды. Правка идёт
формой, а не свободным JSON: ``transform.op`` выбирается из перечня,
поэтому произвольное выражение ввести нельзя (NFR-SEC-01).

Правка записи — одна команда undo своего стека: история словаря не
смешивается с историей проекта. Проверка выполняется после каждой правки
и при «Проверить»; ошибка блокирует сохранение и перестроение, а замечание
называет ключ и поле.

«Перестроить мир» вызывает существующий конвейер через
``core/iml/mapping.py``: сигнал получает главное окно, обновляет хэш
раскладки сцены и не запускает симуляцию. Окно не дублирует пульт
симуляции (TRD 16.10.3).

В режиме «только чтение» (проект занят) правка, сохранение и перестроение
недоступны, просмотр, поиск, проверка и экспорт работают.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QModelIndex, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeySequence,
    QPainter,
    QPalette,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from simorph.core.canonical import payload_hash
from simorph.core.errors import ProjectFormatError, ProjectNotFoundError
from simorph.core.iml import (
    ImlDefinition,
    ImlDocument,
    ImlDynamics,
    ImlEntry,
    ImlProfileLink,
    ImlTerritory,
    ImlTransform,
    ImlWorldLink,
    bootstrap_definition,
    check_definition,
    check_nda_location,
    iml_id_for,
    iml_path,
    load_definition,
    save_definition,
    validate_iml_payload,
)
from simorph.core.iml.model import (
    UNMATCHED_NOTE,
    DynamicsModel,
    DynamicsUpdate,
    ImlRuleKind,
    TransformOp,
)
from simorph.core.issues import Issue, IssueCode, Severity, has_errors
from simorph.core.models.profile import ProfileParameter
from simorph.core.models.project import ProjectDocument
from simorph.core.profile import profile_hash
from simorph.core.world.layout import SceneCategory
from simorph.core.world.status import scene_status
from simorph.settings import ApplicationSettings
from simorph.ui.commands import DocumentStore
from simorph.ui.iml_model import (
    COLUMN_TITLES,
    COLUMN_WIDTHS,
    COMPACT_COLUMNS,
    KEY_ROLE,
    STATUS_GLYPHS,
    STATUS_ROLE,
    EntryStatus,
    ImlKeyModel,
    path_key,
)
from simorph.ui.iml_store import ImlDocumentStore
from simorph.ui.json_tree import DENSITY_HEIGHT, DENSITY_TITLES, ROW_MARGIN, TreeDensity

__all__ = [
    "CATEGORY_TITLES",
    "DYNAMICS_MODELS",
    "IML_RULE_TITLES",
    "TRANSFORM_TITLES",
    "ImlEntryForm",
    "ImlKeyDelegate",
    "ImlView",
]

#: Подписи правил словаря.
IML_RULE_TITLES: dict[str, str] = {
    "one_to_one": "один к одному",
    "one_to_many": "один ко многим",
    "many_to_one": "многие к одному",
    "derived": "производное",
    "manual": "вручную",
}

#: Подписи перечислимых операций преобразования.
TRANSFORM_TITLES: dict[str, str] = {
    "identity": "без изменений",
    "count": "количество",
    "range": "диапазон",
    "scale": "масштаб",
    "polygon": "полигон",
    "asset_hint": "подсказка ассета",
    "enum_map": "таблица значений",
}

#: Подписи категорий объектов сцены.
CATEGORY_TITLES: dict[str, str] = {
    "terrain": "рельеф",
    "zone": "зона",
    "building": "здание",
    "equipment": "оборудование",
    "tree": "дерево",
    "water": "водоём",
}

#: Модели динамики, на которые можно ссылаться.
DYNAMICS_MODELS: tuple[str, ...] = (
    "weather.wind",
    "lighting.sun",
    "conveyor.belt",
    "agent.motion",
)

#: Пустой вариант в выпадающих списках.
EMPTY = "—"

#: Цвет текста ошибки.
_ERROR_COLOR = QColor("#e5534b")


def _muted(palette: QPalette) -> QColor:
    """Цвет служебного текста: только для статуса «не сопоставлено».

    Остальные ячейки таблицы рисуются обычным ``Text``: приглушение без
    функционального смысла делало значения неразличимыми.
    """
    color = QColor(palette.color(QPalette.ColorRole.Mid))
    color.setAlpha(190)
    return color


class ImlEntryForm(QWidget):
    """Карточка записи словаря: поля правятся формой, а не JSON."""

    #: Пользователь изменил поле; окно решает, применять ли правку.
    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._loading = False
        self._parameters: list[ProfileParameter] = []

        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText("например, zone.count")
        self.key_edit.setToolTip("Ключ: строчная латиница, цифры, точка и подчёркивание")

        self.parameter_box = QComboBox()
        self.parameter_box.setToolTip("Параметр профиля территории")
        self.projection_box = QComboBox()
        self.projection_box.setEditable(True)
        self.projection_box.setToolTip("Ключ проекции параметра")

        self.object_edit = QComboBox()
        self.object_edit.setEditable(True)
        self.object_edit.setToolTip("Объект сцены или шаблон с *")
        self.category_box = QComboBox()
        self.asset_edit = QLineEdit()
        self.asset_edit.setPlaceholderText("например, resolve_asset")

        self.rule_box = QComboBox()
        for code, title in IML_RULE_TITLES.items():
            self.rule_box.addItem(title, code)

        self.op_box = QComboBox()
        self.op_box.addItem(EMPTY, "")
        for code, title in TRANSFORM_TITLES.items():
            self.op_box.addItem(title, code)
        self.params_edit = QLineEdit()
        self.params_edit.setPlaceholderText('{"min": 1, "max": 12}')
        self.params_edit.setToolTip("Параметры операции: JSON-объект")

        self.model_box = QComboBox()
        self.model_box.addItem(EMPTY, "")
        for model in DYNAMICS_MODELS:
            self.model_box.addItem(model, model)
        self.state_edit = QLineEdit()
        self.state_edit.setPlaceholderText("speed_mps, direction_deg")
        self.update_box = QComboBox()
        self.update_box.addItem("каждый такт", "per_tick")
        self.update_box.addItem("по событию", "on_event")

        self.editable_check = QCheckBox("запись можно править в окне")
        self.editable_check.setChecked(True)
        self.note_edit = QLineEdit()
        self.note_edit.setPlaceholderText("примечание")

        self.issue_label = QLabel("")
        self.issue_label.setWordWrap(True)
        self.issue_label.setStyleSheet("color: #e5534b;")

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow("Ключ", self.key_edit)
        form.addRow("Параметр", self.parameter_box)
        form.addRow("Проекция", self.projection_box)
        form.addRow("Элемент мира", self.object_edit)
        form.addRow("Категория", self.category_box)
        form.addRow("Ассет", self.asset_edit)
        form.addRow("Правило", self.rule_box)
        form.addRow("Преобразование", self.op_box)
        form.addRow("Параметры", self.params_edit)
        form.addRow("Динамика", self.model_box)
        form.addRow("Состояние", self.state_edit)
        form.addRow("Обновление", self.update_box)
        form.addRow("", self.editable_check)
        form.addRow("Примечание", self.note_edit)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addLayout(form)
        layout.addWidget(self.issue_label)
        layout.addStretch(1)

        self._connect()
        self._fill_categories()

    # --- наполнение -----------------------------------------------------

    def _fill_categories(self) -> None:
        self.category_box.addItem(EMPTY, "")
        for code, title in CATEGORY_TITLES.items():
            self.category_box.addItem(title, code)

    def _connect(self) -> None:
        """Изменение любого поля сообщает окну о правке."""
        for widget in (
            self.key_edit,
            self.asset_edit,
            self.params_edit,
            self.state_edit,
            self.note_edit,
        ):
            widget.editingFinished.connect(self._emit_changed)
        for box in (self.category_box, self.rule_box, self.op_box, self.model_box, self.update_box):
            box.currentIndexChanged.connect(self._emit_changed)
        self.parameter_box.currentIndexChanged.connect(self._on_parameter_changed)
        self.projection_box.currentIndexChanged.connect(self._emit_changed)
        projection_line = self.projection_box.lineEdit()
        if projection_line is not None:
            projection_line.editingFinished.connect(self._emit_changed)
        object_line = self.object_edit.lineEdit()
        if object_line is not None:
            object_line.editingFinished.connect(self._emit_changed)
        self.object_edit.currentIndexChanged.connect(self._emit_changed)
        self.editable_check.toggled.connect(self._emit_changed)

    def _emit_changed(self, *_args: Any) -> None:
        if not self._loading:
            self.changed.emit()

    # --- состояние ------------------------------------------------------

    @property
    def is_loading(self) -> bool:
        return self._loading

    def set_parameters(
        self,
        parameters: list[ProfileParameter],
        objects: list[str],
    ) -> None:
        """Обновляет списки параметров и объектов сцены без потери выбора."""
        self._loading = True
        try:
            self._parameters = list(parameters)
            current = self.parameter_box.currentData()
            self.parameter_box.clear()
            self.parameter_box.addItem(EMPTY, "")
            for item in parameters:
                self.parameter_box.addItem(item.id, item.id)
            index = self.parameter_box.findData(current)
            self.parameter_box.setCurrentIndex(index if index >= 0 else 0)

            object_id = self.object_edit.currentText()
            self.object_edit.clear()
            self.object_edit.addItem("")
            for name in objects:
                self.object_edit.addItem(name)
            self.object_edit.setCurrentText(object_id)
        finally:
            self._loading = False

    def set_entry(
        self,
        entry: ImlEntry | None,
        *,
        is_new: bool = False,
    ) -> None:
        """Показывает запись; ``None`` очищает карточку."""
        self._loading = True
        try:
            self.setEnabled(entry is not None)
            self.key_edit.setReadOnly(not is_new)
            if entry is None:
                self.key_edit.clear()
                self._clear_rest()
                return
            self.key_edit.setText(entry.key)
            self._select(self.parameter_box, entry.profile.parameter_id or "")
            self._refresh_projections(entry.profile.parameter_id)
            self.projection_box.setCurrentText(entry.profile.projection or "")
            self.object_edit.setCurrentText(entry.world.object_id or "")
            self._select(self.category_box, entry.world.category or "")
            self.asset_edit.setText(entry.world.asset or "")
            self._select(self.rule_box, entry.rule)
            self.op_box.setCurrentIndex(
                max(0, self.op_box.findData(entry.transform.op if entry.transform else ""))
            )
            params = entry.transform.params if entry.transform else {}
            self.params_edit.setText(
                json.dumps(params, ensure_ascii=False, sort_keys=True) if params else ""
            )
            self._select(self.model_box, entry.dynamics.model if entry.dynamics else "")
            self.state_edit.setText(", ".join(entry.dynamics.state) if entry.dynamics else "")
            self._select(self.update_box, entry.dynamics.update if entry.dynamics else "per_tick")
            self.editable_check.setChecked(entry.editable)
            self.note_edit.setText(entry.note or "")
        finally:
            self._loading = False

    def _clear_rest(self) -> None:
        self.parameter_box.setCurrentIndex(0)
        self.projection_box.setCurrentText("")
        self.object_edit.setCurrentText("")
        self.category_box.setCurrentIndex(0)
        self.asset_edit.clear()
        self.rule_box.setCurrentIndex(0)
        self.op_box.setCurrentIndex(0)
        self.params_edit.clear()
        self.model_box.setCurrentIndex(0)
        self.state_edit.clear()
        self.update_box.setCurrentIndex(0)
        self.editable_check.setChecked(True)
        self.note_edit.clear()
        self.issue_label.clear()

    def _select(self, box: QComboBox, value: str) -> None:
        index = box.findData(value)
        box.setCurrentIndex(index if index >= 0 else 0)

    def _on_parameter_changed(self, _index: int = -1) -> None:
        if self._loading:
            return
        self._loading = True
        try:
            self._refresh_projections(self.parameter_box.currentData())
        finally:
            self._loading = False
        self._emit_changed()

    def _refresh_projections(self, parameter_id: Any) -> None:
        """Проекции выбранного параметра как подсказки, но не ограничение."""
        text = self.projection_box.currentText()
        self.projection_box.clear()
        self.projection_box.addItem("")
        if isinstance(parameter_id, str) and parameter_id:
            for item in self._parameters:
                if item.id == parameter_id:
                    for key in item.projection:
                        self.projection_box.addItem(key)
                    break
        self.projection_box.setCurrentText(text)

    def set_new(self, is_new: bool) -> None:
        """Новая запись: ключ редактируется, пока её не применили."""
        self.key_edit.setReadOnly(not is_new)

    def set_error(self, message: str) -> None:
        self.issue_label.setText(message)

    def set_issues(self, issues: list[Issue]) -> None:
        """Показывает первое замечание по записи под формой."""
        errors = [item for item in issues if item.severity is Severity.ERROR]
        shown = errors or issues
        self.issue_label.setText(shown[0].message if shown else "")

    def set_read_only(self, read_only: bool) -> None:
        """В занятом проекте форма только показывает значения."""
        self.setEnabled(not read_only)
        self.key_edit.setReadOnly(True)

    # --- сборка записи --------------------------------------------------

    def build_entry(self) -> ImlEntry:
        """Собирает запись из формы.

        Raises:
            ValueError: ключ пуст, параметры преобразования не JSON-объект.
        """
        key = self.key_edit.text().strip()
        if not key:
            raise ValueError("ключ не может быть пустым")
        parameter_id = self.parameter_box.currentData()
        projection = self.projection_box.currentText().strip()
        category = self.category_box.currentData()
        object_id = self.object_edit.currentText().strip()
        rule = self.rule_box.currentData()
        op = self.op_box.currentData()
        model = self.model_box.currentData()
        state = [part.strip() for part in self.state_edit.text().split(",") if part.strip()]

        profile_link = ImlProfileLink(
            parameter_id=parameter_id if isinstance(parameter_id, str) and parameter_id else None,
            projection=projection or None,
        )
        world_link = ImlWorldLink(
            object_id=object_id or None,
            category=cast(SceneCategory, category)
            if isinstance(category, str) and category
            else None,
            asset=self.asset_edit.text().strip() or None,
        )
        transform: ImlTransform | None = None
        if isinstance(op, str) and op:
            transform = ImlTransform(op=cast(TransformOp, op), params=self._parse_params())
        dynamics: ImlDynamics | None = None
        if isinstance(model, str) and model:
            dynamics = ImlDynamics(
                model=cast(DynamicsModel, model),
                state=state,
                update=cast(DynamicsUpdate, self.update_box.currentData() or "per_tick"),
            )
        return ImlEntry(
            key=key,
            profile=profile_link,
            world=world_link,
            rule=cast(ImlRuleKind, rule),
            transform=transform,
            dynamics=dynamics,
            editable=self.editable_check.isChecked(),
            note=self.note_edit.text().strip() or None,
        )

    def _parse_params(self) -> dict[str, Any]:
        text = self.params_edit.text().strip()
        if not text:
            return {}
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"параметры не JSON: {exc.msg}") from exc
        if not isinstance(payload, dict):
            raise ValueError("параметры должны быть JSON-объектом")
        return payload


class ImlKeyDelegate(QStyledItemDelegate):
    """Рисует строку таблицы ключей: статус значком, остальное текстом."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        density: TreeDensity = TreeDensity.NORMAL,
    ) -> None:
        super().__init__(parent)
        self._density = TreeDensity(density)

    @property
    def density(self) -> TreeDensity:
        return self._density

    def set_density(self, density: TreeDensity | str) -> None:
        self._density = TreeDensity(density)

    def sizeHint(self, option: QStyleOptionViewItem, index: Any) -> QSize:  # noqa: N802 - Qt
        base = super().sizeHint(option, index)
        height = max(base.height(), DENSITY_HEIGHT[self._density])
        return QSize(base.width(), height)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Any) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        style = opt.widget.style() if opt.widget is not None else None
        if style is not None:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        painter.save()
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            self._paint_cell(painter, opt, index)
        finally:
            painter.restore()

    def _paint_cell(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        palette = option.palette
        rect = option.rect.adjusted(ROW_MARGIN, 0, -4, 0)
        column = index.column()
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        status = str(index.data(STATUS_ROLE) or "")
        if not text:
            return

        font = QFont(option.font)
        if column == 0:
            font.setBold(True)
        painter.setFont(font)
        metrics = painter.fontMetrics()

        text_rect = rect
        if column == 0 and status:
            # Значок статуса слева от ключа: то же, что бейдж в дереве.
            glyph = STATUS_GLYPHS.get(EntryStatus(status), "")
            if glyph:
                glyph_color = (
                    _ERROR_COLOR
                    if status == EntryStatus.ERROR.value
                    else _muted(palette)
                    if status == EntryStatus.UNMATCHED.value
                    else palette.color(QPalette.ColorRole.Highlight)
                )
                glyph_rect = QRect(rect.left(), rect.top(), 14, rect.height())
                painter.setPen(glyph_color)
                painter.drawText(
                    glyph_rect,
                    int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                    glyph,
                )
                text_rect = rect.adjusted(14, 0, 0, 0)

        shown = metrics.elidedText(text, Qt.TextElideMode.ElideRight, text_rect.width())

        if column == 5:
            color = (
                _ERROR_COLOR
                if status == EntryStatus.ERROR.value
                else _muted(palette)
                if status == EntryStatus.UNMATCHED.value
                else None
            )
            painter.setPen(color or palette.color(QPalette.ColorRole.Text))
        else:
            # Значения колонок — обычным цветом темы: серый без смысла не читается.
            painter.setPen(palette.color(QPalette.ColorRole.Text))
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            shown,
        )


def _normalize_schema_issue(issue: Issue, document: ImlDocument) -> Issue:
    """Заменяет индексы в пути схемы на территорию и ключ записи."""
    parts = issue.path.split(".")
    if len(parts) >= 4 and parts[0] == "territories" and parts[2] == "entries":
        try:
            territory = document.territories[int(parts[1])]
            entry = territory.entries[int(parts[3])]
        except (ValueError, IndexError):
            return issue
        parts[1] = territory.territory_id
        parts[3] = entry.key
        return Issue(
            code=issue.code,
            path=".".join(parts),
            message=issue.message,
            severity=issue.severity,
        )
    return issue


class ImlView(QWidget):
    """Рабочее место для словаря: таблица, карточка и команды."""

    #: Открыть 3D-сцену территории.
    scene_requested = Signal(str)
    #: Экспорт определения одной территории.
    export_requested = Signal(str)
    #: Экспорт всей модели: все территории и все их ключи.
    export_model_requested = Signal()
    #: Перестроить мир через словарь; выполняет главное окно.
    rebuild_requested = Signal(str)
    #: Сообщение в статус-бар.
    status_message = Signal(str)

    def __init__(
        self,
        store: DocumentStore,
        settings: ApplicationSettings,
        parent: QWidget | None = None,
        *,
        project_path: Path | None = None,
        territory_id: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._store = store
        self._settings = settings
        self._document = store.document
        self._project_path = project_path
        self._read_only = False
        self._loading = False
        self._current_key = ""
        self._is_new = False
        self._issues: list[Issue] = []
        self._load_issues: list[Issue] = []
        self._territory_id = territory_id or settings.territory_id or self._first_territory()
        self.setObjectName("editor_iml")

        self._iml_store = ImlDocumentStore(self._initial_document())
        self._iml_store.add_listener(self._on_iml_changed)

        self._build_ui()
        self._install_shortcuts()
        self._sync_territories()
        self._ensure_territory(self._territory_id)
        self._refresh_issues()
        self._refresh_model()

    # --- построение -----------------------------------------------------

    def _build_ui(self) -> None:
        self._territory_combo = QComboBox()
        self._territory_combo.setToolTip("Территория: у каждой свой словарь")
        self._territory_combo.currentIndexChanged.connect(self._on_territory_changed)

        self._id_label = QLabel("")
        self._hash_label = QLabel("")
        self._state_label = QLabel("")
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("поиск по ключу")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.textChanged.connect(self._on_search_changed)

        self._density_box = QComboBox()
        self._density_box.setToolTip("Плотность строк таблицы ключей")
        for density in TreeDensity:
            self._density_box.addItem(DENSITY_TITLES[density], density.value)
        self._density_box.setCurrentIndex(self._density_box.findData(TreeDensity.NORMAL.value))
        self._density_box.currentIndexChanged.connect(self._on_density_changed)

        top = QHBoxLayout()
        top.addWidget(QLabel("Территория:"))
        top.addWidget(self._territory_combo)
        top.addSpacing(8)
        top.addWidget(self._id_label)
        top.addSpacing(8)
        top.addWidget(self._hash_label)
        top.addSpacing(8)
        top.addWidget(self._state_label)
        top.addStretch(1)
        top.addWidget(self._density_box)
        top.addWidget(self._search_edit)

        self._model = ImlKeyModel(self)
        self._tree = QTreeView()
        self._tree.setModel(self._model)
        self._tree.setRootIsDecorated(False)
        self._tree.setUniformRowHeights(True)
        self._tree.setAlternatingRowColors(False)
        self._tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._tree.setSortingEnabled(True)
        self._delegate = ImlKeyDelegate(self._tree)
        self._tree.setItemDelegate(self._delegate)
        header = self._tree.header()
        header.setSortIndicatorShown(True)
        header.setSectionsMovable(True)
        header.setStretchLastSection(True)
        # Границы колонок тянутся пользователем; стартовые ширины — разумные,
        # а не «по содержимому», иначе таблица перестраивается при каждой правке.
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, width in enumerate(COLUMN_WIDTHS):
            header.resizeSection(column, width)
        self._tree.selectionModel().currentChanged.connect(self._on_selection_changed)

        self._summary_label = QLabel("")
        self._issues_list = QListWidget()
        self._issues_list.setMaximumHeight(90)
        self._issues_list.itemDoubleClicked.connect(self._on_issue_activated)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self._tree, 1)
        left_layout.addWidget(self._summary_label)
        left_layout.addWidget(self._issues_list)

        self._form = ImlEntryForm()
        self._form.changed.connect(self._on_form_changed)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self._form)
        card_title = QLabel("Запись словаря")
        card_title.setStyleSheet("font-weight: bold;")
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(card_title)
        right_layout.addWidget(scroll, 1)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

        self._check_button = QPushButton("Проверить")
        self._check_button.clicked.connect(self.check_and_report)
        self._rebuild_button = QPushButton("Перестроить мир")
        self._rebuild_button.setToolTip(
            "Пересобрать раскладку через словарь; симуляция не запускается"
        )
        self._rebuild_button.clicked.connect(self.rebuild_world)
        self._export_button = QPushButton("Экспорт…")
        self._export_button.setToolTip("Экспорт словаря выбранной территории в Markdown")
        self._export_button.clicked.connect(self.request_export)
        self._export_model_button = QPushButton("Экспорт всей ИМ…")
        self._export_model_button.setToolTip(
            "Экспорт всей модели в Markdown: все территории и все их ключи"
        )
        self._export_model_button.clicked.connect(self.request_export_model)
        self._scene_button = QPushButton("Открыть 3D-сцену")
        self._scene_button.clicked.connect(self.open_scene)
        self._save_button = QPushButton("Сохранить")
        self._save_button.clicked.connect(self.save)
        self._add_button = QPushButton("Добавить")
        self._add_button.clicked.connect(self.add_entry)
        self._remove_button = QPushButton("Удалить")
        self._remove_button.clicked.connect(self.remove_entry)
        self._undo_button = QPushButton("Отменить")
        self._undo_button.clicked.connect(self.undo)
        self._redo_button = QPushButton("Повторить")
        self._redo_button.clicked.connect(self.redo)

        bottom = QHBoxLayout()
        bottom.addWidget(self._add_button)
        bottom.addWidget(self._remove_button)
        bottom.addWidget(self._undo_button)
        bottom.addWidget(self._redo_button)
        bottom.addStretch(1)
        bottom.addWidget(self._check_button)
        bottom.addWidget(self._rebuild_button)
        bottom.addWidget(self._export_button)
        bottom.addWidget(self._export_model_button)
        bottom.addWidget(self._scene_button)
        bottom.addWidget(self._save_button)

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addLayout(top)
        layout.addWidget(splitter, 1)
        layout.addLayout(bottom)
        layout.addWidget(self._status_label)

    def _install_shortcuts(self) -> None:
        """Горячие клавиши окна: F2, Ctrl+S, Ctrl+E, F5, undo/redo."""
        context = Qt.ShortcutContext.WidgetWithChildrenShortcut
        for sequence, slot in (
            (QKeySequence("F2"), self.focus_form),
            (QKeySequence.StandardKey.Save, self.save),
            (QKeySequence("Ctrl+E"), self.request_export),
            (QKeySequence("F5"), self.rebuild_world),
            (QKeySequence.StandardKey.Undo, self.undo),
            (QKeySequence.StandardKey.Redo, self.redo),
        ):
            shortcut = QShortcut(sequence, self)
            shortcut.setContext(context)
            shortcut.activated.connect(slot)

    # --- данные ---------------------------------------------------------

    def _first_territory(self) -> str:
        profile = self._document.profile
        active = profile.active_territories()
        if active:
            return active[0].territory_id
        return profile.territories[0].territory_id if profile.territories else ""

    def _initial_document(self) -> ImlDocument:
        """Файл определения, если он есть, иначе словарь из ``generation_values``."""
        path = self._path()
        self._load_issues = []
        if path is not None and path.exists():
            try:
                loaded = load_definition(path)
            except (ProjectFormatError, ProjectNotFoundError) as exc:
                self._load_issues = [
                    Issue(
                        code=IssueCode.INVALID_JSON,
                        path="iml.path",
                        message=f"файл определения не прочитан ({exc}); словарь построен заново",
                        severity=Severity.WARNING,
                    )
                ]
            else:
                self._load_issues = list(loaded.issues)
                return loaded.document
        return self._bootstrap_document()

    def _bootstrap_document(self) -> ImlDocument:
        profile = self._document.profile
        territories = profile.active_territories() or profile.territories
        digest = profile_hash(profile)
        items: list[ImlTerritory] = []
        for territory in territories:
            result = bootstrap_definition(
                profile,
                territory_id=territory.territory_id,
                source_profile_hash=digest,
            )
            items.append(
                ImlTerritory(
                    territory_id=territory.territory_id,
                    source_profile_hash=digest,
                    entries=list(result.definition.entries),
                )
            )
        iml_id = iml_id_for(items[0].territory_id, digest) if items else "IML-EMPTY-0000"
        return ImlDocument(schema_version="1.0", iml_id=iml_id, territories=items)

    def _ensure_territory(self, territory_id: str) -> None:
        """Добавляет определение территории, если его ещё нет."""
        if not territory_id or self._iml_store.document.territory(territory_id) is not None:
            return
        profile = self._document.profile
        digest = profile_hash(profile)
        result = bootstrap_definition(
            profile,
            territory_id=territory_id,
            source_profile_hash=digest,
        )
        self._iml_store.add_territory(
            ImlTerritory(
                territory_id=territory_id,
                source_profile_hash=digest,
                entries=list(result.definition.entries),
            )
        )

    def _sync_territories(self) -> None:
        """Заполняет список территорий, сохраняя выбранную."""
        profile = self._document.profile
        territories = profile.active_territories() or profile.territories
        self._territory_combo.blockSignals(True)
        try:
            self._territory_combo.clear()
            for territory in territories:
                title = f"{territory.territory_id} · {territory.display_name}"
                self._territory_combo.addItem(title, territory.territory_id)
            index = self._territory_combo.findData(self._territory_id)
            if index < 0 and territories:
                index = 0
            if index >= 0:
                self._territory_combo.setCurrentIndex(index)
                self._territory_id = str(self._territory_combo.currentData())
        finally:
            self._territory_combo.blockSignals(False)

    def _path(self) -> Path | None:
        if self._project_path is None:
            return None
        return iml_path(self._project_path.parent, self._project_path.stem)

    def _definition(self) -> ImlDefinition | None:
        return self._iml_store.document.definition(self._territory_id)

    def _parameters(self) -> list[ProfileParameter]:
        territory = self._document.profile.territory(self._territory_id)
        return list(territory.parameters) if territory is not None else []

    def _object_ids(self) -> list[str]:
        scene = self._document.world.scene_for(self._territory_id)
        if scene is None:
            return []
        names = ["terrain"]
        names.extend(zone.id for zone in scene.zones)
        names.extend(building.id for building in scene.buildings)
        names.extend(item.id for item in scene.equipment)
        names.extend(tree.id for tree in scene.trees)
        names.extend(body.id for body in scene.water)
        names.append("weather")
        return names

    # --- проверка и обновление ------------------------------------------

    def _refresh_issues(self) -> None:
        """Собирает замечания схемы, проверки словаря и расположения файла."""
        definition = self._definition()
        issues: list[Issue] = list(self._load_issues)
        path = self._path()
        if path is not None:
            issues.extend(check_nda_location(path, nda=self._document.profile.nda))
        if definition is not None:
            issues.extend(
                check_definition(
                    definition,
                    profile=self._document.profile,
                    world=self._document.world,
                )
            )
        payload = self._iml_store.document.model_dump(by_alias=True, mode="json")
        issues.extend(
            _normalize_schema_issue(item, self._iml_store.document)
            for item in validate_iml_payload(payload)
        )
        seen: set[tuple[str, str, str]] = set()
        unique: list[Issue] = []
        for item in issues:
            key = (item.path, str(item.code), item.message)
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)
        self._issues = unique

    def _refresh_model(self, *, select: str | None = None) -> None:
        """Перестраивает таблицу, сохраняя выбранную запись."""
        key = select if select is not None else self._current_key
        self._loading = True
        try:
            self._model.set_territory(self._definition(), self._issues)
            row = self._model.row_for_key(key) if key else -1
            if row < 0 and self._model.rowCount():
                row = 0
            if row >= 0:
                self._tree.setCurrentIndex(self._model.index(row, 0))
            else:
                self._current_key = ""
        finally:
            self._loading = False
        self._load_form()
        self._update_summary()
        self._update_header()
        self._update_actions()

    def _load_form(self) -> None:
        entry = self.current_entry()
        self._loading = True
        try:
            self._form.set_parameters(self._parameters(), self._object_ids())
            self._form.set_entry(entry, is_new=self._is_new)
            if entry is not None:
                self._form.set_issues(self._model.issues_for(entry.key))
        finally:
            self._loading = False

    def _update_summary(self) -> None:
        counts = self._model.counts()
        total = sum(counts.values())
        self._summary_label.setText(
            f"ключей {total}: сопоставлено {counts[EntryStatus.MATCHED]},"
            f" не сопоставлено {counts[EntryStatus.UNMATCHED]},"
            f" ошибок {counts[EntryStatus.ERROR]}"
        )
        self._issues_list.clear()
        for item in self._issues:
            prefix = "ошибка" if item.severity is Severity.ERROR else "предупреждение"
            entry = QListWidgetItem(f"{prefix}: {item.path} — {item.message}")
            entry.setData(Qt.ItemDataRole.UserRole, item.path)
            entry.setToolTip(item.message)
            self._issues_list.addItem(entry)

    def _update_header(self) -> None:
        document = self._iml_store.document
        payload = document.model_dump(by_alias=True, mode="json")
        digest = payload_hash(payload)
        self._id_label.setText(f"iml_id: {document.iml_id}")
        self._hash_label.setText(f"хэш: {digest[:19]}…")
        path = self._path()
        place = "файл" if path is not None and path.exists() else "в памяти"
        modified = " · не сохранено" if self._iml_store.is_modified else ""
        scene = self._document.world.scene_for(self._territory_id)
        scene_text = ""
        if scene is not None:
            status = scene_status(
                scene, self._document.world, self._document.profile, self._definition()
            )
            scene_text = f" · сцена: {status}"
        self._state_label.setText(f"определение · {place}{modified}{scene_text}")

    def _update_actions(self) -> None:
        editable = not self._read_only and self._definition() is not None
        self._add_button.setEnabled(editable)
        self._remove_button.setEnabled(editable and bool(self._current_key) and not self._is_new)
        self._save_button.setEnabled(editable)
        self._rebuild_button.setEnabled(editable)
        self._undo_button.setEnabled(editable and self._iml_store.can_undo())
        self._redo_button.setEnabled(editable and self._iml_store.can_redo())
        self._check_button.setEnabled(True)
        self._export_button.setEnabled(True)
        self._scene_button.setEnabled(bool(self._territory_id))

    # --- события --------------------------------------------------------

    def _on_iml_changed(self, _document: ImlDocument) -> None:
        self._refresh_issues()
        self._refresh_model(select=self._current_key)

    def _on_selection_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        if self._loading or not current.isValid():
            return
        key = current.data(KEY_ROLE)
        if not isinstance(key, str):
            return
        self._current_key = key
        self._is_new = False
        self._load_form()
        self._update_actions()

    def _on_form_changed(self) -> None:
        if self._loading or self._read_only:
            return
        self.apply_form()

    def _on_search_changed(self, text: str) -> None:
        self._model.set_filter(text)
        if self._model.rowCount():
            self._tree.setCurrentIndex(self._model.index(0, 0))
        self._update_summary()
        self._update_actions()

    def _on_density_changed(self, _index: int = -1) -> None:
        """Плотность строк меняется без перестройки модели (T19-02)."""
        value = self._density_box.currentData()
        if isinstance(value, str):
            self.set_density(value)

    def _on_issue_activated(self, item: QListWidgetItem) -> None:
        path = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(path, str):
            return
        key = path_key(path)
        if key is not None:
            self.select_key(key)

    def _on_territory_changed(self, _index: int = -1) -> None:
        value = self._territory_combo.currentData()
        if not isinstance(value, str) or not value or value == self._territory_id:
            return
        self._territory_id = value
        self._settings.territory_id = value
        self._current_key = ""
        self._is_new = False
        self._ensure_territory(value)
        self._refresh_issues()
        self._refresh_model()

    # --- правки ---------------------------------------------------------

    def apply_form(self) -> bool:
        """Применяет карточку к документу одной командой undo."""
        if self._read_only or self._definition() is None:
            return False
        try:
            entry = self._form.build_entry()
        except ValueError as exc:
            self._form.set_error(str(exc))
            self._set_status(str(exc), error=True)
            return False
        self._form.set_error("")
        if self._is_new:
            ok = self._iml_store.add_entry(self._territory_id, entry)
        else:
            ok = self._iml_store.set_entry(self._territory_id, entry)
        if ok:
            self._current_key = entry.key
            self._is_new = False
            self._form.set_new(False)
            self._set_status(f"запись {entry.key} обновлена")
        return ok

    def add_entry(self) -> bool:
        """Добавляет черновик записи: в документ она попадёт после правки."""
        definition = self._definition()
        if self._read_only or definition is None:
            return False
        taken = set(definition.keys)
        key = "new.key"
        ordinal = 2
        while key in taken:
            key = f"new.key.{ordinal}"
            ordinal += 1
        self._is_new = True
        self._current_key = key
        draft = ImlEntry(key=key, rule="manual", note=UNMATCHED_NOTE)
        self._loading = True
        try:
            self._form.set_parameters(self._parameters(), self._object_ids())
            self._form.set_entry(draft, is_new=True)
            self._form.set_issues([])
        finally:
            self._loading = False
        self._form.key_edit.setFocus()
        self._form.key_edit.selectAll()
        self._set_status("новая запись: измените ключ и поля, затем нажмите Enter")
        self._update_actions()
        return True

    def remove_entry(self) -> bool:
        """Удаляет выбранную запись."""
        if self._read_only or not self._current_key or self._is_new:
            return False
        ok = self._iml_store.remove_entry(self._territory_id, self._current_key)
        if ok:
            self._current_key = ""
            self._set_status("запись удалена")
        return ok

    def undo(self) -> None:
        if self._read_only:
            return
        self._iml_store.undo()

    def redo(self) -> None:
        if self._read_only:
            return
        self._iml_store.redo()

    # --- команды --------------------------------------------------------

    def check(self) -> list[Issue]:
        """Пересчитывает замечания и возвращает их."""
        self._refresh_issues()
        self._refresh_model(select=self._current_key)
        return list(self._issues)

    def check_and_report(self) -> list[Issue]:
        """«Проверить»: пересчёт и сообщение в статус-бар."""
        issues = self.check()
        errors = sum(1 for item in issues if item.severity is Severity.ERROR)
        warnings = len(issues) - errors
        if issues:
            self._set_status(
                f"проверка: ошибок {errors}, предупреждений {warnings}",
                error=errors > 0,
            )
        else:
            self._set_status("проверка: замечаний нет")
        return issues

    def save(self) -> bool:
        """Пишет определение в ``<имя>.iml.json``; ошибки блокируют запись."""
        if self._read_only:
            self._set_status("проект открыт только для чтения", error=True)
            return False
        path = self._path()
        if path is None:
            self._set_status(
                "сначала сохраните проект: имя файла определения не задано", error=True
            )
            return False
        issues = self.check()
        if has_errors(issues):
            errors = sum(1 for item in issues if item.severity is Severity.ERROR)
            self._set_status(
                f"сохранение заблокировано: ошибок {errors}",
                error=True,
            )
            return False
        saved = save_definition(self._iml_store.document, path)
        self._iml_store.mark_saved()
        self._load_issues = []
        warnings = len(saved.issues)
        suffix = f", предупреждений {warnings}" if warnings else ""
        self._set_status(f"сохранено: {saved.path.name}{suffix}")
        self._update_header()
        self._update_actions()
        return True

    def rebuild_world(self) -> bool:
        """Перестроение мира: только после успешного сохранения определения."""
        if self._read_only:
            self._set_status("проект открыт только для чтения", error=True)
            return False
        issues = self.check()
        if has_errors(issues):
            self._set_status("перестроение отменено: в словаре есть ошибки", error=True)
            return False
        if self._path() is not None and self._iml_store.is_modified and not self.save():
            return False
        self.rebuild_requested.emit(self._territory_id)
        self._set_status(f"мир перестроен по словарю территории {self._territory_id}")
        return True

    def request_export(self) -> None:
        """Просит главное окно выгрузить определение в Markdown (T20-01)."""
        if not self._territory_id:
            return
        self.export_requested.emit(self._territory_id)

    def request_export_model(self) -> None:
        """Просит главное окно выгрузить всю модель: все территории и ключи."""
        self.export_model_requested.emit()

    def set_status_text(self, text: str, *, error: bool = False) -> None:
        """Показывает сообщение в нижней строке (например, итог экспорта)."""
        self._set_status(text, error=error)

    def open_scene(self) -> None:
        if self._territory_id:
            self.scene_requested.emit(self._territory_id)

    def focus_form(self) -> None:
        """F2: фокус в первое поле карточки."""
        self._form.key_edit.setFocus()
        self._form.key_edit.selectAll()

    # --- выбор и режим --------------------------------------------------

    def select_territory(self, territory_id: str) -> bool:
        """Переключает территорию без перезапуска окна."""
        index = self._territory_combo.findData(territory_id)
        if index < 0:
            return False
        if territory_id == self._territory_id:
            return True
        self._territory_combo.setCurrentIndex(index)
        return self._territory_id == territory_id

    def select_key(self, key: str) -> bool:
        """Выбирает запись по ключу (в том числе после проверки)."""
        row = self._model.row_for_key(key)
        if row < 0:
            return False
        index = self._model.index(row, 0)
        self._tree.setCurrentIndex(index)
        self._tree.scrollTo(index)
        return True

    def current_entry(self) -> ImlEntry | None:
        """Запись, показанная в карточке."""
        definition = self._definition()
        if definition is None:
            return None
        return definition.entry(self._current_key)

    def set_read_only(self, read_only: bool) -> None:
        """Занятый проект: правка и перестроение недоступны."""
        self._read_only = bool(read_only)
        self._form.set_read_only(self._read_only)
        if not self._read_only:
            self._form.setEnabled(self._definition() is not None)
        self._update_actions()

    def set_project_path(self, path: Path | None) -> None:
        """Связывает окно с файлом проекта: от него зависит путь определения."""
        if path == self._project_path:
            return
        self._project_path = path
        self._iml_store.reset(self._initial_document())
        self._sync_territories()
        self._ensure_territory(self._territory_id)
        self._refresh_issues()
        self._refresh_model()

    def rebuild(self, document: ProjectDocument) -> None:
        """Обновляет профиль и мир после правки проекта, не теряя словарь."""
        self._document = document
        self._sync_territories()
        self._ensure_territory(self._territory_id)
        self._refresh_issues()
        self._refresh_model(select=self._current_key)

    def dispose(self) -> None:
        """Закрытая вкладка отписывается от документа определения."""
        self._iml_store.remove_listener(self._on_iml_changed)

    # --- свойства -------------------------------------------------------

    @property
    def model(self) -> ImlKeyModel:
        return self._model

    @property
    def form(self) -> ImlEntryForm:
        return self._form

    @property
    def document(self) -> ImlDocument:
        return self._iml_store.document

    @property
    def store(self) -> ImlDocumentStore:
        return self._iml_store

    @property
    def territory_id(self) -> str:
        return self._territory_id

    @property
    def read_only(self) -> bool:
        return self._read_only

    @property
    def status_text(self) -> str:
        return self._status_label.text()

    @property
    def summary_text(self) -> str:
        return self._summary_label.text()

    @property
    def issues(self) -> list[Issue]:
        return list(self._issues)

    def definition(self, territory_id: str | None = None) -> ImlDefinition | None:
        """Определение территории (по умолчанию выбранной)."""
        target = territory_id or self._territory_id
        return self._iml_store.document.definition(target)

    def set_density(self, density: TreeDensity | str) -> None:
        """Плотность строк: в «Компактном» остаются «Ключ» и «Статус»."""
        value = TreeDensity(density)
        self._delegate.set_density(value)
        index = self._density_box.findData(value.value)
        if index >= 0 and index != self._density_box.currentIndex():
            self._density_box.blockSignals(True)
            try:
                self._density_box.setCurrentIndex(index)
            finally:
                self._density_box.blockSignals(False)
        compact = value is TreeDensity.COMPACT
        for column in range(len(COLUMN_TITLES)):
            self._tree.setColumnHidden(column, compact and column not in COMPACT_COLUMNS)
        self._tree.doItemsLayout()
        self._tree.viewport().update()

    def _set_status(self, text: str, *, error: bool = False) -> None:
        self._status_label.setText(text)
        self._status_label.setStyleSheet("color: #e5534b;" if error else "")
        self.status_message.emit(text)

    @property
    def table(self) -> QTreeView:
        return self._tree

    @property
    def density_box(self) -> QComboBox:
        """Переключатель плотности таблицы ключей (T19-02)."""
        return self._density_box

    def sort_by_column(self, column: int, *, descending: bool = False) -> None:
        """Сортировка по колонке: та же, что даёт щелчок по заголовку."""
        order = Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder
        self._tree.sortByColumn(column, order)
