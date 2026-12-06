"""Габариты сцены: параллелепипед и описанная сфера (T17-02, TRD 16.8).

Камера вписывается в габариты раскладки, а не в константу: иначе дальние
углы участка и подложка рельефа выходят за дальнюю плоскость и пропадают
из кадра. Габариты считаются по тем же объектам, которые попадают
в PyBullet, поэтому проверка вписывания не требует рендера и работает
в тестах без дисплея.

Описанная сфера строится по диагонали параллелепипеда: её радиус `R`
гарантированно покрывает все объекты, включая крайние, поэтому камера,
отодвинутая на `R / sin(fov/2)`, видит сцену целиком при любом повороте.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from simorph.core.world.layout import SceneLayout, SceneObject

__all__ = ["SceneBounds", "layout_bounds", "object_corners"]

Vec3 = tuple[float, float, float]


@dataclass(frozen=True, slots=True)
class SceneBounds:
    """Ограничивающий параллелепипед сцены и его описанная сфера."""

    min_corner: Vec3
    max_corner: Vec3

    @property
    def center(self) -> Vec3:
        """Центр параллелепипеда — цель камеры по умолчанию."""
        return (
            (self.min_corner[0] + self.max_corner[0]) / 2.0,
            (self.min_corner[1] + self.max_corner[1]) / 2.0,
            (self.min_corner[2] + self.max_corner[2]) / 2.0,
        )

    @property
    def size(self) -> Vec3:
        """Габариты по осям."""
        return (
            self.max_corner[0] - self.min_corner[0],
            self.max_corner[1] - self.min_corner[1],
            self.max_corner[2] - self.min_corner[2],
        )

    @property
    def diagonal(self) -> float:
        """Диагональ параллелепипеда: её не должна резать дальняя плоскость."""
        return math.dist(self.min_corner, self.max_corner)

    @property
    def radius(self) -> float:
        """Радиус описанной сферы: половина диагонали."""
        return self.diagonal / 2.0

    @property
    def empty(self) -> bool:
        return self.diagonal <= 0.0

    def same_shape(self, other: SceneBounds, *, tolerance: float = 1e-3) -> bool:
        """Совпадают ли габариты: нужно, чтобы не сбрасывать камеру зря."""
        scale = max(self.radius, 1.0)
        return (
            math.dist(self.center, other.center) <= tolerance * scale
            and abs(self.radius - other.radius) <= tolerance * scale
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "min": [round(value, 3) for value in self.min_corner],
            "max": [round(value, 3) for value in self.max_corner],
            "center": [round(value, 3) for value in self.center],
            "size": [round(value, 3) for value in self.size],
            "radius": round(self.radius, 3),
            "diagonal": round(self.diagonal, 3),
        }


def object_corners(item: SceneObject) -> list[Vec3]:
    """Восемь углов габаритного параллелепипеда объекта."""
    half_x = item.size[0] / 2.0
    half_y = item.size[1] / 2.0
    half_z = item.size[2] / 2.0
    center_x, center_y, center_z = item.pose
    return [
        (center_x + sign_x * half_x, center_y + sign_y * half_y, center_z + sign_z * half_z)
        for sign_x in (-1.0, 1.0)
        for sign_y in (-1.0, 1.0)
        for sign_z in (-1.0, 1.0)
    ]


def layout_bounds(layout: SceneLayout) -> SceneBounds:
    """Габариты всех объектов раскладки, включая подложку рельефа."""
    if not layout.objects:
        return SceneBounds((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    low = [math.inf, math.inf, math.inf]
    high = [-math.inf, -math.inf, -math.inf]
    for item in layout.objects:
        for point in object_corners(item):
            for axis in range(3):
                low[axis] = min(low[axis], point[axis])
                high[axis] = max(high[axis], point[axis])
    return SceneBounds(
        (low[0], low[1], low[2]),
        (high[0], high[1], high[2]),
    )
