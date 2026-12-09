"""Дерево проекта без Qt: узлы, обход листьев и выгрузка в Markdown (16.5.3).

Пакет не зависит от Qt, поэтому тот же обход используют окно (через
``ui/tree_model.py``), CLI и тесты: экран и файл строятся из одного набора
узлов, и выгрузка не может «спрятать» часть JSON.
"""

from __future__ import annotations

from simorph.core.tree.markdown import (
    TREE_FORMATS,
    TreeFormat,
    escape_cell,
    render_tree_markdown,
)
from simorph.core.tree.nodes import (
    ENTITY_FIELDS,
    FIELD_TITLES,
    SECTION_FIELDS,
    STATUS_MARKS,
    STATUS_TITLES,
    WORLD_LETTERS,
    NodeKind,
    TreeNode,
    apply_issues,
    build_profile_tree,
    build_tree,
    leaf_paths,
    walk,
)

__all__ = [
    "ENTITY_FIELDS",
    "FIELD_TITLES",
    "SECTION_FIELDS",
    "STATUS_MARKS",
    "STATUS_TITLES",
    "TREE_FORMATS",
    "WORLD_LETTERS",
    "NodeKind",
    "TreeFormat",
    "TreeNode",
    "apply_issues",
    "build_profile_tree",
    "build_tree",
    "escape_cell",
    "leaf_paths",
    "render_tree_markdown",
    "walk",
]
