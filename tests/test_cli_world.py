"""Тесты CLI ``simorph world``: сборка и снимок (T4-01, T4-08, G4-07)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from simorph.cli.exit_codes import ExitCode
from simorph.cli.main import main
from simorph.core.models.project import ProjectDocument
from simorph.core.repository import save_project


def _two_territory_project(
    document: ProjectDocument, *, excluded: tuple[str, ...]
) -> ProjectDocument:
    """Проект с двумя территориями и сценами; ``excluded`` — исключённые."""
    moment = datetime(2026, 5, 1, 12, 0, tzinfo=UTC)
    first = document.profile.territories[0]
    territories = []
    for territory_id, name in (("T-01", "Первая"), ("T-02", "Вторая")):
        territories.append(
            first.model_copy(
                update={
                    "territory_id": territory_id,
                    "display_name": name,
                    "excluded": territory_id in excluded,
                    "excluded_at": moment if territory_id in excluded else None,
                }
            )
        )
    scene = document.world.scenes[0]
    scenes = [
        scene.model_copy(update={"scene_id": f"S-{index:02d}", "territory_id": territory_id})
        for index, territory_id in enumerate(("T-01", "T-02"), start=1)
    ]
    return document.model_copy(
        update={
            "profile": document.profile.model_copy(update={"territories": territories}),
            "world": document.world.model_copy(update={"scenes": scenes}),
        }
    )


@pytest.mark.integration
def test_build_json_reports_scene(project_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    code = main(["world", "build", str(project_path), "--json"])
    out, _ = capfd.readouterr()
    payload = json.loads(out)

    assert code == int(ExitCode.OK)
    assert payload["status"] == "ready"
    assert payload["scene"]["objects"] > 0
    assert payload["scene"]["bodies"] == payload["scene"]["objects"]
    assert payload["scene"]["build_seconds"] >= 0.0
    assert payload["error"] is None
    assert payload["generation_keys"]


@pytest.mark.integration
def test_build_respects_limit(project_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    code = main(["world", "build", str(project_path), "--limit", "5", "--json"])
    out, _ = capfd.readouterr()
    payload = json.loads(out)

    assert code == int(ExitCode.OK)
    assert payload["scene"]["objects"] == 5
    assert payload["scene"]["truncated"] > 0
    assert payload["warnings"]


@pytest.mark.integration
def test_build_text_output_mentions_counts(
    project_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    code = main(["world", "build", str(project_path)])
    out, _ = capfd.readouterr()

    assert code == int(ExitCode.OK)
    assert "статус   ready" in out
    assert "объектов" in out


@pytest.mark.integration
def test_render_writes_png_and_meta(
    project_path: Path, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "frames" / "scene.png"

    code = main(
        [
            "world",
            "render",
            str(project_path),
            "-o",
            str(target),
            "--width",
            "64",
            "--height",
            "48",
            "--distance",
            "200",
            "--hour",
            "15",
            "--precipitation",
            "snow",
            "--json",
        ]
    )
    out, _ = capfd.readouterr()
    payload = json.loads(out)

    assert code == int(ExitCode.OK)
    assert payload["status"] == "ok"
    assert payload["width"] == 64
    assert payload["height"] == 48
    assert payload["depth_max"] >= payload["depth_min"] > 0.0
    assert target.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    meta = json.loads(target.with_suffix(".json").read_text(encoding="utf-8"))
    assert meta["sensor"]["width"] == 64
    assert meta["weather"]["precipitation"] == "snow"
    assert meta["scene"]["objects"] == payload["objects"]


@pytest.mark.integration
def test_render_fits_camera_to_scene(
    tmp_path: Path, project_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "fit.png"

    code = main(["world", "render", str(project_path), "-o", str(target), "--json"])
    capfd.readouterr()
    meta = json.loads(target.with_suffix(".json").read_text(encoding="utf-8"))

    assert code == int(ExitCode.OK)
    assert meta["bounds"]["radius"] > 0.0
    assert meta["sensor"]["far"] >= meta["bounds"]["diagonal"]
    assert meta["sensor"]["near"] < meta["camera"]["distance"]
    assert meta["camera"]["radius"] == pytest.approx(meta["bounds"]["radius"], abs=1e-3)


@pytest.mark.integration
def test_missing_project_returns_data_error(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    code = main(["world", "build", str(tmp_path / "нет.json"), "--json"])
    out, _ = capfd.readouterr()
    payload = json.loads(out)

    assert code == int(ExitCode.DATA_ERROR)
    assert payload["status"] == "error"
    assert payload["error"]


@pytest.mark.integration
def test_world_without_action_returns_data_error() -> None:
    code = main(["world"])

    assert code == int(ExitCode.DATA_ERROR)


@pytest.mark.integration
def test_build_skips_excluded_territory(
    tmp_path: Path,
    project_document: ProjectDocument,
    capfd: pytest.CaptureFixture[str],
) -> None:
    document = _two_territory_project(project_document, excluded=("T-01",))
    path = tmp_path / "project.json"
    save_project(document, path, make_backup=False)

    code = main(["world", "build", str(path), "--limit", "3", "--json"])
    out, _ = capfd.readouterr()
    payload = json.loads(out)

    assert code == int(ExitCode.OK)
    assert payload["territory_id"] == "T-02"


@pytest.mark.integration
def test_explicit_excluded_territory_is_refused(
    tmp_path: Path,
    project_document: ProjectDocument,
    capfd: pytest.CaptureFixture[str],
) -> None:
    document = _two_territory_project(project_document, excluded=("T-01",))
    path = tmp_path / "project.json"
    save_project(document, path, make_backup=False)

    code = main(["world", "build", str(path), "--territory", "T-01", "--json"])
    out, _ = capfd.readouterr()
    payload = json.loads(out)

    assert code == int(ExitCode.DATA_ERROR)
    assert "исключена" in payload["error"]


@pytest.mark.integration
def test_all_territories_excluded_is_an_error(
    tmp_path: Path,
    project_document: ProjectDocument,
    capfd: pytest.CaptureFixture[str],
) -> None:
    document = _two_territory_project(project_document, excluded=("T-01", "T-02"))
    path = tmp_path / "project.json"
    save_project(document, path, make_backup=False)

    code = main(["world", "build", str(path), "--json"])
    out, _ = capfd.readouterr()
    payload = json.loads(out)

    assert code == int(ExitCode.DATA_ERROR)
    assert "нечего" in payload["error"]
