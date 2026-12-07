"""Документ определения ИМ и стек правок окна (T19-03).

Определение — не раздел ``project.json``, поэтому у него свой документ и
свой ``QUndoStack``: правка словаря не смешивается с историей правок
проекта. Одна правка записи — одна команда undo, как и в ``DocumentStore``.

Документ неизменяем: команда хранит прежний и новый снимок целиком. Это
дороже точечной правки, но после undo документ побайтово тот же, что был
до правки, а ссылки между записями не расходятся.
"""

from __future__ import annotations

import contextlib
from typing import Any, Final

from PySide6.QtGui import QUndoCommand, QUndoStack

from simorph.core.iml.model import ImlDocument, ImlEntry, ImlTerritory

__all__ = ["IML_UNDO_LIMIT", "ImlDocumentStore", "SetEntryCommand"]

#: Лимит шагов истории правок словаря.
IML_UNDO_LIMIT: Final = 100


class ImlDocumentStore:
    """Текущее определение и стек правок над ним."""

    def __init__(self, document: ImlDocument, *, limit: int = IML_UNDO_LIMIT) -> None:
        self._document = document
        self._stack = QUndoStack()
        self._stack.setUndoLimit(limit)
        self._listeners: list[Any] = []

    @property
    def document(self) -> ImlDocument:
        return self._document

    @property
    def stack(self) -> QUndoStack:
        return self._stack

    def add_listener(self, callback: Any) -> None:
        """Подписывает на смену определения."""
        self._listeners.append(callback)

    def remove_listener(self, callback: Any) -> None:
        """Отписывает от смены определения (закрытая вкладка не держит ссылку)."""
        with contextlib.suppress(ValueError):
            self._listeners.remove(callback)

    def _emit(self) -> None:
        for callback in self._listeners:
            callback(self._document)

    def _replace(self, document: ImlDocument) -> None:
        self._document = document
        self._emit()

    def reset(self, document: ImlDocument) -> None:
        """Заменяет определение и очищает историю (загрузка файла)."""
        self._stack.clear()
        self._replace(document)

    # --- правки ---------------------------------------------------------

    def set_entry(
        self,
        territory_id: str,
        entry: ImlEntry,
        *,
        text: str = "",
    ) -> bool:
        """Заменяет запись по ключу или добавляет её, если ключа нет."""
        before = self._document
        territory = before.territory(territory_id)
        if territory is None:
            return False
        entries = [entry if item.key == entry.key else item for item in territory.entries]
        if territory.entry(entry.key) is None:
            entries.append(entry)
        after = self._with_entries(before, territory, entries)
        if after == before:
            return False
        self._stack.push(SetEntryCommand(self, before, after, text=text or f"правка {entry.key}"))
        return True

    def add_entry(self, territory_id: str, entry: ImlEntry) -> bool:
        """Добавляет запись; занятый ключ не перезаписывается."""
        territory = self._document.territory(territory_id)
        if territory is None or territory.entry(entry.key) is not None:
            return False
        return self.set_entry(territory_id, entry, text=f"добавление {entry.key}")

    def remove_entry(self, territory_id: str, key: str) -> bool:
        """Удаляет запись по ключу."""
        before = self._document
        territory = before.territory(territory_id)
        if territory is None or territory.entry(key) is None:
            return False
        entries = [item for item in territory.entries if item.key != key]
        after = self._with_entries(before, territory, entries)
        self._stack.push(SetEntryCommand(self, before, after, text=f"удаление {key}"))
        return True

    def add_territory(self, territory: ImlTerritory) -> bool:
        """Добавляет определение территории, если её ещё нет."""
        before = self._document
        if before.territory(territory.territory_id) is not None:
            return False
        after = before.model_copy(update={"territories": [*before.territories, territory]})
        self._stack.push(
            SetEntryCommand(
                self,
                before,
                after,
                text=f"определение территории {territory.territory_id}",
            )
        )
        return True

    def set_document(self, document: ImlDocument, *, text: str = "изменение определения") -> None:
        """Заменяет документ целиком одной командой undo."""
        before = self._document
        if document == before:
            return
        self._stack.push(SetEntryCommand(self, before, document, text=text))

    @staticmethod
    def _with_entries(
        document: ImlDocument,
        territory: ImlTerritory,
        entries: list[ImlEntry],
    ) -> ImlDocument:
        """Документ с новым списком записей одной территории."""
        updated = territory.model_copy(update={"entries": entries})
        territories = [
            updated if item.territory_id == territory.territory_id else item
            for item in document.territories
        ]
        return document.model_copy(update={"territories": territories})

    # --- история --------------------------------------------------------

    def undo_text(self) -> str:
        return self._stack.undoText()

    def redo_text(self) -> str:
        return self._stack.redoText()

    def can_undo(self) -> bool:
        return self._stack.canUndo()

    def can_redo(self) -> bool:
        return self._stack.canRedo()

    def undo(self) -> None:
        self._stack.undo()

    def redo(self) -> None:
        self._stack.redo()

    @property
    def is_modified(self) -> bool:
        """Есть ли неприменённые к файлу правки."""
        return not self._stack.isClean()

    def mark_saved(self) -> None:
        """Фиксирует точку сохранения: дальнейшие правки снова делают документ грязным."""
        self._stack.setClean()


class SetEntryCommand(QUndoCommand):
    """Правка определения целиком: прежний и новый снимок известны заранее."""

    def __init__(
        self,
        store: ImlDocumentStore,
        before: ImlDocument,
        after: ImlDocument,
        *,
        text: str = "",
    ) -> None:
        super().__init__(text)
        self._store = store
        self._before = before
        self._after = after

    def redo(self) -> None:
        self._store._replace(self._after)

    def undo(self) -> None:
        self._store._replace(self._before)
