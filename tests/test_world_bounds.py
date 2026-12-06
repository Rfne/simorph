"""Тесты габаритов сцены и вписывания камеры (T17-02…T17-07, G17-01…G17-06).

Проверки идут от геометрии раскладки, а не от пикселей кадра: описанная
сфера и проекция углов объектов считаются без PyBullet, поэтому тесты
работают в CI без дисплея. Кадр нужен только там, где проверяется
видимость подложки рельефа.
"""

from __future__ import annotations

import math

import pytest

from simorph.core.models.project import ProjectDocument
from simorph.core.models.world import Terrain
from simorph.core.world import (
    CameraSpec,
    OrbitCamera,
    Scene,
    SceneBounds,
    SceneLayout,
    SceneObject,
    bbox_corners,
    fit_camera,
    fit_distance,
    layout_bounds,
    layout_hash,
    mark_scene_built,
    object_corners,
    project_point,
    scene_status,
)
from simorph.core.world.camera import FIT_MARGIN, MIN_FIT_DISTANCE

#: Размер участка из демо-проекта: им проверяется видимость сцены целиком.
BIG_TERRAIN = (2000.0, 2000.0)


def _box(
    identifier: str,
    pose: tuple[float, float, float],
    size: tuple[float, float, float],
    *,
    category: str = "building",
) -> SceneObject:
    return SceneObject(identifier, category, "box", pose, size, (0.6, 0.6, 0.6, 1.0))


def _layout(*objects: SceneObject) -> SceneLayout:
    return SceneLayout(seed=1, objects=list(objects))


def _terrain(size_m: tuple[float, float] = BIG_TERRAIN) -> SceneObject:
    return _box(
        "terrain",
        (0.0, 0.0, -0.5),
        (size_m[0], size_m[1], 1.0),
        category="terrain",
    )


def _two_territory_document(document: ProjectDocument) -> ProjectDocument:
    """Проект с двумя территориями и участками разного размера (G17-01)."""
    first = document.profile.territories[0]
    territories = [
        first.model_copy(update={"territory_id": "T-01", "display_name": "Поле"}),
        first.model_copy(update={"territory_id": "T-02", "display_name": "Ферма"}),
    ]
    scene = document.world.scenes[0]
    scenes = [
        scene.model_copy(
            update={
                "scene_id": "S-01",
                "territory_id": "T-01",
                "terrain": Terrain(size_m=BIG_TERRAIN, elevation_m=(0.0, 12.0)),
            }
        ),
        scene.model_copy(
            update={
                "scene_id": "S-02",
                "territory_id": "T-02",
                "terrain": Terrain(size_m=(600.0, 400.0), elevation_m=(0.0, 5.0)),
            }
        ),
    ]
    return document.model_copy(
        update={
            "profile": document.profile.model_copy(update={"territories": territories}),
            "world": document.world.model_copy(update={"scenes": scenes}),
        }
    )


def _outside(
    scene: Scene,
    camera: OrbitCamera,
    spec: CameraSpec,
) -> list[str]:
    """Объекты, угол которых вышел из кадра или за дальнюю плоскость."""
    pose = camera.pose()
    outside: list[str] = []
    for item in scene.layout.objects:
        for corner in bbox_corners(item):
            point = project_point(corner, pose, spec)
            if point is None:
                outside.append(item.id)
                break
            u, v, depth = point
            inside = 0.0 <= u <= spec.width and 0.0 <= v <= spec.height
            if not inside or depth > spec.far:
                outside.append(item.id)
                break
    return outside


# --- T17-02: габариты сцены ----------------------------------------------


