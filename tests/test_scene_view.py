"""Тесты 3D-вида сцены в интерфейсе (T4-06, T4-08, T17-01…T17-05, G4-05…G4-07)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from simorph.core.models.project import ProjectDocument
from simorph.core.models.world import Terrain
from simorph.core.world import fit_distance
from simorph.settings import ApplicationSettings
from simorph.ui.main_window import SCENE_TITLE, MainWindow
from simorph.ui.scene_view import SceneView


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
                "terrain": Terrain(size_m=(2000.0, 2000.0), elevation_m=(0.0, 12.0)),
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


@pytest.fixture
def window(qtbot: object, isolated_settings: ApplicationSettings) -> MainWindow:
    created = MainWindow(isolated_settings)
    created.confirmations_enabled = False
    qtbot.addWidget(created)
    return created


@pytest.fixture
def scene_view(window: MainWindow) -> Iterator[SceneView]:
    window.open_scene()
    view = window.scene_view
    assert view is not None
    yield view
    view.dispose()


@pytest.mark.ui
def test_scene_tab_opens_and_builds(window: MainWindow) -> None:
    index = window.open_scene()
    view = window.scene_view

    assert index >= 0
    assert view is not None
    assert window.tabs.tabText(index) == SCENE_TITLE
    assert view.scene.status == "ready"
    assert "объектов" in view.status_text
    assert view.scene.stats.objects > 0


@pytest.mark.ui
def test_scene_renders_frame(scene_view: SceneView) -> None:
    image = scene_view.render_once(64, 48)

    assert image.width() == 64
    assert image.height() == 48
    assert not image.isNull()


@pytest.mark.ui
def test_toggles_change_preview_only(scene_view: SceneView) -> None:
    scene = scene_view.scene

    scene_view.set_realism(False)
    assert scene.realism is False

    scene_view.set_vibrations(False)
    assert scene.weather.vibration_amplitude_m == 0.0

    scene_view.set_precipitation("snow")
    assert scene.weather.precipitation == "snow"

    scene_view.set_hour(0)
    assert scene.sun.elevation_deg < 0.0

    assert scene.status == "ready"
    assert scene.stats.bodies == scene.stats.objects


@pytest.mark.ui
def test_snapshot_saves_image_and_meta(scene_view: SceneView, tmp_path: Path) -> None:
    target = tmp_path / "scene.png"

    assert scene_view.save_snapshot(target) is True

    assert target.exists()
    meta = json.loads(target.with_suffix(".json").read_text(encoding="utf-8"))
    assert meta["camera"]["distance"] > 0.0
    assert meta["scene"]["objects"] > 0


@pytest.mark.ui
def test_reset_restores_layout(scene_view: SceneView) -> None:
    scene = scene_view.scene
    before = scene.layout.signature()

    scene_view.reset_scene()

    assert scene.layout.signature() == before
    assert scene.status == "ready"


@pytest.mark.ui
def test_dispose_stops_timers(scene_view: SceneView) -> None:
    scene_view.dispose()
    scene_view.tick()

    assert scene_view.frame_ms == 0.0


# --- T17-01…T17-05: сцены территорий и вписывание камеры -----------------


@pytest.mark.ui
def test_camera_fits_scene_bounds(scene_view: SceneView) -> None:
    camera = scene_view.camera
    bounds = scene_view.scene.bounds

    assert camera.radius == pytest.approx(bounds.radius)
    assert camera.distance == pytest.approx(fit_distance(bounds.radius, camera.fov_deg))
    assert camera.target == pytest.approx(bounds.center)
    assert camera.max_distance >= 4.0 * bounds.radius


@pytest.mark.ui
def test_reset_camera_restores_fit(scene_view: SceneView) -> None:
    fitted = scene_view.camera.distance
    scene_view.camera.zoom(0.4)
    scene_view.camera.pan(200.0, 120.0)

    scene_view.reset_camera()

    assert scene_view.camera.distance == pytest.approx(fitted)
    assert scene_view.camera.target == pytest.approx(scene_view.scene.bounds.center)


@pytest.mark.ui
def test_render_size_follows_canvas_aspect(scene_view: SceneView) -> None:
    scene_view._canvas.resize(900, 400)

    width, height = scene_view._render_size(False)

    assert width / height == pytest.approx(900 / 400, rel=0.05)


@pytest.mark.ui
def test_render_size_is_portrait_for_tall_canvas(scene_view: SceneView) -> None:
    scene_view._canvas.resize(300, 900)

    width, height = scene_view._render_size(False)

    assert height > width


@pytest.mark.ui
def test_select_territory_refits_camera(
    window: MainWindow, project_document: ProjectDocument
) -> None:
    window.store.reset(_two_territory_document(project_document))
    window.open_scene(territory_id="T-01")
    view = window.scene_view
    assert view is not None
    big_distance = view.camera.distance
    try:
        view.select_territory("T-02")

        assert view.territory_id == "T-02"
        assert view.camera.distance < big_distance
        assert view.camera.radius == pytest.approx(view.scene.bounds.radius)
        assert view.camera.target == pytest.approx(view.scene.bounds.center)
    finally:
        view.dispose()


@pytest.mark.ui
def test_rebuild_refits_camera_when_terrain_grows(
    scene_view: SceneView, project_document: ProjectDocument
) -> None:
    before = scene_view.camera.distance
    scene = project_document.world.scenes[0]
    bigger = scene.model_copy(
        update={"terrain": Terrain(size_m=(4000.0, 3000.0), elevation_m=(0.0, 12.0))}
    )
    document = project_document.model_copy(
        update={"world": project_document.world.model_copy(update={"scenes": [bigger]})}
    )

    scene_view.rebuild(document)
    scene_view._rebuild_now()  # проверяем отложенную пересборку без таймера

    assert scene_view.camera.distance > before
    assert scene_view.camera.radius == pytest.approx(scene_view.scene.bounds.radius)
