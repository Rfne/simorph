"""Актуальность 3D-модели территории (T13-06, FR-WLD-17).

Статус сцены вычисляется по хэшу раскладки, а не по времени правки файла:

- ``missing`` — раскладка ещё не сохранялась;
- ``actual`` — сохранённый хэш совпадает с раскладкой из текущих параметров;
- ``stale`` — параметры или мир изменились после сборки.

Хэш считается чистой функцией раскладки, поэтому проверка не требует
PyBullet и работает в CLI и тестах.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from simorph.core.models.profile import ProfileSection, TerritorySection
from simorph.core.models.world import (
    SceneStatus,
    Terrain,
    WorldScene,
    WorldSection,
)
from simorph.core.world.layout import build_layout, layout_hash

if TYPE_CHECKING:
    from simorph.core.iml.model import ImlDefinition, ImlTerritory

__all__ = [
    "DEFAULT_TERRAIN_SIZE",
    "active_scenes",
    "ensure_scenes",
    "expected_scene_hash",
    "mark_scene_built",
    "mark_scene_stale",
    "next_scene_id",
    "scene_status",
]

#: Размер участка сцены, созданной для территории без шаблона.
DEFAULT_TERRAIN_SIZE: tuple[float, float] = (2000.0, 2000.0)


def expected_scene_hash(
    world: WorldSection,
    profile: ProfileSection | TerritorySection | None,
    territory_id: str,
    definition: ImlDefinition | ImlTerritory | None = None,
) -> str:
    """Хэш раскладки, которую дали бы текущие параметры территории.

    Если задан словарь ИМ, хэш считается по раскладке через него: иначе
    сцена, перестроенная по словарю, навсегда осталась бы ``stale``.
    """
    if definition is None:
        layout = build_layout(world, profile, territory_id=territory_id)
    else:
        from simorph.core.iml.mapping import build_layout_with_iml

        layout = build_layout_with_iml(world, profile, definition, territory_id=territory_id)
    return layout_hash(layout)


def scene_status(
    scene: WorldScene,
    world: WorldSection,
    profile: ProfileSection | TerritorySection | None,
    definition: ImlDefinition | ImlTerritory | None = None,
) -> SceneStatus:
    """Статус сцены по сохранённому и ожидаемому хэшу раскладки."""
    if not scene.layout_hash:
        return "missing"
    expected = expected_scene_hash(world, profile, scene.territory_id, definition)
    return "actual" if scene.layout_hash == expected else "stale"


def mark_scene_built(
    scene: WorldScene,
    world: WorldSection,
    profile: ProfileSection | TerritorySection | None,
    definition: ImlDefinition | ImlTerritory | None = None,
) -> str:
    """Фиксирует раскладку как актуальную и возвращает её хэш."""
    digest = expected_scene_hash(world, profile, scene.territory_id, definition)
    scene.layout_hash = digest
    scene.status = "actual"
    return digest


def mark_scene_stale(scene: WorldScene) -> None:
    """Помечает сцену устаревшей: профиль или мир изменились после сборки."""
    scene.status = "stale"


def active_scenes(
    world: WorldSection,
    profile: ProfileSection,
) -> list[WorldScene]:
    """Сцены неисключённых территорий в порядке мира (TRD 16.3.3).

    Исключённая территория остаётся в профиле и в мире, но её сцена не
    участвует в сборке, датасете, отчётах и пакете: это единственная точка,
    через которую потребители получают список сцен.
    """
    excluded = {item.territory_id for item in profile.territories if item.excluded}
    return [scene for scene in world.scenes if scene.territory_id not in excluded]


def next_scene_id(world: WorldSection) -> str:
    """Свободный идентификатор сцены вида ``S-01``."""
    used = {scene.scene_id for scene in world.scenes}
    number = 1
    while f"S-{number:02d}" in used:
        number += 1
    return f"S-{number:02d}"


def ensure_scenes(world: WorldSection, profile: ProfileSection) -> WorldSection:
    """Добавляет сцены территориям, у которых их ещё нет.

    Слияние добавляет территории в конец профиля, а мир хранит сцену на
    территорию. Новая сцена копирует рельеф, свет и погоду первой сцены и
    получает статус ``missing``: раскладку для неё ещё никто не строил.
    """
    existing = {scene.territory_id for scene in world.scenes}
    missing = [item for item in profile.territories if item.territory_id not in existing]
    if not missing:
        return world

    template = world.scenes[0] if world.scenes else None
    scenes = list(world.scenes)
    for territory in missing:
        if template is None:
            scene = WorldScene(
                scene_id=next_scene_id(world.model_copy(update={"scenes": scenes})),
                territory_id=territory.territory_id,
                status="missing",
                terrain=Terrain(size_m=DEFAULT_TERRAIN_SIZE),
            )
        else:
            scene = template.model_copy(
                update={
                    "scene_id": next_scene_id(world.model_copy(update={"scenes": scenes})),
                    "territory_id": territory.territory_id,
                    "status": "missing",
                    "layout_hash": None,
                    "zones": [],
                    "buildings": [],
                    "equipment": [],
                    "trees": [],
                    "water": [],
                }
            )
        scenes.append(scene)
    return world.model_copy(update={"scenes": scenes})
