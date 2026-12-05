"""Актуальность 3D-модели территории (T13-06, FR-WLD-17).

Статус сцены вычисляется по хэшу раскладки, а не по времени правки файла:

- ``missing`` — раскладка ещё не сохранялась;
- ``actual`` — сохранённый хэш совпадает с раскладкой из текущих параметров;
- ``stale`` — параметры или мир изменились после сборки.

Хэш считается чистой функцией раскладки, поэтому проверка не требует
PyBullet и работает в CLI и тестах.
"""

from __future__ import annotations

from simorph.core.models.profile import ProfileSection, TerritorySection
from simorph.core.models.world import SceneStatus, WorldScene, WorldSection
from simorph.core.world.layout import build_layout, layout_hash

__all__ = ["expected_scene_hash", "mark_scene_built", "scene_status"]


def expected_scene_hash(
    world: WorldSection,
    profile: ProfileSection | TerritorySection | None,
    territory_id: str,
) -> str:
    """Хэш раскладки, которую дали бы текущие параметры территории."""
    layout = build_layout(world, profile, territory_id=territory_id)
    return layout_hash(layout)


def scene_status(
    scene: WorldScene,
    world: WorldSection,
    profile: ProfileSection | TerritorySection | None,
) -> SceneStatus:
    """Статус сцены по сохранённому и ожидаемому хэшу раскладки."""
    if not scene.layout_hash:
        return "missing"
    expected = expected_scene_hash(world, profile, scene.territory_id)
    return "actual" if scene.layout_hash == expected else "stale"


def mark_scene_built(
    scene: WorldScene,
    world: WorldSection,
    profile: ProfileSection | TerritorySection | None,
) -> str:
    """Фиксирует раскладку как актуальную и возвращает её хэш."""
    digest = expected_scene_hash(world, profile, scene.territory_id)
    scene.layout_hash = digest
    scene.status = "actual"
    return digest
