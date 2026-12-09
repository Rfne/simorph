"""Мастер импорта профиля: файл, территории, задание (FR-PRF-01).

Кнопка «Импорт…» в окне профиля открывает мастер, а не диалог выбора файла:
перед записью в проект пользователь видит, что именно приедет. Мастер
состоит из трёх вкладок:

- «Файл» — путь к файлу, кнопка выбора и общие сведения: формат, заказчик,
  число территорий и параметров, κ/κ+. Здесь же решается, переносить ли
  имя заказчика из файла в проект;
- «Территории» — список территорий-кандидатов с отметками: импортировать
  можно часть, а не весь реестр;
- «Выполнить» — готовое задание: что добавится, что совпало с проектом,
  какие замечания останутся, и кнопка «Выполнить».

Мастер ничего не пишет в проект: он возвращает профиль-кандидат, а слияние
с открытым проектом выполняет редактор профиля тем же кодом, что и раньше
(``merge_profiles``), поэтому правила заказчика и конфликтов территорий
не дублируются.

Формат файла определяется по содержимому: профиль Симурфа и реестр
заказчика (``customer-profile-registry``) разбираются в
:mod:`simorph.core.profile.import_source`.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from simorph.core.errors import ProjectError
from simorph.core.factory import DEMO_CUSTOMER_ID
from simorph.core.models.profile import CustomerSection, ProfileSection
from simorph.core.profile.completeness import completeness
from simorph.core.profile.import_source import ImportSource, load_import_source
from simorph.core.profile.merge import normalize_name, territory_key
from simorph.settings import ApplicationSettings

__all__ = ["ImportWizard"]

#: Подписи колонок таблицы территорий.
_TERRITORY_COLUMNS = ("Импорт", "Территория", "Тип", "Параметров", "κ", "κ+", "Примечание")

#: Фильтр файлов в диалоге выбора.
_FILE_FILTER = "Профиль или реестр (JSON);;JSON (*.json)"


class ImportWizard(QDialog):
    """Мастер импорта: три вкладки и итоговое задание."""

    def __init__(
        self,
        *,
        settings: ApplicationSettings,
        current: ProfileSection,
        parent: QWidget | None = None,
        path: Path | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._current = current
        self._source: ImportSource | None = None
        self._suppress = False
        self.setWindowTitle("Импорт профиля")
        self.resize(900, 560)

        self._path_edit = QLineEdit()
        self._path_edit.setPlaceholderText("Путь к файлу профиля или реестра заказчика")
        self._path_edit.setClearButtonEnabled(True)
        self._path_edit.returnPressed.connect(self._load_from_edit)

        browse_button = QPushButton("Обзор…")
        browse_button.clicked.connect(self.browse)

        path_row = QHBoxLayout()
        path_row.addWidget(QLabel("Файл:"))
        path_row.addWidget(self._path_edit, 1)
        path_row.addWidget(browse_button)

        self._summary_label = QLabel("файл не выбран")
        self._summary_label.setWordWrap(True)
        self._summary_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self._customer_label = QLabel("")
        self._customer_label.setWordWrap(True)
        self._customer_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self._transfer_customer = QCheckBox("Перенести имя заказчика из файла в проект")
        self._transfer_customer.setToolTip(
            "Заказчик — общий для всех территорий проекта: имя, идентификатор и регион"
        )
        self._transfer_customer.toggled.connect(lambda _state: self._update_summary())

        file_form = QFormLayout()
        file_form.addRow("Формат:", self._summary_label)
        file_form.addRow("Заказчик:", self._customer_label)

        file_tab = QWidget()
        file_layout = QVBoxLayout(file_tab)
        file_layout.addLayout(path_row)
        file_layout.addLayout(file_form)
        file_layout.addWidget(self._transfer_customer)
        file_layout.addStretch(1)

        self._territory_table = QTableWidget(0, len(_TERRITORY_COLUMNS))
        self._territory_table.setHorizontalHeaderLabels(list(_TERRITORY_COLUMNS))
        self._territory_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._territory_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._territory_table.verticalHeader().setVisible(False)
        self._territory_table.itemChanged.connect(self._on_item_changed)

        select_all = QPushButton("Отметить все")
        select_all.clicked.connect(lambda: self._check_all(True))
        select_none = QPushButton("Снять все")
        select_none.clicked.connect(lambda: self._check_all(False))

        territory_actions = QHBoxLayout()
        territory_actions.addWidget(select_all)
        territory_actions.addWidget(select_none)
        territory_actions.addStretch(1)

        territory_tab = QWidget()
        territory_layout = QVBoxLayout(territory_tab)
        territory_layout.addWidget(QLabel("Отметьте территории, которые нужно добавить в проект."))
        territory_layout.addWidget(self._territory_table, 1)
        territory_layout.addLayout(territory_actions)

        self._plan_view = QPlainTextEdit()
        self._plan_view.setReadOnly(True)
        self._plan_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)

        plan_tab = QWidget()
        plan_layout = QVBoxLayout(plan_tab)
        plan_layout.addWidget(self._plan_view)

        self._tabs = QTabWidget()
        self._tabs.addTab(file_tab, "Файл")
        self._tabs.addTab(territory_tab, "Территории")
        self._tabs.addTab(plan_tab, "Выполнить")
        self._tabs.currentChanged.connect(self._on_tab_changed)

        self._buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel, self)
        self._run_button = self._buttons.addButton(
            "Выполнить", QDialogButtonBox.ButtonRole.AcceptRole
        )
        self._run_button.setEnabled(False)
        self._run_button.setDefault(True)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self._tabs, 1)
        layout.addWidget(self._buttons)

        if path is not None:
            self.load(path)

    # --- свойства для тестов и вызывающего кода -------------------------

    @property
    def tabs(self) -> QTabWidget:
        return self._tabs

    @property
    def territory_table(self) -> QTableWidget:
        return self._territory_table

    @property
    def source(self) -> ImportSource | None:
        return self._source

    @property
    def path(self) -> Path | None:
        """Выбранный файл."""
        text = self._path_edit.text().strip()
        return Path(text) if text else None

    @property
    def plan_text(self) -> str:
        return self._plan_view.toPlainText()

    @property
    def summary_text(self) -> str:
        return self._summary_label.text()

    @property
    def selected_keys(self) -> list[str]:
        """Ключи отмеченных территорий в порядке таблицы."""
        keys: list[str] = []
        for row in range(self._territory_table.rowCount()):
            item = self._territory_table.item(row, 0)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                keys.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return keys

    @property
    def section(self) -> ProfileSection | None:
        """Профиль из отмеченных территорий; ``None`` — ничего не отмечено."""
        if self._source is None:
            return None
        keys = self.selected_keys
        if not keys:
            return None
        return self._source.build(keys)

    @property
    def customer_override(self) -> CustomerSection | None:
        """Заказчик из файла, если его нужно перенести в проект."""
        if self._source is None or not self._transfer_customer.isChecked():
            return None
        incoming = self._source.customer
        if normalize_name(incoming.display_name) == normalize_name(
            self._current.customer.display_name
        ):
            return None
        return incoming

    @property
    def transfer_customer(self) -> bool:
        return self._transfer_customer.isChecked()

    def set_transfer_customer(self, value: bool) -> None:
        """Включает перенос заказчика (для тестов и повторного открытия)."""
        self._transfer_customer.setChecked(value)

    # --- загрузка файла -------------------------------------------------

    def browse(self) -> bool:
        """Диалог выбора файла."""
        start = self._settings.last_dir or Path.cwd()
        chosen = QFileDialog.getOpenFileName(
            self,
            "Импорт профиля",
            str(start),
            _FILE_FILTER,
        )
        if not chosen or not chosen[0]:
            return False
        return self.load(Path(chosen[0]))

    def _load_from_edit(self) -> bool:
        target = self.path
        return self.load(target) if target is not None else False

    def load(self, path: str | Path) -> bool:
        """Читает файл и заполняет вкладки; ``False`` — файл не принят."""
        target = Path(path)
        try:
            source = load_import_source(target)
        except OSError as exc:
            self._show_error(f"не удалось прочитать {target}: {exc}")
            return False
        except ProjectError as exc:
            self._show_error(str(exc))
            return False
        self._settings.last_dir = target.parent
        self._source = source
        self._path_edit.setText(str(target))
        self._fill_territories(source)
        self._prepare_customer(source)
        self._update_summary()
        self._tabs.setCurrentIndex(0 if not source.entries else 1)
        return True

    def _show_error(self, message: str) -> None:
        self._source = None
        self._run_button.setEnabled(False)
        self._summary_label.setText(message)
        QMessageBox.warning(self, "Импорт профиля", message)

    def _prepare_customer(self, source: ImportSource) -> None:
        """Перенос заказчика включён по умолчанию для демо-проекта."""
        current = self._current.customer
        incoming = source.customer
        demo = current.customer_id == DEMO_CUSTOMER_ID or not self._current.territories
        same = normalize_name(current.display_name) == normalize_name(incoming.display_name)
        self._suppress = True
        self._transfer_customer.setChecked(not same and demo)
        self._suppress = False
        if same:
            self._customer_label.setText(
                f"{incoming.display_name} — совпадает с заказчиком проекта"
            )
        elif demo:
            self._customer_label.setText(
                f"{incoming.display_name} — заменит {current.display_name!r} в проекте"
            )
        else:
            self._customer_label.setText(
                f"{incoming.display_name} — в проекте {current.display_name!r};"
                " перенос включается вручную"
            )

    # --- таблица территорий ---------------------------------------------

    def _fill_territories(self, source: ImportSource) -> None:
        """Список территорий-кандидатов; по умолчанию отмечены все."""
        table = self._territory_table
        table.blockSignals(True)
        table.setRowCount(len(source.entries))
        for row, entry in enumerate(source.entries):
            check = QTableWidgetItem()
            check.setFlags(
                Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
            )
            check.setCheckState(Qt.CheckState.Checked)
            check.setData(Qt.ItemDataRole.UserRole, entry.key)
            table.setItem(row, 0, check)
            table.setItem(row, 1, _plain(f"{entry.key} · {entry.title}"))
            table.setItem(row, 2, _plain(entry.asset_type or "—"))
            table.setItem(row, 3, _plain(str(entry.parameter_count)))
            table.setItem(row, 4, _plain(entry.kappa_text))
            table.setItem(row, 5, _plain(entry.kappa_plus_text))
            table.setItem(row, 6, _plain(entry.note or "—"))
        table.blockSignals(False)
        table.resizeColumnsToContents()
        table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)

    def _check_all(self, checked: bool) -> None:
        table = self._territory_table
        table.blockSignals(True)
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for row in range(table.rowCount()):
            item = table.item(row, 0)
            if item is not None:
                item.setCheckState(state)
        table.blockSignals(False)
        self._update_summary()

    def set_selection(self, keys: Iterable[str]) -> None:
        """Отмечает только указанные территории (для тестов и повторного входа)."""
        selected = set(keys)
        table = self._territory_table
        table.blockSignals(True)
        for row in range(table.rowCount()):
            item = table.item(row, 0)
            if item is None:
                continue
            state = (
                Qt.CheckState.Checked
                if str(item.data(Qt.ItemDataRole.UserRole)) in selected
                else Qt.CheckState.Unchecked
            )
            item.setCheckState(state)
        table.blockSignals(False)
        self._update_summary()

    def _on_item_changed(self, _item: QTableWidgetItem) -> None:
        if self._suppress:
            return
        self._update_summary()

    def _on_tab_changed(self, _index: int) -> None:
        self._update_summary()

    # --- сводка и задание -----------------------------------------------

    def _update_summary(self) -> None:
        source = self._source
        if source is None:
            self._summary_label.setText("файл не выбран")
            self._run_button.setEnabled(False)
            self._plan_view.setPlainText("")
            return
        metrics = completeness(source.section)
        self._summary_label.setText(
            f"{source.format_title} · территорий {source.territory_count}"
            f" · параметров {source.parameter_count}"
            f" · κ {metrics.kappa_text} · κ+ {metrics.kappa_plus_text}"
        )
        self._plan_view.setPlainText(self._plan())
        self._run_button.setEnabled(bool(self.selected_keys))

    def _plan(self) -> str:
        """Текст задания на импорт для вкладки «Выполнить»."""
        source = self._source
        if source is None:
            return ""
        keys = self.selected_keys
        chosen = [entry for entry in source.entries if entry.key in set(keys)]
        lines = [
            f"файл: {source.path}",
            f"формат: {source.format_title}",
            f"заказчик в файле: {source.customer.display_name}",
        ]
        customer_id = source.customer.customer_id
        if customer_id:
            lines.append(f"идентификатор заказчика: {customer_id}")
        if source.customer.region:
            lines.append(f"регион: {source.customer.region}")
        override = self.customer_override
        if override is not None:
            lines.append(
                f"заказчик проекта: {self._current.customer.display_name!r}"
                f" → {override.display_name!r}"
            )
        else:
            lines.append(f"заказчик проекта остаётся: {self._current.customer.display_name}")
        lines.append("")
        lines.append(f"территорий к импорту: {len(chosen)} из {source.territory_count}")
        for entry in chosen:
            lines.append(
                f"  {entry.key} · {entry.title}"
                f" · параметров {entry.parameter_count}"
                f" · κ {entry.kappa_text} · κ+ {entry.kappa_plus_text}"
            )
        conflicts = self._conflicts(chosen_keys=keys)
        if conflicts:
            lines.append("")
            lines.append("совпадают с проектом (исход выберет окно профиля):")
            lines.extend(f"  {item}" for item in conflicts)
        if source.issues:
            lines.append("")
            lines.append("замечания файла:")
            lines.extend(f"  {item.path}: {item.message}" for item in source.issues)
        if source.unknown:
            lines.append("")
            lines.append(f"неизвестных полей сохранено: {len(source.unknown)}")
        return "\n".join(lines)

    def _conflicts(self, *, chosen_keys: Sequence[str]) -> list[str]:
        """Территории, которые уже есть в проекте по имени и источнику."""
        source = self._source
        if source is None or not self._current.territories:
            return []
        existing = {territory_key(item) for item in self._current.territories}
        result: list[str] = []
        for territory in source.build(chosen_keys).territories:
            if territory_key(territory) in existing:
                result.append(f"{territory.territory_id} · {territory.display_name}")
        return result

    # --- завершение ------------------------------------------------------

    def accept(self) -> None:
        """Выполняет импорт, только если отмечена хотя бы одна территория."""
        if self._source is None:
            QMessageBox.information(self, "Импорт профиля", "Сначала выберите файл.")
            return
        if not self.selected_keys:
            QMessageBox.information(self, "Импорт профиля", "Отметьте хотя бы одну территорию.")
            self._tabs.setCurrentIndex(1)
            return
        super().accept()


def _plain(text: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item
