"""Модель таблицы ключей окна «Имитационная модель» (T19-02, G19-02).

Таблица показывает все ключи территории со статусом: «сопоставлено»,
«не сопоставлено» или «ошибка». Статус считается по правилу записи и
замечаниям проверки, а не хранится в файле: правка профиля или словаря
меняет его сразу.

Фильтр — подстрока по ключу, параметру, проекции, элементу мира и правилу.
Список строк пересобирается целиком, но 1000 ключей фильтруются за доли
миллисекунды, поэтому отдельная инкрементальная фильтрация не нужна.

Плотность меняет набор видимых колонок: в «Компактном» остаются «Ключ»
и «Статус», как в дереве проекта (ADR-0013).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
)

from simorph.core.iml.model import ImlEntry, ImlTerritory
from simorph.core.issues import Issue, IssueCode, Severity

__all__ = [
    "COLUMN_TITLES",
    "COLUMN_WIDTHS",
    "COMPACT_COLUMNS",
    "ENTRY_ROLE",
    "ISSUE_ROLE",
    "KEY_ROLE",
    "STATUS_ROLE",
    "STATUS_TITLES",
    "EntryStatus",
    "ImlKeyModel",
    "entry_status",
    "issue_key",
    "path_key",
]

#: Колонки таблицы в обычном режиме.
COLUMN_TITLES: tuple[str, ...] = (
    "Ключ",
    "Параметр",
    "Проекция",
    "Элемент мира",
    "Правило",
    "Статус",
)

#: Стартовые ширины колонок: дальше границы тянутся пользователем.
COLUMN_WIDTHS: tuple[int, ...] = (240, 190, 150, 170, 130, 140)

#: Колонки, которые остаются в «Компактном» режиме.
COMPACT_COLUMNS: tuple[int, ...] = (0, 5)

#: Роли строки.
ENTRY_ROLE = int(Qt.ItemDataRole.UserRole) + 1
KEY_ROLE = ENTRY_ROLE + 1
STATUS_ROLE = KEY_ROLE + 1
ISSUE_ROLE = STATUS_ROLE + 1


class EntryStatus(StrEnum):
    """Статус записи словаря."""

    MATCHED = "matched"
    UNMATCHED = "unmatched"
    ERROR = "error"


#: Подписи статусов для колонки и подсказки.
STATUS_TITLES: dict[EntryStatus, str] = {
    EntryStatus.MATCHED: "сопоставлено",
    EntryStatus.UNMATCHED: "не сопоставлено",
    EntryStatus.ERROR: "ошибка",
}

#: Значок статуса: как в дереве проекта, без картинок.
STATUS_GLYPHS: dict[EntryStatus, str] = {
    EntryStatus.MATCHED: "●",
    EntryStatus.UNMATCHED: "○",
    EntryStatus.ERROR: "!",
}

#: Порядок статусов для сортировки: ошибки выше, совпадения ниже.
STATUS_ORDER: dict[EntryStatus, int] = {
    EntryStatus.ERROR: 0,
    EntryStatus.UNMATCHED: 1,
    EntryStatus.MATCHED: 2,
}

#: Цвет значка ошибки: тот же, что у бейджа проблем в дереве.
ERROR_COLOR = "#e5534b"

#: Поля записи в пути замечания: от длинных к коротким.
_ISSUE_FIELDS: tuple[str, ...] = (
    "profile.parameter_id",
    "profile.projection",
    "world.object_id",
    "world.category",
    "world.asset",
    "transform.op",
    "transform.params",
    "transform",
    "dynamics.model",
    "dynamics.state",
    "dynamics.update",
    "dynamics",
    "editable",
    "note",
    "rule",
    "key",
    "profile",
    "world",
)


def path_key(path: str) -> str | None:
    """Ключ записи из пути замечания.

    Ключ словаря содержит точки (``zone.count``), поэтому путь нельзя
    делить на сегменты: поле отрезается по известному суффиксу, а всё, что
    осталось после ``entries.``, — ключ.
    """
    prefix = "entries."
    if not path.startswith(prefix):
        return None
    rest = path[len(prefix) :]
    for field in _ISSUE_FIELDS:
        suffix = f".{field}"
        if rest.endswith(suffix) and len(rest) > len(suffix):
            return rest[: -len(suffix)]
    return rest or None


def issue_key(issue: Issue) -> str | None:
    """Ключ записи из пути замечания ``entries.<key>.<field>``."""
    return path_key(issue.path)


def entry_status(entry: ImlEntry, issues: list[Issue]) -> EntryStatus:
    """Статус записи: ошибка важнее «не сопоставлено»."""
    if any(item.severity is Severity.ERROR for item in issues):
        return EntryStatus.ERROR
    if entry.manual or entry.profile.parameter_id is None:
        return EntryStatus.UNMATCHED
    return EntryStatus.MATCHED


def _entry_issues(entry: ImlEntry, issues_by_key: dict[str, list[Issue]]) -> list[Issue]:
    return issues_by_key.get(entry.key, [])


def _format_rule(rule: str) -> str:
    """Правило человеческим языком: подпись колонки, а не код."""
    return {
        "one_to_one": "один к одному",
        "one_to_many": "один ко многим",
        "many_to_one": "многие к одному",
        "derived": "производное",
        "manual": "вручную",
    }.get(rule, rule)


def _format_world(entry: ImlEntry) -> str:
    """Элемент мира: объект и категория."""
    object_id = entry.world.object_id or "—"
    if entry.world.category is None:
        return object_id
    return f"{object_id} · {entry.world.category}"


class ImlKeyModel(QAbstractTableModel):
    """Таблица ключей одной территории."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._territory: ImlTerritory | None = None
        self._entries: list[ImlEntry] = []
        self._issues_by_key: dict[str, list[Issue]] = {}
        self._filter = ""
        self._sort_column = 0
        self._sort_order = Qt.SortOrder.AscendingOrder

    # --- состояние ------------------------------------------------------

    @property
    def territory(self) -> ImlTerritory | None:
        return self._territory

    def set_territory(
        self,
        territory: ImlTerritory | None,
        issues: list[Issue] | None = None,
    ) -> None:
        """Показывает записи территории с текущими замечаниями."""
        self.beginResetModel()
        self._territory = territory
        self._issues_by_key = {}
        for item in issues or []:
            key = issue_key(item)
            if key is not None:
                self._issues_by_key.setdefault(key, []).append(item)
        self._entries = self._filtered(territory)
        self._sort_entries()
        self.endResetModel()

    def set_issues(self, issues: list[Issue]) -> None:
        """Обновляет статусы без перестройки списка записей."""
        self._issues_by_key = {}
        for item in issues:
            key = issue_key(item)
            if key is not None:
                self._issues_by_key.setdefault(key, []).append(item)
        if self._entries and self._sort_column == 5:
            self.layoutAboutToBeChanged.emit()
            self._sort_entries()
            self.layoutChanged.emit()
            return
        if self._entries:
            top = self.index(0, len(COLUMN_TITLES) - 1)
            bottom = self.index(len(self._entries) - 1, len(COLUMN_TITLES) - 1)
            self.dataChanged.emit(top, bottom)

    def set_filter(self, text: str) -> None:
        """Фильтрует строки по подстроке; пустой текст показывает всё."""
        value = text.strip().lower()
        if value == self._filter:
            return
        self._filter = value
        self.beginResetModel()
        self._entries = self._filtered(self._territory)
        self._sort_entries()
        self.endResetModel()

    def sort(
        self,
        column: int,
        order: Qt.SortOrder = Qt.SortOrder.AscendingOrder,
    ) -> None:
        """Сортирует строки по колонке; порядок запоминается для новых данных."""
        if not 0 <= column < len(COLUMN_TITLES):
            return
        self.layoutAboutToBeChanged.emit()
        self._sort_column = column
        self._sort_order = order
        self._sort_entries()
        self.layoutChanged.emit()

    def _sort_entries(self) -> None:
        """Порядок строк: по выбранной колонке, при равенстве — по ключу."""
        reverse = self._sort_order == Qt.SortOrder.DescendingOrder
        column = self._sort_column
        self._entries.sort(
            key=lambda entry: (self._sort_key(entry, column), entry.key),
            reverse=reverse,
        )

    def _sort_key(self, entry: ImlEntry, column: int) -> Any:
        """Ключ сортировки колонки: для статуса — важность, иначе текст."""
        if column == 5:
            status = entry_status(entry, _entry_issues(entry, self._issues_by_key))
            return STATUS_ORDER[status]
        return self._display(entry, column, None).casefold()

    def _filtered(self, territory: ImlTerritory | None) -> list[ImlEntry]:
        """Записи территории, подходящие под фильтр, в порядке ключей."""
        if territory is None:
            return []
        if not self._filter:
            return list(territory.entries)
        needle = self._filter
        return [
            entry
            for entry in territory.entries
            if needle
            in " ".join(
                (
                    entry.key,
                    entry.profile.parameter_id or "",
                    entry.profile.projection or "",
                    entry.world.object_id or "",
                    entry.world.category or "",
                    entry.rule,
                )
            ).lower()
        ]

    # --- выборка --------------------------------------------------------

    def entries(self) -> list[ImlEntry]:
        """Показанные записи в порядке строк."""
        return list(self._entries)

    def entry_at(self, row: int) -> ImlEntry | None:
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def row_for_key(self, key: str) -> int:
        for row, entry in enumerate(self._entries):
            if entry.key == key:
                return row
        return -1

    def status_at(self, row: int) -> EntryStatus | None:
        entry = self.entry_at(row)
        if entry is None:
            return None
        return entry_status(entry, _entry_issues(entry, self._issues_by_key))

    def issues_for(self, key: str) -> list[Issue]:
        return list(self._issues_by_key.get(key, []))

    def counts(self) -> dict[EntryStatus, int]:
        """Сколько записей в каждом статусе (по показанным строкам)."""
        result = dict.fromkeys(EntryStatus, 0)
        for row in range(len(self._entries)):
            status = self.status_at(row)
            if status is not None:
                result[status] += 1
        return result

    # --- QAbstractTableModel --------------------------------------------

    def rowCount(  # noqa: N802 - Qt
        self,
        parent: QModelIndex | QPersistentModelIndex | None = None,
    ) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(self._entries)

    def columnCount(  # noqa: N802 - Qt
        self,
        parent: QModelIndex | QPersistentModelIndex | None = None,
    ) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(COLUMN_TITLES)

    def headerData(  # noqa: N802 - Qt
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = int(Qt.ItemDataRole.DisplayRole),
    ) -> Any:
        if role != int(Qt.ItemDataRole.DisplayRole):
            return None
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(COLUMN_TITLES):
            return COLUMN_TITLES[section]
        return None

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = int(Qt.ItemDataRole.DisplayRole),
    ) -> Any:
        if not index.isValid():
            return None
        entry = self.entry_at(index.row())
        if entry is None:
            return None
        column = index.column()
        status = self.status_at(index.row())

        if role == int(Qt.ItemDataRole.DisplayRole):
            return self._display(entry, column, status)
        if role == ENTRY_ROLE:
            return entry
        if role == KEY_ROLE:
            return entry.key
        if role == STATUS_ROLE:
            return status.value if status is not None else ""
        if role == ISSUE_ROLE:
            return self._tooltip(entry, status)
        if role == int(Qt.ItemDataRole.ToolTipRole):
            return self._tooltip(entry, status)
        if role == int(Qt.ItemDataRole.TextAlignmentRole) and column == 5:
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        return None

    def _display(
        self,
        entry: ImlEntry,
        column: int,
        status: EntryStatus | None,
    ) -> str:
        if column == 0:
            return entry.key
        if column == 1:
            return entry.profile.parameter_id or "—"
        if column == 2:
            return entry.profile.projection or "—"
        if column == 3:
            return _format_world(entry)
        if column == 4:
            return _format_rule(entry.rule)
        if column == 5 and status is not None:
            return f"{STATUS_GLYPHS[status]} {STATUS_TITLES[status]}"
        return ""

    def _tooltip(self, entry: ImlEntry, status: EntryStatus | None) -> str:
        """Подсказка: полная запись и замечания по ней."""
        lines = [
            f"ключ: {entry.key}",
            f"правило: {_format_rule(entry.rule)}",
            f"элемент мира: {_format_world(entry)}",
        ]
        if entry.note:
            lines.append(f"примечание: {entry.note}")
        for item in self.issues_for(entry.key):
            code = str(item.code)
            lines.append(f"{code}: {item.message}")
        if status is EntryStatus.UNMATCHED:
            lines.append("запись не участвует в генерации: только ручное размещение")
        return "\n".join(lines)


#: Коды замечаний, которые считаются ошибкой, а не предупреждением.
ERROR_CODES: frozenset[IssueCode] = frozenset(
    {
        IssueCode.DUPLICATE_ID,
        IssueCode.DANGLING_REFERENCE,
        IssueCode.INVALID_GRAPH,
        IssueCode.INVALID_TYPE,
        IssueCode.UNKNOWN_FIELD,
    }
)