@pytest.mark.unit
def test_bounds_cover_all_objects_and_terrain() -> None:
    layout = _layout(
        _terrain(),
        _box("B-1", (0.0, 0.0, 5.0), (10.0, 10.0, 10.0)),
        _box("B-2", (950.0, -940.0, 3.0), (20.0, 20.0, 6.0)),
    )

    bounds = layout_bounds(layout)

    assert bounds.min_corner[0] == pytest.approx(-1000.0)
    assert bounds.max_corner[0] == pytest.approx(1000.0)
    assert bounds.max_corner[2] == pytest.approx(10.0)
    assert bounds.radius == pytest.approx(bounds.diagonal / 2.0)
    for item in layout.objects:
        for corner in object_corners(item):
            assert all(
                bounds.min_corner[axis] <= corner[axis] <= bounds.max_corner[axis]
                for axis in range(3)
            )


@pytest.mark.unit
def test_empty_layout_bounds_are_empty() -> None:
    bounds = layout_bounds(_layout())

    assert bounds.empty is True
    assert bounds.radius == pytest.approx(0.0)
    assert bounds.center == (0.0, 0.0, 0.0)


@pytest.mark.unit
def test_bounds_center_and_size() -> None:
    bounds = SceneBounds((-10.0, -20.0, 0.0), (10.0, 20.0, 4.0))

    assert bounds.center == pytest.approx((0.0, 0.0, 2.0))
    assert bounds.size == pytest.approx((20.0, 40.0, 4.0))
    assert bounds.diagonal == pytest.approx(math.sqrt(400.0 + 1600.0 + 16.0))
    assert bounds.to_dict()["radius"] == pytest.approx(bounds.radius, abs=1e-3)


@pytest.mark.unit
def test_same_shape_ignores_small_drift() -> None:
    first = SceneBounds((-100.0, -100.0, 0.0), (100.0, 100.0, 10.0))
    drifted = SceneBounds((-100.1, -100.0, 0.0), (100.0, 100.0, 10.0))
    bigger = SceneBounds((-200.0, -200.0, 0.0), (200.0, 200.0, 10.0))

    assert first.same_shape(first) is True
    assert first.same_shape(drifted) is True
    assert first.same_shape(bigger) is False


@pytest.mark.unit
def test_object_corners_span_size() -> None:
    corners = object_corners(_box("B-1", (5.0, 0.0, 2.0), (4.0, 2.0, 8.0)))

    assert len(corners) == 8
    assert min(point[0] for point in corners) == pytest.approx(3.0)
    assert max(point[1] for point in corners) == pytest.approx(1.0)
    assert max(point[2] for point in corners) == pytest.approx(6.0)


# --- T17-03: дистанция, near и far --------------------------------------


@pytest.mark.unit
def test_fit_distance_follows_formula() -> None:
    expected = 1000.0 / math.sin(math.radians(30.0)) * FIT_MARGIN

    assert fit_distance(1000.0, 60.0) == pytest.approx(expected)
    assert fit_distance(1000.0, 60.0, margin=1.0) == pytest.approx(2000.0)
    assert fit_distance(1.0, 60.0) == pytest.approx(MIN_FIT_DISTANCE)


@pytest.mark.unit
def test_fit_camera_centers_and_covers_radius() -> None:
    bounds = SceneBounds((-1000.0, -1000.0, 0.0), (1000.0, 1000.0, 20.0))

    camera = fit_camera(bounds)

    assert camera.target == pytest.approx(bounds.center)
    assert camera.radius == pytest.approx(bounds.radius)
    assert camera.distance == pytest.approx(fit_distance(bounds.radius, camera.fov_deg))
    assert camera.distance > bounds.radius


@pytest.mark.unit
def test_spec_near_and_far_follow_radius() -> None:
    bounds = SceneBounds((-1000.0, -1000.0, 0.0), (1000.0, 1000.0, 20.0))
    camera = fit_camera(bounds)

    spec = camera.spec(640, 480)

    assert spec.far == pytest.approx(camera.distance + 3.0 * bounds.radius)
    assert spec.far >= bounds.diagonal
    assert spec.near == pytest.approx(max(0.05, bounds.radius / 10000.0))
    assert spec.near < camera.distance


@pytest.mark.unit
def test_spec_without_radius_keeps_sensor_defaults() -> None:
    spec = OrbitCamera().spec(320, 240)

    assert spec.near == pytest.approx(0.1)
    assert spec.far == pytest.approx(1000.0)


