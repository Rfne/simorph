"""Диалог ошибок импорта профиля (T14-06, FR-PRF-18).

Ошибки опубликованной JSON Schema адресуются JSON Pointer. Диалог
показывает важность, адрес, поле схемы и текст; двойной щелчок открывает
JSON-редактор на нужном поле, кнопка копирует адрес в буфер обмена.

Диалог не меняет проект: он только показывает, почему импорт остановлен,
и помогает исправить файл в редакторе вкладки профиля.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from simorph.core.profile.schema import SchemaIssue, pointer_position
from simorph.ui.json_editor import JsonEditor

__all__ = ["ImportIssuesDialog"]

#: Подписи важности для таблицы.
_SEVERITY_TITLES: dict[str, str] = {"error": "ошибка", "warning": "предупреждение"}


class ImportIssuesDialog(QDialog):
    """Список расхождений профиля с опубликованной схемой."""

    def __init__(
        self,
        issues: list[SchemaIssue],
        *,
        editor: JsonEditor | None = None,
        text: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._issues = list(issues)
        self._editor = editor
        self._text = text
        self.setWindowTitle("Ошибки импорта профиля")
        self.resize(820, 380)

        self.table = QTableWidget(len(self._issues), 4, self)
        self.table.setHorizontalHeaderLabels(["Важность", "Адрес", "Поле схемы", "Сообщение"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for row, item in enumerate(self._issues):
            severity = _SEVERITY_TITLES.get(str(item.severity), str(item.severity))
            pointer_item = QTableWidgetItem(item.pointer)
            pointer_item.setData(Qt.ItemDataRole.UserRole, item.pointer)
            self.table.setItem(row, 0, QTableWidgetItem(severity))
            self.table.setItem(row, 1, pointer_item)
            self.table.setItem(row, 2, QTableWidgetItem(item.schema_path))
            self.table.setItem(row, 3, QTableWidgetItem(item.message))
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemDoubleClicked.connect(lambda item: self._activate(item.row()))

        copy_button = QPushButton("Копировать адрес")
        copy_button.clicked.connect(self.copy_pointer)
        goto_button = QPushButton("Перейти к полю")
        goto_button.clicked.connect(lambda: self.goto(self.current_pointer()))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)

        actions = QHBoxLayout()
        actions.addWidget(copy_button)
        actions.addWidget(goto_button)
        actions.addStretch(1)
        actions.addWidget(buttons)

        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addLayout(actions)

    @property
    def issues(self) -> list[SchemaIssue]:
        """Расхождения, которые показывает диалог."""
        return list(self._issues)

    def current_pointer(self) -> str:
        """Адрес выбранной строки."""
        row = self.table.currentRow()
        if row < 0 or row >= len(self._issues):
            return ""
        return self._issues[row].pointer

    def copy_pointer(self) -> None:
        """Копирует адрес выбранной строки в буфер обмена."""
        pointer = self.current_pointer()
        if pointer:
            QGuiApplication.clipboard().setText(pointer)

    def goto(self, pointer: str) -> bool:
        """Ставит курсор редактора на поле; ``False``, если путь не найден.

        Для отсутствующего обязательного поля адрес указывает на свойство,
        которого в тексте нет, поэтому используется ближайший существующий
        предок — обычно объект, где поле должно быть.
        """
        if not pointer:
            return False
        for candidate in _pointer_chain(pointer):
            position = pointer_position(self._text, candidate)
            if position is None:
                continue
            if self._editor is not None:
                self._editor.highlight_error(*position)
            return True
        return False

    def _activate(self, row: int) -> None:
        if 0 <= row < len(self._issues) and self.goto(self._issues[row].pointer):
            self.accept()


def _pointer_chain(pointer: str) -> list[str]:
    """Указатель и его предки: от точного адреса к корню."""
    parts = pointer.split("/")
    chain: list[str] = []
    for end in range(len(parts), 0, -1):
        candidate = "/".join(parts[:end])
        if candidate not in chain:
            chain.append(candidate)
    return chain
