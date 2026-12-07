"""Модель дерева проекта (T2-02, T16-01…T16-03).

Дерево строится из документа обобщённо: корень — проект, шесть групп —
разделы, дальше сущности и их поля. Путь узла совпадает с путём pydantic
(``agents.0.sensors.1.id``), поэтому замечания валидатора ложатся на узлы
без пересчёта, а переход по ошибке — это поиск узла по пути.

Два раздела строятся по правилам TRD 16.5: в «Профиле» потомки территории —
десять групп параметров A–J, а не отдельные параметры; в «Мире» — территории
и элементы их сцен. Остальные разделы остаются обобщёнными.

Дерево одноколоночное: значение, тип, статус и пометки отдаются отдельными
ролями, а рисует их делегат ``ui/json_tree.py``. ``DisplayRole`` остаётся
подписью с бейджем, чтобы дерево читалось программами доступности.

Бейдж — счётчик ошибок в поддереве: ошибка на параметре поднимается до
группы A–J, поэтому свёрнутая ветка всё равно показывает проблему. Фильтр
оставляет узел, если совпал он сам или кто-то из потомков.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel
from PySide6.QtCore import (
    QAbstractItemModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
)
from PySide6.QtGui import QColor, QFont

from simorph.core.issues import Issue, Severity
from simorph.core.models.profile import ProfileSection, TerritorySection
from simorph.core.models.project import ProjectDocument
from simorph.core.models.world import WorldSection
from simorph.core.profile.spec import BLOCK_TITLES
from simorph.core.world.status import scene_status
from simorph.ui.icons import GROUP_COLORS, letter_icon

if TYPE_CHECKING:
    from collections.abc import Mapping

    from simorph.core.iml.model import ImlDefinition

__all__ = [
    "BADGE_ROLE",
    "DEPTH_ROLE",
    "DETAIL_ROLE",
    "EXCLUDED_ROLE",
    "FIELD_TITLES",
    "KIND_ROLE",
    "LABEL_ROLE",
    "PATH_ROLE",
    "SECTION_FIELDS",
    "STATUS_ROLE",
    "TERRITORY_ROLE",
    "TYPE_ROLE",
    "VALUE_ROLE",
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

#: Подписи статуса сцены для строки дерева.
STATUS_TITLES: dict[str, str] = {
    "actual": "актуальна",
    "stale": "устарела",
    "missing": "не собрана",
}

#: Значки статуса сцены: заполненный, полый, точка.
STATUS_MARKS: dict[str, str] = {
    "actual": "●",
    "stale": "○",
    "missing": "·",
}

#: Буквы категорий элементов мира.
WORLD_LETTERS: dict[str, str] = {
    "zones": "З",
    "buildings": "Б",
    "equipment": "О",
    "trees": "Д",
    "water": "В",
}

#: Индекс, каким его может передать Qt.
IndexLike = QModelIndex | QPersistentModelIndex


class NodeKind(StrEnum):
    """Тип узла дерева."""

    ROOT = "root"
    GROUP = "group"
    ENTITY = "entity"
    FIELD = "field"


#: Шесть групп дерева: раздел документа и его заголовок.
SECTION_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("profile", "Профиль", "П"),
    ("world", "Мир", "М"),
    ("agents", "Агенты", "А"),
    ("exercises", "Тестовые миссии", "Т"),
    ("pipelines", "Конвейеры", "К"),
    ("reports", "Отчёты", "О"),
)

#: Русские подписи полей; неизвестное поле показывается своим именем.
FIELD_TITLES: dict[str, str] = {
    "schema_version": "версия схемы",
    "project_id": "идентификатор проекта",
    "name": "название",
    "created_at": "создан",
    "updated_at": "изменён",
    "transport": "транспорт",
    "settings": "настройки проекта",
    "mode": "режим",
    "domain_id": "домен",
    "theme": "тема",
    "language": "язык",
    "offline": "офлайн",
    "customer": "заказчик",
    "parameters": "параметры",
    "value": "значение",
    "source": "источник",
    "klass": "класс",
    "world_id": "мир",
    "seed": "seed",
    "terrain": "рельеф",
    "size_m": "размер, м",
    "elevation_m": "перепад высот, м",
    "mesh": "меш",
    "zones": "зоны",
    "polygon": "полигон",
    "kind": "вид",
    "buildings": "здания",
    "zone": "зона",
    "footprint": "пятно застройки",
    "floors": "этажей",
    "height_m": "высота, м",
    "equipment": "оборудование",
    "pose": "поза",
    "trees": "деревья",
    "water": "водоёмы",
    "lighting": "освещение",
    "sun_azimuth_deg": "азимут солнца, °",
    "sun_elevation_deg": "высота солнца, °",
    "cloudiness": "облачность",
    "wind": "ветер",
    "speed_mps": "скорость, м/с",
    "direction_deg": "направление, °",
    "gust_model": "модель порывов",
    "agent_id": "агент",
    "role": "роль",
    "links": "звенья",
    "joints": "суставы",
    "sensors": "сенсоры",
    "actuators": "актуаторы",
    "links_comm": "каналы связи",
    "type": "тип",
    "mass_kg": "масса, кг",
    "parent": "родитель",
    "child": "потомок",
    "axis": "ось",
    "link": "звено",
    "rate_hz": "частота, Гц",
    "resolution": "разрешение",
    "bit_depth": "глубина цвета, бит",
    "baseline_m": "база, м",
    "fov_deg": "угол обзора, °",
    "range_m": "дальность, м",
    "noise": "шум",
    "latency_ms": "задержка, мс",
    "joint": "сустав",
    "max_speed_rad_s": "макс. скорость, рад/с",
    "max_speed_mps": "макс. скорость, м/с",
    "max_torque_nm": "макс. момент, Н·м",
    "max_force_n": "макс. усилие, Н",
    "range_deg": "диапазон, °",
    "response_ms": "отклик, мс",
    "channels": "каналы",
    "bandwidth_mbps": "полоса, Мбит/с",
    "loss": "потери",
    "exercise_id": "упражнение",
    "missions": "миссии",
    "mission_id": "миссия",
    "elements": "элементы",
    "next": "далее",
    "sensor": "сенсор",
    "duration_s": "длительность, с",
    "ttl_s": "TTL, с",
    "priority": "приоритет",
    "iterations": "итераций",
    "condition": "условие",
    "pipeline_id": "конвейер",
    "nodes": "узлы",
    "edges": "связи",
    "params": "параметры",
    "from": "откуда",
    "to": "куда",
    "report_id": "отчёт",
    "template": "шаблон",
    "pipeline_ids": "конвейеры",
    "formats": "форматы",
}

#: Поля, значение которых — сущность или список сущностей.
ENTITY_FIELDS: frozenset[str] = frozenset(
    {
        "profile",
        "world",
        "agents",
        "exercises",
        "pipelines",
        "reports",
        "parameters",
        "zones",
        "buildings",
        "equipment",
        "trees",
        "water",
        "links",
        "joints",
        "sensors",
        "actuators",
        "links_comm",
        "missions",
        "elements",
        "nodes",
        "edges",
        "terrain",
        "lighting",
        "wind",
        "transport",
        "settings",
        "customer",
    }
)

#: Поля-идентификаторы: по ним подписывается сущность в дереве.
_ID_FIELDS: tuple[str, ...] = (
    "id",
    "agent_id",
    "exercise_id",
    "pipeline_id",
    "report_id",
    "world_id",
    "mission_id",
    "project_id",
)


@dataclass
class TreeNode:
    """Узел дерева проекта."""

    label: str
    kind: NodeKind
    path: str
    value_text: str = ""
    section: str = ""
    icon_letter: str = ""
    errors: int = 0
    warnings: int = 0
    children: list[TreeNode] = field(default_factory=list)
    parent: TreeNode | None = None
    depth: int = 0
    type_letter: str = ""
    status: str = ""
    details: str = ""
    excluded: bool = False
    territory_id: str = ""
    block: str = ""
    aliases: list[str] = field(default_factory=list)

    @property
    def expandable(self) -> bool:
        return bool(self.children)

    @property
    def badge(self) -> str:
        """Пометка проблем: ошибки и предупреждения в поддереве."""
        parts: list[str] = []
        if self.errors:
            parts.append(f"⚠{self.errors}")
        if self.warnings:
            parts.append(f"!{self.warnings}")
        return " ".join(parts)

    @property
    def status_text(self) -> str:
        """Статус сцены словами и значком; пустая строка, если статуса нет."""
        if not self.status:
            return ""
        title = STATUS_TITLES.get(self.status, self.status)
        return f"{STATUS_MARKS.get(self.status, '·')} {title}"


def _field_key(name: str, model: type[BaseModel]) -> str:
    """Имя поля в JSON: алиас, если он задан (``class`` вместо ``klass``)."""
    info = model.model_fields.get(name)
    alias = getattr(info, "alias", None) if info is not None else None
    return str(alias or name)


def _ident(item: Any, index: int) -> str:
    """Подпись элемента списка: его id, иначе тип, иначе номер."""
    if isinstance(item, BaseModel):
        for key in _ID_FIELDS:
            value = getattr(item, key, None)
            if value:
                return str(value)
        for key in ("type", "kind", "klass", "name"):
            value = getattr(item, key, None)
            if value:
                return f"#{index} {value}"
    return f"#{index}"


def _describe(value: Any) -> str:
    """Короткое текстовое представление значения для второй колонки."""
    if isinstance(value, BaseModel):
        return value.__class__.__name__
    if isinstance(value, (list, tuple)):
        return f"{len(value)} эл."
    if isinstance(value, bool):
        return "да" if value else "нет"
    if value is None:
        return "—"
    return str(value)


def _build(value: Any, *, label: str, path: str, kind: NodeKind, section: str) -> TreeNode:
    """Строит поддерево для значения любого типа."""
    node = TreeNode(label=label, kind=kind, path=path, section=section)
    if isinstance(value, BaseModel):
        model = type(value)
        for name in model.model_fields:
            key = _field_key(name, model)
            child_path = f"{path}.{key}" if path else key
            child_kind = NodeKind.ENTITY if key in ENTITY_FIELDS else NodeKind.FIELD
            node.children.append(
                _build(
                    getattr(value, name),
                    label=FIELD_TITLES.get(key, key),
                    path=child_path,
                    kind=child_kind,
                    section=section,
                )
            )
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            node.children.append(
                _build(
                    item,
                    label=_ident(item, index),
                    path=f"{path}.{index}",
                    kind=NodeKind.ENTITY,
                    section=section,
                )
            )
    else:
        node.value_text = _describe(value)
    return node


def _link(node: TreeNode, depth: int = 0) -> None:
    """Проставляет ссылки на родителей и глубину уровня."""
    node.depth = depth
    for child in node.children:
        child.parent = node
        _link(child, depth + 1)


def _territory_status(
    world: WorldSection,
    profile: ProfileSection,
    territory_id: str,
    definition: ImlDefinition | None = None,
) -> str:
    """Статус сцены территории; ``missing``, если сцены ещё нет."""
    scene = world.scene_for(territory_id)
    if scene is None:
        return "missing"
    return scene_status(scene, world, profile, definition)


def _territory_details(territory: TerritorySection) -> str:
    """Скрываемые атрибуты территории для подсказки и режима «Подробный»."""
    parts = [f"territory_id: {territory.territory_id}"]
    if territory.asset_type:
        parts.append(f"тип: {territory.asset_type}")
    if territory.source:
        parts.append(f"источник: {territory.source}")
    if territory.source_hash:
        parts.append(f"хэш источника: {territory.source_hash}")
    if territory.excluded_at is not None:
        parts.append(f"исключена: {territory.excluded_at:%Y-%m-%d %H:%M}")
    if territory.exclusion_reason:
        parts.append(f"причина: {territory.exclusion_reason}")
    return " · ".join(parts)


def _territory_node(
    territory: TerritorySection,
    index: int,
    world: WorldSection,
    profile: ProfileSection,
    definition: ImlDefinition | None = None,
) -> TreeNode:
    """Территория в «Профиле»: десять групп A–J вместо отдельных параметров."""
    path = f"profile.territories.{index}"
    status = _territory_status(world, profile, territory.territory_id, definition)
    label = f"{territory.territory_id} · {territory.display_name}"
    if territory.excluded:
        label = f"{label} (исключена)"
    node = TreeNode(
        label=label,
        kind=NodeKind.ENTITY,
        path=path,
        section="profile",
        value_text=f"{STATUS_MARKS.get(status, '·')} {STATUS_TITLES.get(status, status)}",
        status=status,
        excluded=territory.excluded,
        territory_id=territory.territory_id,
        details=_territory_details(territory),
    )
    for block, title in BLOCK_TITLES.items():
        group = TreeNode(
            label=title,
            kind=NodeKind.ENTITY,
            path=f"{path}.groups.{block}",
            section="profile",
            block=block,
            territory_id=territory.territory_id,
        )
        count = 0
        for position, parameter in enumerate(territory.parameters):
            block_of = (parameter.block or "").upper()
            if block_of == block:
                count += 1
                group.aliases.append(f"{path}.parameters.{position}")
            elif block_of not in BLOCK_TITLES:
                # Параметр без блока не теряется: его замечания висят
                # на территории, а в группах A–J ему места нет.
                node.aliases.append(f"{path}.parameters.{position}")
        group.value_text = str(count)
        group.details = f"параметров: {count}"
        node.children.append(group)
    return node


def _build_profile(
    section: ProfileSection,
    world: WorldSection,
    definitions: Mapping[str, ImlDefinition] | None = None,
) -> TreeNode:
    """Раздел «Профиль»: заказчик, признак NDA и территории с группами A–J."""
    node = TreeNode(label="Профиль", kind=NodeKind.GROUP, path="profile", section="profile")
    node.children.append(
        _build(
            section.customer,
            label="Заказчик",
            path="profile.customer",
            kind=NodeKind.ENTITY,
            section="profile",
        )
    )
    node.children.append(
        TreeNode(
            label="NDA",
            kind=NodeKind.FIELD,
            path="profile.nda",
            section="profile",
            value_text="да" if section.nda else "нет",
        )
    )
    territories = TreeNode(
        label="Территории",
        kind=NodeKind.ENTITY,
        path="profile.territories",
        section="profile",
        value_text=str(len(section.territories)),
        details=f"всего: {len(section.territories)}, в проекте: "
        f"{len(section.active_territories())}",
    )
    for index, territory in enumerate(section.territories):
        definition = definitions.get(territory.territory_id) if definitions else None
        territories.children.append(_territory_node(territory, index, world, section, definition))
    node.children.append(territories)
    return node


def _decorate_world(scene_node: TreeNode) -> None:
    """Ставит буквы категорий элементам сцены."""
    for child in scene_node.children:
        key = child.path.rsplit(".", 1)[-1]
        letter = WORLD_LETTERS.get(key)
        if letter is None:
            continue
        for item in child.children:
            item.type_letter = letter


def _build_world(
    world: WorldSection,
    profile: ProfileSection,
    definitions: Mapping[str, ImlDefinition] | None = None,
) -> TreeNode:
    """Раздел «Мир»: территории и элементы их сцен, без исключённых."""
    node = TreeNode(label="Мир", kind=NodeKind.GROUP, path="world", section="world")
    node.children.append(
        TreeNode(
            label="seed",
            kind=NodeKind.FIELD,
            path="world.seed",
            section="world",
            value_text=str(world.seed),
        )
    )
    excluded = {item.territory_id for item in profile.territories if item.excluded}
    names = {item.territory_id: item.display_name for item in profile.territories}
    scenes = TreeNode(
        label="Сцены",
        kind=NodeKind.ENTITY,
        path="world.scenes",
        section="world",
        value_text=str(sum(1 for scene in world.scenes if scene.territory_id not in excluded)),
    )
    for index, scene in enumerate(world.scenes):
        if scene.territory_id in excluded:
            continue
        built = _build(
            scene,
            label=scene.territory_id,
            path=f"world.scenes.{index}",
            kind=NodeKind.ENTITY,
            section="world",
        )
        built.label = f"{scene.territory_id} · {names.get(scene.territory_id, scene.territory_id)}"
        # Статус считается по хэшу раскладки, а не берётся из поля: правка
        # параметров профиля делает сцену устаревшей ещё до пересборки.
        definition = definitions.get(scene.territory_id) if definitions else None
        status = scene_status(scene, world, profile, definition)
        built.status = status
        built.value_text = built.status_text
        built.territory_id = scene.territory_id
        built.details = f"scene_id: {scene.scene_id} · статус: {status}"
        _decorate_world(built)
        scenes.children.append(built)
    node.children.append(scenes)
    return node


def build_tree(
    document: ProjectDocument,
    definitions: Mapping[str, ImlDefinition] | None = None,
) -> TreeNode:
    """Строит корень дерева: проект и шесть групп разделов."""
    root = TreeNode(label=document.name, kind=NodeKind.ROOT, path="", section="project")
    for name, title, letter in SECTION_FIELDS:
        if name == "profile":
            group = _build_profile(document.profile, document.world, definitions)
        elif name == "world":
            group = _build_world(document.world, document.profile, definitions)
        else:
            group = _build(
                getattr(document, name),
                label=title,
                path=name,
                kind=NodeKind.GROUP,
                section=name,
            )
        group.label = title
        group.icon_letter = letter
        root.children.append(group)
    _link(root)
    return root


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
        nodes = list(self.walk())
        for node in nodes:
            node.errors = 0
            node.warnings = 0
        for item in issues:
            target = self.node_for_path(item.path)
            if target is None:
                continue
            if item.severity is Severity.ERROR:
                target.errors += 1
            else:
                target.warnings += 1
        for node in reversed(nodes):
            if node.parent is not None:
                node.parent.errors += node.errors
                node.parent.warnings += node.warnings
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
        result: list[TreeNode] = []
        stack = [self._root]
        while stack:
            node = stack.pop()
            result.append(node)
            stack.extend(reversed(node.children))
        return result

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
