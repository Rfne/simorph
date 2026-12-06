"""Определение имитационной модели: словарь ключей «профиль → мир» (T18-01, T18-02).

Определение — это sidecar-документ рядом с проектом (TRD 16.10). Оно
описывает именованные ключи, правила соответствия, перечислимые
преобразования и ссылки на модели динамики, но не хранит геометрию:
раскладка остаётся экземпляром и строится заново из профиля.

Допустимы две формы, и обе описывает одна схема:

* файл ``<имя>.iml.json`` — ``schema_version``, ``iml_id`` и ``territories[]``
  (TRD 16.10.4);
* определение одной территории — то же плюс ``territory_id``, ``entries`` и
  ``rules`` на верхнем уровне (пример TRD 16.10.2). Файл приводится к первой
  форме при чтении, поэтому дальше код работает с одним видом документа.

Произвольный код в ``transform`` запрещён (NFR-SEC-01): операция — только
значение из :data:`TransformOp`, а ``params`` — данные, не выражение.
Записи всегда упорядочены по ``key``: сортировка и экспорт идут по ключу,
а не по порядку вставки, поэтому файл детерминирован.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from typing import Annotated, Any, Final, Literal, Self

from pydantic import Field, RootModel, StringConstraints, model_validator

from simorph.core.issues import Issue, IssueCode, Severity, issue
from simorph.core.models.base import EntityId, ParameterId, StrictModel
from simorph.core.models.profile import ParameterClass, ProfileSection, TerritorySection
from simorph.core.models.world import WorldSection
from simorph.core.world.layout import SceneCategory

__all__ = [
    "AUTO_NOTE",
    "IML_SCHEMA_VERSION",
    "KEY_PATTERN",
    "UNMATCHED_NOTE",
    "DynamicsModel",
    "DynamicsUpdate",
    "ImlDefinition",
    "ImlDocument",
    "ImlDynamics",
    "ImlEntry",
    "ImlKey",
    "ImlPayload",
    "ImlProfileLink",
    "ImlRule",
    "ImlRuleKind",
    "ImlTerritory",
    "ImlTransform",
    "ImlWorldLink",
    "TransformOp",
    "check_definition",
    "definition_of",
    "iml_id_for",
]

#: Версия формата определения: своя, не версия проекта.
IML_SCHEMA_VERSION: Final = "1.0"

#: Шаблон ключа: строчная латиница, цифры, ``_`` и ``.`` (TRD 16.10.2).
KEY_PATTERN: Final = r"^[a-z][a-z0-9_.]*$"

#: Примечание автоматически построенной записи.
AUTO_NOTE: Final = "автоматически"

#: Примечание записи, которая не попала в генерацию.
UNMATCHED_NOTE: Final = "не сопоставлено"

#: Ключ словаря.
ImlKey = Annotated[str, StringConstraints(pattern=KEY_PATTERN, min_length=1, max_length=128)]

#: Правило соответствия «элемент профиля → элемент мира».
ImlRuleKind = Literal["one_to_one", "one_to_many", "many_to_one", "derived", "manual"]

#: Перечислимые операции преобразования: произвольный код запрещён (NFR-SEC-01).
TransformOp = Literal["identity", "count", "range", "scale", "polygon", "asset_hint", "enum_map"]

#: Модели динамики, на которые ссылается словарь.
DynamicsModel = Literal["weather.wind", "lighting.sun", "conveyor.belt", "agent.motion"]

#: Момент обновления состояния динамики.
DynamicsUpdate = Literal["per_tick", "on_event"]

#: Идентификатор объекта сцены или шаблон с ``*`` (``zone-*``, ``Z-01``).
ImlObjectId = Annotated[
    str,
    StringConstraints(pattern=r"^[\w][\w.\-*]*$", min_length=1, max_length=64),
]


class ImlProfileLink(StrictModel):
    """Откуда берётся значение: параметр профиля и ключ проекции."""

    parameter_id: ParameterId | None = None
    projection: str | None = Field(default=None, max_length=64)
    klass: ParameterClass | None = Field(alias="class", default=None)


class ImlWorldLink(StrictModel):
    """Куда попадает значение: объект сцены, категория и ассет."""

    object_id: ImlObjectId | None = None
    category: SceneCategory | None = None
    asset: str | None = Field(default=None, max_length=64)


class ImlTransform(StrictModel):
    """Преобразование значения: операция из перечня и её параметры."""

    op: TransformOp
    params: dict[str, Any] = Field(default_factory=dict)


class ImlDynamics(StrictModel):
    """Ссылка на модель поведения и читаемые ею ключи состояния."""

    model: DynamicsModel
    state: list[str] = Field(default_factory=list)
    update: DynamicsUpdate = "per_tick"


class ImlEntry(StrictModel):
    """Одна запись словаря: именованный ключ и его соответствие."""

    key: ImlKey
    profile: ImlProfileLink = Field(default_factory=ImlProfileLink)
    world: ImlWorldLink = Field(default_factory=ImlWorldLink)
    rule: ImlRuleKind
    transform: ImlTransform | None = None
    dynamics: ImlDynamics | None = None
    editable: bool = True
    note: str | None = Field(default=None, max_length=500)

    @property
    def manual(self) -> bool:
        """Запись описывает ручное размещение, а не значение профиля."""
        return self.rule == "manual"

    @property
    def matched(self) -> bool:
        """Запись сопоставлена с параметром профиля."""
        return self.profile.parameter_id is not None and not self.manual


class ImlRule(StrictModel):
    """Формальное правило словаря: когда и что делать с записью."""

    id: EntityId
    when: str = Field(min_length=1, max_length=500)
    then: str = Field(min_length=1, max_length=500)
    order: str = Field(default="stable", max_length=32)


class ImlTerritory(StrictModel):
    """Определение одной территории: записи, правила и неизвестные поля."""

    territory_id: EntityId
    source_profile_hash: str | None = Field(default=None, max_length=128)
    entries: list[ImlEntry] = Field(default_factory=list)
    rules: list[ImlRule] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _sort_entries(self) -> Self:
        # Сортировка по ключу, а не по порядку вставки: файл и экспорт
        # детерминированы, а таблица окна не зависит от истории правок.
        self.entries.sort(key=lambda item: item.key)
        return self

    def entry(self, key: str) -> ImlEntry | None:
        """Запись по ключу или ``None``."""
        for item in self.entries:
            if item.key == key:
                return item
        return None

    @property
    def keys(self) -> list[str]:
        """Ключи территории в порядке документа (то есть по возрастанию)."""
        return [item.key for item in self.entries]

    @property
    def manual_count(self) -> int:
        """Сколько записей описывают ручное размещение."""
        return sum(1 for item in self.entries if item.manual)


class ImlDefinition(ImlTerritory):
    """Определение территории целиком — форма примера TRD 16.10.2."""

    schema_version: Literal["1.0"]
    iml_id: EntityId


class ImlDocument(StrictModel):
    """Файл ``<имя>.iml.json``: версия, идентификатор и территории."""

    schema_version: Literal["1.0"]
    iml_id: EntityId
    territories: list[ImlTerritory] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _sort_territories(self) -> Self:
        self.territories.sort(key=lambda item: item.territory_id)
        return self

    def territory(self, territory_id: str) -> ImlTerritory | None:
        """Определение территории или ``None``."""
        for item in self.territories:
            if item.territory_id == territory_id:
                return item
        return None

    def definition(self, territory_id: str) -> ImlDefinition | None:
        """Определение территории в форме отдельного документа."""
        territory = self.territory(territory_id)
        if territory is None:
            return None
        return definition_of(self, territory)

    def definition_or_first(self) -> ImlDefinition | None:
        """Определение первой территории: так работает окно без выбора."""
        if not self.territories:
            return None
        return definition_of(self, self.territories[0])

    @property
    def territory_ids(self) -> list[str]:
        """Территории документа в порядке возрастания."""
        return [item.territory_id for item in self.territories]


class ImlPayload(RootModel[ImlDefinition | ImlDocument]):
    """Обе допустимые формы файла: одна территория или несколько."""


def definition_of(document: ImlDocument, territory: ImlTerritory) -> ImlDefinition:
    """Собирает определение территории из документа."""
    return ImlDefinition(
        schema_version=document.schema_version,
        iml_id=document.iml_id,
        territory_id=territory.territory_id,
        source_profile_hash=territory.source_profile_hash,
        entries=list(territory.entries),
        rules=list(territory.rules),
        extra=dict(territory.extra),
    )


def iml_id_for(territory_id: str, source_profile_hash: str | None = None) -> str:
    """Детерминированный идентификатор определения.

    Хэш считается от территории и хэша профиля: та же территория при том же
    профиле получает тот же ``iml_id``, а правка профиля — новый.
    """
    seed = f"{territory_id}|{source_profile_hash or ''}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:4]
    return f"IML-{territory_id}-{digest}"


# --- проверка словаря (T18-02) --------------------------------------------


def _iter_strings(value: Any) -> Iterator[str]:
    """Все строки внутри параметров преобразования."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _iter_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _iter_strings(item)