@pytest.mark.integration
def test_big_scene_is_fully_visible(project_document: ProjectDocument) -> None:
    document = _two_territory_document(project_document)
    with Scene(document.world, document.profile, territory_id="T-01") as scene:
        scene.build()
        camera = fit_camera(scene.bounds)
        spec = camera.spec(640, 480)

        assert scene.bounds.diagonal >= math.dist((0.0, 0.0), BIG_TERRAIN)
        assert _outside(scene, camera, spec) == []


@pytest.mark.integration
def test_terrain_is_visible_in_frame(project_document: ProjectDocument) -> None:
    document = _two_territory_document(project_document)
    with Scene(document.world, document.profile, territory_id="T-01") as scene:
        stats = scene.build()
        camera = fit_camera(scene.bounds)
        spec = camera.spec(320, 240)
        truth = scene.ground_truth(camera.pose(), spec)

    assert stats.status == "ready"
    assert "terrain" in truth.visible_labels()


# --- T17-04: предел зума, resize и соотношение сторон -------------------


@pytest.mark.unit
def test_max_distance_at_least_four_radii() -> None:
    bounds = SceneBounds((-1000.0, -1000.0, 0.0), (1000.0, 1000.0, 20.0))
    camera = fit_camera(bounds)

    assert camera.max_distance >= 4.0 * bounds.radius
    assert camera.max_distance >= 2.0 * camera.distance

    camera.zoom(1e9)
    assert camera.distance == pytest.approx(camera.max_distance)


@pytest.mark.integration
def test_zoom_out_keeps_objects_in_frame(project_document: ProjectDocument) -> None:
    document = _two_territory_document(project_document)
    with Scene(document.world, document.profile, territory_id="T-01") as scene:
        scene.build()
        camera = fit_camera(scene.bounds)

        camera.zoom(1e9)

        spec = camera.spec(640, 480)
        assert _outside(scene, camera, spec) == []
        assert spec.far >= scene.bounds.diagonal


@pytest.mark.unit
def test_vertical_fov_grows_for_portrait() -> None:
    camera = OrbitCamera(fov_deg=60.0)

    assert camera.vertical_fov(4.0 / 3.0) == pytest.approx(60.0)
    portrait = camera.vertical_fov(0.5)
    assert portrait > 60.0
    horizontal = math.degrees(2.0 * math.atan(math.tan(math.radians(portrait) / 2.0) * 0.5))
    assert horizontal == pytest.approx(60.0)


@pytest.mark.integration
def test_portrait_frame_keeps_objects_inside(project_document: ProjectDocument) -> None:
    document = _two_territory_document(project_document)
    with Scene(document.world, document.profile, territory_id="T-01") as scene:
        scene.build()
        camera = fit_camera(scene.bounds)

        spec = camera.spec(480, 960)

        assert spec.fov_deg > camera.fov_deg
        assert _outside(scene, camera, spec) == []


@pytest.mark.unit
def test_orbit_keeps_far_plane_and_fit_restores_framing() -> None:
    bounds = SceneBounds((-1000.0, -1000.0, 0.0), (1000.0, 1000.0, 20.0))
    camera = fit_camera(bounds)
    far = camera.spec(640, 480).far

    camera.orbit(70.0, 20.0)
    camera.pan(300.0, 200.0)

    assert camera.spec(640, 480).far == pytest.approx(far)

    camera.fit(bounds)
    assert camera.target == pytest.approx(bounds.center)
    assert camera.distance == pytest.approx(fit_distance(bounds.radius, camera.fov_deg))


# --- T17-01: сцена по территории ----------------------------------------


@pytest.mark.integration
def test_two_territories_have_different_scenes(project_document: ProjectDocument) -> None:
    document = _two_territory_document(project_document)
    with (
        Scene(document.world, document.profile, territory_id="T-01") as first,
        Scene(document.world, document.profile, territory_id="T-02") as second,
    ):
        first.build()
        second.build()

        assert first.territory_id == "T-01"
        assert second.territory_id == "T-02"
        assert layout_hash(first.layout) != layout_hash(second.layout)
        assert first.bounds.radius > second.bounds.radius


