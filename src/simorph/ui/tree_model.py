"""Модель дерева проекта для ``QTreeView`` (T2-02, T16-01…T16-03).

Узлы строит ``core/tree/nodes.py``: тот же обход используют выгрузка
в Markdown и CLI, поэтому экран и файл не расходятся. Здесь остаётся
только Qt: роли данных и модель поверх готового дерева.

Дерево одноколоночное: значение, тип, статус и пометки отдаются отдельными
ролями, а рисует их делегат ``ui/json_tree.py``. ``DisplayRole`` остаётся
подписью с бейджем, чтобы дерево читалось программами доступности.

Бейдж — счётчик ошибок в поддереве: ошибка на параметре поднимается до
группы A–J, поэтому свёрнутая ветка всё равно показывает проблему. Фильтр
оставляет узел, если совпал он сам или кто-то из потомков.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import (
    QAbstractItemModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
)
from PySide6.QtGui import QColor, QFont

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
    build_tree,
    walk,
)
from simorph.ui.icons import GROUP_COLORS, letter_icon

if TYPE_CHECKING:
    from collections.abc import Mapping

    from simorph.core.iml.model import ImlDefinition
    from simorph.core.issues import Issue
    from simorph.core.models.project import ProjectDocument

__all__ = [
    "BADGE_ROLE",
    "DEPTH_ROLE",
    "DETAIL_ROLE",
    "ENTITY_FIELDS",
    "EXCLUDED_ROLE",
    "FIELD_TITLES",
    "KIND_ROLE",
    "LABEL_ROLE",
    "PATH_ROLE",
    "SECTION_FIELDS",
    "STATUS_MARKS",
    "STATUS_ROLE",
    "STATUS_TITLES",
    "TERRITORY_ROLE",
    "TYPE_ROLE",
    "VALUE_ROLE",
    "WORLD_LETTERS",
    "NodeKind",
    "ProjectTreeModel",
    "TreeNode",
    "build_tree",
]

#: Роли данных.
PATH_ROLE = int(Qt.ItemDataRole.UserRole) + 1
KIND_ROLE = PATH_ROLE + 1
LABEL_ROLE = KIND_ROLE + 1
VALUE_ROLE = LABEL_ROLE + 1
DEPTH_ROLE = VALUE_ROLE + 1
TYPE_ROLE = DEPTH_ROLE + 1
STATUS_ROLE = TYPE_ROLE + 1
DETAIL_ROLE = STATUS_ROLE + 1
EXCLUDED_ROLE = DETAIL_ROLE + 1
BADGE_ROLE = EXCLUDED_ROLE + 1
TERRITORY_ROLE = BADGE_ROLE + 1

#: Индекс, каким его может передать Qt.
IndexLike = QModelIndex | QPersistentModelIndex


class ProjectTreeModel(QAbstractItemModel):
    """Дерево проекта для ``QTreeView``."""

    #: Заголовок единственной колонки дерева.
    HEADERS: tuple[str, ...] = ("Объект",)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._root = TreeNode(label="", kind=NodeKind.ROOT, path="")
        self._by_path: dict[str, TreeNode] = {}
        self._filter = ""
        self._visible: dict[int, list[TreeNode]] = {}
        self._matches_cache: dict[int, bool] = {}

    # --- наполнение -----------------------------------------------------

    def set_document(
        self,
        document: ProjectDocument,
        definitions: Mapping[str, ImlDefinition] | None = None,
    ) -> None:
        """Перестраивает дерево из документа; словари задают статус сцен."""
        self.beginResetModel()
        self._root = build_tree(document, definitions)
        self._by_path = {}
        for node in self.walk():
            self._by_path[node.path] = node
            for alias in node.aliases:
                self._by_path.setdefault(alias, node)
        self._visible.clear()
        self._matches_cache.clear()
        self.endResetModel()

    def set_issues(self, issues: list[Issue]) -> None:
        """Раскладывает замечания по узлам и поднимает счётчики к корню."""
        self.beginResetModel()
        apply_issues(self._root, issues)
        self.endResetModel()

    def set_filter(self, text: str) -> None:
        """Показывает узлы, совпавшие с фильтром, и их предков."""
        self.beginResetModel()
        self._filter = text.strip().casefold()
        self._visible.clear()
        self._matches_cache.clear()
        self.endResetModel()

    @property
    def filter_text(self) -> str:
        return self._filter

    # --- поиск узлов ----------------------------------------------------

    def walk(self) -> list[TreeNode]:
        """Все узлы в порядке обхода в глубину."""
        return walk(self._root)

    def node_for_path(self, path: str) -> TreeNode | None:
        """Узел по точному пути или ближайший существующий предок."""
        node = self._by_path.get(path)
        if node is not None:
            return node
        parts = path.split(".")
        while parts:
            parts.pop()
            candidate = self._by_path.get(".".join(parts))
            if candidate is not None:
                return candidate
        return None

    def index_for_path(self, path: str) -> QModelIndex:
        """Индекс узла по пути; невалидный индекс, если пути нет."""
        node = self._by_path.get(path)
        if node is None:
            return QModelIndex()
        return self._index_for_node(node)

    def _index_for_node(self, node: TreeNode) -> QModelIndex:
        chain: list[TreeNode] = []
        current: TreeNode | None = node
        while current is not None and current is not self._root:
            chain.append(current)
            current = current.parent
        index = QModelIndex()
        for item in reversed(chain):
            parent = item.parent
            if parent is None:
                return QModelIndex()
            siblings = self._children(parent)
            try:
                row = siblings.index(item)
            except ValueError:
                return QModelIndex()
            index = self.index(row, 0, index if index.isValid() else QModelIndex())
        return index

    # --- фильтрация -----------------------------------------------------

    def _matches(self, node: TreeNode) -> bool:
        if not self._filter:
            return True
        haystack = (node.label, node.path, node.value_text)
        return any(self._filter in part.casefold() for part in haystack)

    def _subtree_matches(self, node: TreeNode) -> bool:
        key = id(node)
        cached = self._matches_cache.get(key)
        if cached is not None:
            return cached
        result = self._matches(node) or any(self._subtree_matches(child) for child in node.children)
        self._matches_cache[key] = result
        return result

    def _children(self, node: TreeNode) -> list[TreeNode]:
        if not self._filter:
            return node.children
        key = id(node)
        cached = self._visible.get(key)
        if cached is None:
            cached = [child for child in node.children if self._subtree_matches(child)]
            self._visible[key] = cached
        return cached

    # --- QAbstractItemModel ---------------------------------------------

    def _node(self, index: IndexLike | None) -> TreeNode | None:
        """Узел из индекса Qt; ``None`` для невалидного индекса."""
        if index is None or not index.isValid():
            return None
        pointer = index.internalPointer()
        return pointer if isinstance(pointer, TreeNode) else None

    def rowCount(self, parent: IndexLike | None = None) -> int:
        if parent is None or not parent.isValid():
            return len(self._children(self._root))
        node = self._node(parent)
        return 0 if node is None else len(self._children(node))

    def columnCount(self, parent: IndexLike | None = None) -> int:
        return len(self.HEADERS)

    def index(
        self,
        row: int,
        column: int,
        parent: IndexLike | None = None,
    ) -> QModelIndex:
        parent_node = self._root
        if parent is not None and parent.isValid():
            candidate = self._node(parent)
            if candidate is None:
                return QModelIndex()
            parent_node = candidate
        children = self._children(parent_node)
        if not 0 <= row < len(children) or not 0 <= column < len(self.HEADERS):
            return QModelIndex()
        return self.createIndex(row, column, children[row])

    def parent(self, index: IndexLike | None = None) -> QModelIndex:  # type: ignore[override]
        node = self._node(index)
        if node is None or node.parent is None or node.parent is self._root:
            return QModelIndex()
        return self._index_for_node(node.parent)

    def data(
        self,
        index: IndexLike | None,
        role: int = int(Qt.ItemDataRole.DisplayRole),
    ) -> Any:
        node = self._node(index)
        if node is None or index is None:
            return None

        if role == int(Qt.ItemDataRole.DisplayRole):
            return self._label_with_badge(node)
        if role == int(Qt.ItemDataRole.DecorationRole) and index.column() == 0:
            return self._icon_for(node)
        if role == int(Qt.ItemDataRole.ToolTipRole):
            return self._tooltip(node)
        if role == int(Qt.ItemDataRole.ForegroundRole):
            if node.errors:
                return QColor("#e5534b")
            if node.warnings:
                return QColor("#c69026")
            return None
        if role == int(Qt.ItemDataRole.FontRole) and node.kind in (NodeKind.ROOT, NodeKind.GROUP):
            font = QFont()
            font.setBold(True)
            return font
        if role == PATH_ROLE:
            return node.path
        if role == KIND_ROLE:
            return str(node.kind)
        if role == LABEL_ROLE:
            return node.label
        if role == VALUE_ROLE:
            return node.value_text
        if role == DEPTH_ROLE:
            return node.depth
        if role == TYPE_ROLE:
            return node.type_letter
        if role == STATUS_ROLE:
            return node.status
        if role == DETAIL_ROLE:
            return node.details
        if role == EXCLUDED_ROLE:
            return node.excluded
        if role == BADGE_ROLE:
            return node.badge
        if role == TERRITORY_ROLE:
            return node.territory_id
        return None

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = int(Qt.ItemDataRole.DisplayRole),
    ) -> Any:
        if role != int(Qt.ItemDataRole.DisplayRole):
            return None
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(self.HEADERS):
            return self.HEADERS[section]
        return None

    def flags(self, index: IndexLike | None) -> Qt.ItemFlag:
        if index is None or not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

    # --- оформление -----------------------------------------------------

    def _label_with_badge(self, node: TreeNode) -> str:
        badge = node.badge
        return f"{node.label}  {badge}" if badge else node.label

    def _tooltip(self, node: TreeNode) -> str:
        lines = [node.label, f"путь: {node.path or '<корень>'}"]
        if node.status:
            lines.append(f"статус: {node.status_text}")
        if node.value_text and node.value_text != node.status_text:
            lines.append(f"значение: {node.value_text}")
        if node.details:
            lines.append(node.details)
        if node.errors:
            lines.append(f"ошибок: {node.errors}")
        if node.warnings:
            lines.append(f"предупреждений: {node.warnings}")
        return "\n".join(lines)

    def _icon_for(self, node: TreeNode) -> Any:
        if node.kind is NodeKind.ROOT:
            return letter_icon("S", GROUP_COLORS["project"])
        if node.kind is NodeKind.GROUP:
            letter = getattr(node, "icon_letter", "•")
            return letter_icon(str(letter), GROUP_COLORS.get(node.section, GROUP_COLORS["entity"]))
        if node.kind is NodeKind.ENTITY:
            return letter_icon("•", GROUP_COLORS["entity"], 10)
        return None
