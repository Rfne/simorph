"""Тесты выгрузки дерева в Markdown (T20-06, G20-05).

Проверяется главное правило 16.5.3: множество путей листьев в файле
совпадает с множеством листьев документа, оба формата дают один состав
данных, а два экспорта одного документа побайтово равны. Экранирование
``|``, ``<`` и переводов строк не сдвигает колонки таблицы.
"""

from __future__ import annotations

import pytest

from simorph.core.models.project import ProjectDocument
from simorph.core.tree import (
    NodeKind,
    TreeNode,
    build_profile_tree,
    build_tree,
    escape_cell,
    leaf_paths,
    render_tree_markdown,
    walk,
)


@pytest.mark.unit
def test_outline_contains_every_leaf_path(project_document: ProjectDocument) -> None:
    root = build_tree(project_document)

    text = render_tree_markdown(root, title="Проект")

    leaves = leaf_paths(root)
    assert leaves
    assert all(f"`{path}`" in text for path in leaves)


@pytest.mark.unit
def test_outline_and_table_share_the_same_paths(project_document: ProjectDocument) -> None:
    root = build_tree(project_document)

    outline = render_tree_markdown(root, fmt="outline")
    table = render_tree_markdown(root, fmt="table")

    for node in walk(root):
        if not node.path:
            continue
        assert f"`{node.path}`" in outline
        assert f"| {node.path} |" in table


@pytest.mark.unit
def test_two_exports_are_byte_equal(project_document: ProjectDocument) -> None:
    first = render_tree_markdown(build_tree(project_document))
    second = render_tree_markdown(build_tree(project_document))

    assert first == second
    assert first.endswith("\n")


@pytest.mark.unit
def test_export_has_no_absolute_paths_or_time(project_document: ProjectDocument) -> None:
    text = render_tree_markdown(build_tree(project_document))

    assert ":\\" not in text
    assert "/home/" not in text
    assert "2026-" not in text


@pytest.mark.unit
def test_escaping_keeps_table_columns() -> None:
    node = TreeNode(
        label="ключ|со сдвигом",
        kind=NodeKind.FIELD,
        path="a.b",
        value_text="первая строка\nвторая <тег>",
    )
    root = TreeNode(label="Корень", kind=NodeKind.ROOT, path="", children=[node])

    text = render_tree_markdown(root, fmt="table")

    row = next(line for line in text.splitlines() if "| a.b |" in line)
    assert row.count("|") - row.count(r"\|") == 8  # 7 колонок + две границы
    assert r"ключ\|со сдвигом" in row
    assert "первая строка<br>вторая &lt;тег&gt;" in row


@pytest.mark.unit
def test_escape_cell_handles_pipe_and_newline() -> None:
    assert escape_cell("a|b") == r"a\|b"
    assert escape_cell("a\nb") == "a<br>b"
    assert escape_cell("<b>") == "&lt;b&gt;"


@pytest.mark.unit
def test_unknown_format_is_rejected(project_document: ProjectDocument) -> None:
    with pytest.raises(ValueError):
        render_tree_markdown(build_tree(project_document), fmt="json")  # type: ignore[arg-type]


@pytest.mark.unit
def test_profile_tree_renders_without_world(project_document: ProjectDocument) -> None:
    root = build_profile_tree(project_document.profile)

    text = render_tree_markdown(root, fmt="table")

    assert "| profile.territories |" in text
    assert "не собрана" in text
    assert "| profile.territories.0 |" in text
