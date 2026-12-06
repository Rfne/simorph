"""Мир и 3D-сцена (этап 4).

Пакет не зависит от Qt: раскладку, свет, погоду и рендер использует и
интерфейс, и CLI. PyBullet импортируется лениво, только в рендере, поэтому
чтение проекта и проверка раскладки работают и без графической библиотеки.
"""

from __future__ import annotations

from simorph.core.world.bounds import SceneBounds, layout_bounds, object_corners
from simorph.core.world.camera import (
    FIT_MARGIN,
    MIN_FIT_DISTANCE,
    CameraPose,
    CameraSpec,
    OrbitCamera,
    fit_camera,
    fit_distance,
    stereo_offset,
)
from simorph.core.world.ground_truth import (
    DEPTH_TOLERANCE,
    GroundTruth,
    bbox_corners,
    project_point,
    surface_depth,
)
from simorph.core.world.layout import (
    MAX_OBJECTS,
    SceneLayout,
    SceneObject,
    build_layout,
    generation_values,
    layout_hash,
)
from simorph.core.world.lighting import (
    SunState,
    lighting_for_hour,
    phase_title,
    sun_state,
)
from simorph.core.world.primitives import (
    ASSET_IDS,
    BUILTIN_ASSETS,
    AssetSpec,
    resolve_asset,
)
from simorph.core.world.renderer import BulletRenderer, Frame, RenderError
from simorph.core.world.scene import Scene, SceneStats, SceneStatus
from simorph.core.world.snapshot import png_bytes, save_snapshot, write_png
from simorph.core.world.status import (
    DEFAULT_TERRAIN_SIZE,
    active_scenes,
    ensure_scenes,
    expected_scene_hash,
    mark_scene_built,
    mark_scene_stale,
    next_scene_id,
    scene_status,
)
from simorph.core.world.weather import (
    Precipitation,
    WeatherState,
    weather_state,
)

__all__ = [
    "ASSET_IDS",
    "BUILTIN_ASSETS",
    "DEFAULT_TERRAIN_SIZE",
    "DEPTH_TOLERANCE",
    "FIT_MARGIN",
    "MAX_OBJECTS",
    "MIN_FIT_DISTANCE",
    "AssetSpec",
    "BulletRenderer",
    "CameraPose",
    "CameraSpec",
    "Frame",
    "GroundTruth",
    "OrbitCamera",
    "Precipitation",
    "RenderError",
    "Scene",
    "SceneBounds",
    "SceneLayout",
    "SceneObject",
    "SceneStats",
    "SceneStatus",
    "SunState",
    "WeatherState",
    "active_scenes",
    "bbox_corners",
    "build_layout",
    "ensure_scenes",
    "expected_scene_hash",
    "fit_camera",
    "fit_distance",
    "generation_values",
    "layout_bounds",
    "layout_hash",
    "lighting_for_hour",
    "mark_scene_built",
    "mark_scene_stale",
    "next_scene_id",
    "object_corners",
    "phase_title",
    "png_bytes",
    "project_point",
    "resolve_asset",
    "save_snapshot",
    "scene_status",
    "stereo_offset",
    "sun_state",
    "surface_depth",
    "weather_state",
    "write_png",
]