@pytest.mark.integration
def test_scene_switches_territory_without_restart(project_document: ProjectDocument) -> None:
    document = _two_territory_document(project_document)
    with Scene(document.world, document.profile, territory_id="T-01") as scene:
        scene.build()
        big_radius = scene.bounds.radius
        camera = fit_camera(scene.bounds)
        big_distance = camera.distance

        stats = scene.rebuild(document.world, document.profile, territory_id="T-02")

        assert stats.status == "ready"
        assert scene.territory_id == "T-02"
        assert scene.bounds.radius < big_radius

        camera.fit(scene.bounds)
        assert camera.distance < big_distance
        assert _outside(scene, camera, camera.spec(320, 240)) == []


# --- T17-05: пересчёт камеры --------------------------------------------


@pytest.mark.integration
def test_sync_camera_refits_only_when_bounds_change(project_document: ProjectDocument) -> None:
    document = _two_territory_document(project_document)
    scene = Scene(document.world, document.profile, territory_id="T-02")
    try:
        scene.build()
        camera = fit_camera(scene.bounds)
        fitted = camera.distance

        assert scene.sync_camera(camera) is False
        assert camera.distance == pytest.approx(fitted)

        camera.zoom(0.5)
        zoomed = camera.distance
        assert scene.sync_camera(camera) is False
        assert camera.distance == pytest.approx(zoomed)

        smaller = document.world.scene_for("T-02")
        assert smaller is not None
        grown = smaller.model_copy(
            update={"terrain": Terrain(size_m=(1800.0, 1600.0), elevation_m=(0.0, 5.0))}
        )
        world = document.world.model_copy(
            update={"scenes": [document.world.scene_for("T-01"), grown]}
        )
        scene.rebuild(world, document.profile)

        assert scene.sync_camera(camera) is True
        assert camera.distance > fitted
        assert camera.target == pytest.approx(scene.bounds.center)
    finally:
        scene.close()


@pytest.mark.integration
def test_scene_fit_camera_updates_bounds(project_document: ProjectDocument) -> None:
    document = _two_territory_document(project_document)
    with Scene(document.world, document.profile, territory_id="T-01") as scene:
        scene.build()
        camera = OrbitCamera()

        bounds = scene.fit_camera(camera)

        assert bounds == scene.bounds
        assert camera.radius == pytest.approx(bounds.radius)
        assert scene.bounds.to_dict()["radius"] > 0.0


# --- T17-06: идемпотентность --------------------------------------------


@pytest.mark.integration
def test_rebuild_is_idempotent(project_document: ProjectDocument) -> None:
    document = _two_territory_document(project_document)
    with Scene(document.world, document.profile, territory_id="T-01") as scene:
        scene.build()
        first = layout_hash(scene.layout)
        scene.rebuild(document.world, document.profile)
        second = layout_hash(scene.layout)
        scene.rebuild(document.world, document.profile)
        third = layout_hash(scene.layout)

    assert first == second == third


@pytest.mark.integration
def test_scene_status_missing_actual_stale_actual(project_document: ProjectDocument) -> None:
    document = _two_territory_document(project_document)
    scene = document.world.scenes[0]

    assert scene_status(scene, document.world, document.profile) == "missing"

    first = mark_scene_built(scene, document.world, document.profile)
    assert scene_status(scene, document.world, document.profile) == "actual"

    changed = scene.model_copy(
        update={"terrain": Terrain(size_m=(500.0, 500.0), elevation_m=(0.0, 12.0))}
    )
    world = document.world.model_copy(update={"scenes": [changed]})
    assert scene_status(changed, world, document.profile) == "stale"

    second = mark_scene_built(changed, world, document.profile)
    assert scene_status(changed, world, document.profile) == "actual"
    assert second != first