def _territory_of(
    profile: ProfileSection | TerritorySection | None,
    territory_id: str,
) -> TerritorySection | None:
    """Территория профиля, к которой относится определение."""
    if profile is None:
        return None
    if isinstance(profile, TerritorySection):
        return profile
    return profile.territory(territory_id)


def _scene_object_ids(world: WorldSection, territory_id: str) -> set[str] | None:
    """Идентификаторы объектов сцены территории; ``None`` — сцены нет."""
    scene = world.scene_for(territory_id)
    if scene is None:
        return None
    ids = {"terrain"}
    ids.update(zone.id for zone in scene.zones)
    ids.update(building.id for building in scene.buildings)
    ids.update(item.id for item in scene.equipment)
    ids.update(tree.id for tree in scene.trees)
    ids.update(body.id for body in scene.water)
    return ids


def _check_duplicates(definition: ImlTerritory) -> list[Issue]:
    """Уникальность ключа в пределах территории."""
    issues: list[Issue] = []
    seen: set[str] = set()
    for entry in definition.entries:
        if entry.key in seen:
            issues.append(
                issue(
                    IssueCode.DUPLICATE_ID,
                    f"entries.{entry.key}.key",
                    f"ключ {entry.key!r} повторяется в территории {definition.territory_id!r}",
                )
            )
        seen.add(entry.key)
    return issues


