"""Выгрузка дерева проекта в Markdown (16.5.3, T20-06).

Дерево выгружается тем же обходом, которым отрисовывается: экран и файл
строятся из одного набора узлов (``core/tree/nodes.py``), поэтому выгрузка
не может «спрятать» часть JSON.

Два формата: ``outline`` — вложенный список, повторяющий дерево, и ``table`` —
плоская таблица с колонкой «Уровень». Оба дают один состав данных: путь
каждого узла попадает в файл, поэтому множество путей листьев в файле
совпадает с множеством листьев документа.

Порядок — порядок документа, а не алфавит. Время запуска и абсолютные пути
не пишутся (NFR-REP-08): два прогона на одном документе дают побайтово
равный файл. Символы ``|``, ``<`` и ``>`` экранируются, переводы строк
заменяются ``<br>``.
"""

from __future__ import annotations

from typing import Final, Literal

from simorph.core.markdown import escape_cell
from simorph.core.tree.nodes import TreeNode

__all__ = [
    "TREE_FORMATS",
    "TreeFormat",
    "escape_cell",
    "render_tree_markdown",
]

#: Допустимые форматы выгрузки дерева.
TreeFormat = Literal["outline", "table"]

#: Форматы для argparse и диалогов.
TREE_FORMATS: Final[tuple[str, ...]] = ("outline", "table")

#: Колонки плоской таблицы дерева.
TREE_COLUMNS: Final[tuple[str, ...]] = (
    "Уровень",
    "Путь",
    "Ключ",
    "Значение",
    "Тип",
    "Статус",
    "Атрибуты",
)


def _line(node: TreeNode) -> str:
    """Содержимое пункта списка: подпись, значение, путь, атрибуты."""
    parts = [f"**{escape_cell(node.label)}**"]
    value = node.value_text
    if value.startswith("· "):
        # Статус сцены уже несёт свой значок: второй разделитель не нужен.
        value = value[2:]
    if value:
        parts.append(escape_cell(value))
    if node.path:
        parts.append(f"`{escape_cell(node.path)}`")
    if node.details:
        parts.append(f"*{escape_cell(node.details)}*")
    badge = node.badge
    if badge:
        parts.append(escape_cell(badge))
    return " · ".join(parts)


def _render_outline(node: TreeNode, depth: int = 0) -> list[str]:
    """Вложенный список: отступ на уровень, как у дерева окна."""
    lines = [f"{'  ' * depth}- {_line(node)}"]
    for child in node.children:
        lines.extend(_render_outline(child, depth + 1))
    return lines


def _row(node: TreeNode) -> str:
    """Строка плоской таблицы: уровень, путь и значение узла."""
    cells = (
        str(node.depth),
        node.path or "—",
        node.label,
        node.value_text or "—",
        node.type_letter or "—",
        node.status_text or "—",
        " · ".join(part for part in (node.details, node.badge) if part) or "—",
    )
    return "| " + " | ".join(escape_cell(cell) for cell in cells) + " |"


def _render_table(root: TreeNode) -> list[str]:
    """Плоская таблица: одна строка на узел, уровень — колонкой."""
    header = "| " + " | ".join(TREE_COLUMNS) + " |"
    divider = "| " + " | ".join("---" for _ in TREE_COLUMNS) + " |"
    rows = [header, divider]
    stack = [root]
    while stack:
        node = stack.pop()
        rows.append(_row(node))
        stack.extend(reversed(node.children))
    return rows


def render_tree_markdown(
    root: TreeNode,
    *,
    title: str | None = None,
    fmt: TreeFormat = "outline",
) -> str:
    """Рендерит дерево в Markdown.

    Args:
        root: корень дерева из :func:`simorph.core.tree.nodes.build_tree`.
        title: заголовок первого уровня; по умолчанию — подпись корня.
        fmt: ``outline`` (вложенный список) или ``table`` (плоская таблица).

    Returns:
        Текст файла: UTF-8, ``\\n``, без времени и абсолютных путей.

    Raises:
        ValueError: неизвестный формат.
    """
    if fmt not in TREE_FORMATS:
        raise ValueError(f"неизвестный формат выгрузки дерева: {fmt}")

    heading = title or root.label or "Дерево проекта"
    lines = [f"# {escape_cell(heading)}", ""]
    if fmt == "table":
        lines.extend(_render_table(root))
    else:
        lines.extend(_render_outline(root))
    return "\n".join(lines) + "\n"
