"""Общие правила Markdown-выгрузки (16.5.3, 16.10.5).

Оба экспорта — дерево проекта и определение ИМ — пишутся в один и тот же
Markdown, поэтому экранирование живёт в одном месте: символ ``|`` ломает
ячейку таблицы, ``<`` и ``>`` превращаются в HTML-тег, а перевод строки
разрывает строку файла. После экранирования значение читается и в Git,
и в предпросмотре, и колонки не сдвигаются.
"""

from __future__ import annotations

from typing import Final

__all__ = ["EMPTY_CELL", "escape_cell"]

#: Что пишется в пустой ячейке: запись не отбрасывается из-за пустого поля.
EMPTY_CELL: Final = "—"


def escape_cell(text: str) -> str:
    """Готовит значение для ячейки Markdown: ``|``, ``<``, ``>`` и переводы строк."""
    escaped = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>")
    escaped = escaped.replace("|", r"\|")
    escaped = escaped.replace("<", "&lt;").replace(">", "&gt;")
    return escaped.replace("&lt;br&gt;", "<br>")