def _check_profile_links(
    definition: ImlTerritory,
    profile: ProfileSection | TerritorySection | None,
) -> list[Issue]:
    """Ссылки на параметр и ключ проекции обязаны существовать."""
    if profile is None:
        return []
    territory = _territory_of(profile, definition.territory_id)
    if territory is None:
        return [
            issue(
                IssueCode.DANGLING_REFERENCE,
                f"territories.{definition.territory_id}",
                f"территории {definition.territory_id!r} нет в профиле",
            )
        ]

    parameters = {item.id: item for item in territory.parameters}
    issues: list[Issue] = []
    for entry in definition.entries:
        parameter_id = entry.profile.parameter_id
        if parameter_id is None:
            continue
        parameter = parameters.get(parameter_id)
        if parameter is None:
            issues.append(
                issue(
                    IssueCode.DANGLING_REFERENCE,
                    f"entries.{entry.key}.profile.parameter_id",
                    f"ключ {entry.key!r}: параметра {parameter_id!r} нет в территории"
                    f" {definition.territory_id!r}",
                )
            )
            continue
        projection = entry.profile.projection
        if projection is not None and projection not in parameter.projection:
            issues.append(
                issue(
                    IssueCode.DANGLING_REFERENCE,
                    f"entries.{entry.key}.profile.projection",
                    f"ключ {entry.key!r}: проекции {projection!r} нет у параметра {parameter_id!r}",
                )
            )
    return issues


