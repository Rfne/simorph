"""Раздел ``world``: список сцен по территориям (TRD 5.3, 16.5).

Мир хранит общий идентификатор и seed, а геометрия лежит в сценах. Каждая
сцена привязана к территории профиля (``territory_id``) и хранит статус
актуальности: ``missing`` — не построена, ``actual`` — соответствует
параметрам, ``stale`` — параметры изменились после сборки.

Поля одной сцены (рельеф, зоны, здания, оборудование, деревья, вода,
освещение, ветер) сохранены без изменений. Свойства раздела возвращают
поля первой сцены: так работают миссии и предпросмотр, которым нужна
одна сцена, а не список.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from simorph.core.models.base import (
    EntityId,
    NonNegative,
    Positive,
    SectionModel,
    StrictModel,
    Unit,
    Vec2,
    Vec3,
)

#: Тип зоны сцены.
ZoneKind = Literal["tech", "road", "water", "green", "building", "other"]

#: Модель порывов ветра.
GustModel = Literal["none", "dryden"]

#: Состояние 3D-модели территории (TRD 16.2).
SceneStatus = Literal["actual", "stale", "missing"]

#: Полигон: не меньше трёх вершин.
Polygon = Annotated[list[Vec2], Field(min_length=3)]


class Terrain(StrictModel):
    """Рельеф участка."""

    size_m: Vec2
    elevation_m: Vec2 = (0.0, 0.0)
    mesh: str | None = Field(default=None, max_length=512)


class Zone(StrictModel):
    """Технологическая зона сцены."""

    id: EntityId
    polygon: Polygon
    kind: ZoneKind = "other"


class Building(StrictModel):
    """Здание внутри зоны."""

    id: EntityId
    zone: EntityId
    footprint: Vec2
    floors: int = Field(ge=1, le=200)
    height_m: Positive | None = None


class Equipment(StrictModel):
    """Единица оборудования."""

    id: EntityId
    klass: Annotated[str, StringConstraints(min_length=1, max_length=64)] = Field(
        alias="class", default="generic"
    )
    pose: Vec3
    height_m: Positive


class Tree(StrictModel):
    """Дерево."""

    id: EntityId
    pose: Vec3
    height_m: Positive


class WaterBody(StrictModel):
    """Водоём."""

    id: EntityId
    polygon: Polygon


class Lighting(StrictModel):
    """Освещение сцены."""

    sun_azimuth_deg: float = Field(default=135.0, ge=0.0, lt=360.0)
    sun_elevation_deg: float = Field(default=40.0, ge=-90.0, le=90.0)
    cloudiness: Unit = 0.0


class Wind(StrictModel):
    """Ветер."""

    speed_mps: NonNegative = 0.0
    direction_deg: float = Field(default=0.0, ge=0.0, lt=360.0)
    gust_model: GustModel = "none"


class WorldScene(StrictModel):
    """Одна 3D-сцена, привязанная к территории профиля."""

    scene_id: EntityId
    territory_id: EntityId
    status: SceneStatus = "missing"
    layout_hash: str | None = Field(default=None, max_length=128)
    terrain: Terrain
    zones: list[Zone] = Field(default_factory=list)
    buildings: list[Building] = Field(default_factory=list)
    equipment: list[Equipment] = Field(default_factory=list)
    trees: list[Tree] = Field(default_factory=list)
    water: list[WaterBody] = Field(default_factory=list)
    lighting: Lighting = Field(default_factory=Lighting)
    wind: Wind = Field(default_factory=Wind)


class WorldSection(SectionModel):
    """Мир: общий seed и сцены по территориям (TRD 5.3, 16.5)."""

    world_id: EntityId
    seed: int = Field(ge=0, le=2**32 - 1)
    scenes: list[WorldScene] = Field(default_factory=list)

    def scene_for(self, territory_id: str) -> WorldScene | None:
        """Сцена территории или ``None``."""
        for item in self.scenes:
            if item.territory_id == territory_id:
                return item
        return None

    @property
    def scene(self) -> WorldScene:
        """Первая сцена: мир без сцен считается ошибкой сборки."""
        if not self.scenes:
            raise ValueError("в разделе 'world' нет ни одной сцены")
        return self.scenes[0]

    @property
    def terrain(self) -> Terrain:
        return self.scene.terrain

    @property
    def zones(self) -> list[Zone]:
        return self.scene.zones

    @property
    def buildings(self) -> list[Building]:
        return self.scene.buildings

    @property
    def equipment(self) -> list[Equipment]:
        return self.scene.equipment

    @property
    def trees(self) -> list[Tree]:
        return self.scene.trees

    @property
    def water(self) -> list[WaterBody]:
        return self.scene.water

    @property
    def lighting(self) -> Lighting:
        return self.scene.lighting

    @property
    def wind(self) -> Wind:
        return self.scene.wind