def _check_world_links(
    definition: ImlTerritory,
    world: WorldSection | None,
) -> list[Issue]:
    """Ссылки на объект сцены: существующий идентификатор или шаблон с ``*``."""
    if world is None:
        return []
    object_ids = _scene_object_ids(world, definition.territory_id)
    if object_ids is None:
        return [
            issue(
                IssueCode.DANGLING_REFERENCE,
                f"territories.{definition.territory_id}",
                f"в разделе 'world' нет сцены территории {definition.territory_id!r}",
                severity=Severity.WARNING,
            )
        ]

    issues: list[Issue] = []
    for entry in definition.entries:
        # Ключи среды и поведения (category = null) геометрии не имеют:
        # их object_id — имя модели, а не объект раскладки.
        if entry.world.category is None:
            continue
        object_id = entry.world.object_id
        if object_id is None or "*" in object_id or object_id in object_ids:
            continue
        issues.append(
            issue(
                IssueCode.DANGLING_REFERENCE,
                f"entries.{entry.key}.world.object_id",
                f"ключ {entry.key!r}: объекта {object_id!r} нет в сцене территории"
                f" {definition.territory_id!r}",
            )
        )
    return issues


def _derived_graph(definition: ImlTerritory) -> dict[str, set[str]]:
    """Граф зависимостей ``derived``-записей по параметрам преобразования.

    Зависимостью считается строка в ``transform.params``, совпадающая
    с ключом другой ``derived``-записи: выражения запрещены, поэтому
    ссылка на ключ — единственный способ выразить зависимость.
    """
    derived = {entry.key: entry for entry in definition.entries if entry.rule == "derived"}
    graph: dict[str, set[str]] = {key: set() for key in derived}
    for key, entry in derived.items():
        if entry.transform is None:
            continue
        for value in _iter_strings(entry.transform.params):
            if value in derived:
                graph[key].add(value)
    return graph


def _cycle_members(graph: dict[str, set[str]]) -> list[str]:
    """Ключи, которые действительно лежат на цикле (поиск обратных рёбер)."""
    white, gray, black = 0, 1, 2
    color = dict.fromkeys(graph, white)
    on_cycle: set[str] = set()
    for start in sorted(graph):
        if color[start] != white:
            continue
        color[start] = gray
        path = [start]
        stack: list[tuple[str, Iterator[str]]] = [(start, iter(sorted(graph[start])))]
        while stack:
            node, children = stack[-1]
            advanced = False
            for child in children:
                if color[child] == gray:
                    on_cycle.update(path[path.index(child) :])
                elif color[child] == white:
                    color[child] = gray
                    path.append(child)
                    stack.append((child, iter(sorted(graph[child]))))
                    advanced = True
                    break
            if not advanced:
                color[node] = black
                stack.pop()
                path.pop()
    return sorted(on_cycle)


def _check_cycles(definition: ImlTerritory) -> list[Issue]:
    """Граф ``derived``-записей не должен содержать циклов."""
    graph = _derived_graph(definition)
    return [
        issue(
            IssueCode.INVALID_GRAPH,
            f"entries.{key}.transform",
            f"ключ {key!r}: цикл в графе derived-записей",
        )
        for key in _cycle_members(graph)
    ]


def check_definition(
    definition: ImlDefinition | ImlTerritory,
    *,
    profile: ProfileSection | TerritorySection | None = None,
    world: WorldSection | None = None,
) -> list[Issue]:
    """Проверяет словарь территории: ключи, ссылки и циклы (T18-02).

    Args:
        definition: определение территории (или документ одной территории).
        profile: профиль проекта или территория — для проверки
            ``profile.parameter_id`` и ``profile.projection``.
        world: раздел ``world`` — для проверки ``world.object_id``.

    Returns:
        Замечания в порядке «ключи → ссылки на профиль → ссылки на мир →
        циклы». Каждое указывает ключ записи и поле, поэтому окно
        подсвечивает конкретную ячейку.
    """
    return [
        *_check_duplicates(definition),
        *_check_profile_links(definition, profile),
        *_check_world_links(definition, world),
        *_check_cycles(definition),
    ]
