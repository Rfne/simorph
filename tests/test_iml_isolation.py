"""Тесты изоляции файла определения (этап 18, G18-05).

``<имя>.iml.json`` — внутренняя база определения, а не пользовательский
артефакт: он не входит в ``project.json`` и не попадает ни в экспорт
профиля, ни в пакет для борта, ни в отчёт, ни в датасет. Проверка идёт по
готовым артефактам, а не по соглашению: если кто-то начнёт копировать
каталог проекта целиком, тест это поймает.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from simorph.core.dataset import DatasetConfig, build_dataset
from simorph.core.iml import (
    ImlDocument,
    ImlEntry,
    ImlTerritory,
    iml_path,
    save_definition,
)
from simorph.core.models.project import ProjectDocument
from simorph.core.package import PackageConfig, build_package
from simorph.core.profile import export_profile_payload
from simorph.core.profile.exporting import dump_profile_export
from simorph.core.report import ReportConfig, ReportData, render_report
from simorph.core.repository import save_project


def _definition_file(tmp_path: Path) -> Path:
    """Пишет определение рядом с проектом: одна запись, одна территория."""
    path = iml_path(tmp_path, "project")
    document = ImlDocument(
        schema_version="1.0",
        iml_id="IML-T-01-7f3a",
        territories=[
            ImlTerritory(
                territory_id="T-01",
                entries=[ImlEntry(key="zone.count", rule="derived")],
            )
        ],
    )
    save_definition(document, path)
    return path


@pytest.mark.integration
def test_iml_file_is_absent_from_profile_export(
    tmp_path: Path,
    project_document: ProjectDocument,
) -> None:
    assert _definition_file(tmp_path).exists()

    text = dump_profile_export(export_profile_payload(project_document.profile))

    assert ".iml.json" not in text
    assert "iml_id" not in text
    assert "zone.count" not in text


@pytest.mark.integration
def test_iml_file_is_absent_from_project_json(
    tmp_path: Path,
    project_document: ProjectDocument,
) -> None:
    assert _definition_file(tmp_path).exists()

    project_path = tmp_path / "project.json"
    save_project(project_document, project_path)

    text = project_path.read_text(encoding="utf-8")
    assert ".iml.json" not in text
    assert "iml_id" not in text


@pytest.mark.integration
def test_iml_file_is_absent_from_board_package(tmp_path: Path) -> None:
    assert _definition_file(tmp_path).exists()
    model = tmp_path / "det.onnx"
    model.write_bytes(b"onnx-placeholder")

    report = build_package(
        tmp_path / "package",
        PackageConfig(target="rk3588", models=[model]),
    )

    assert report.ok
    assert all(".iml.json" not in name for name in report.files)
    assert not (tmp_path / "package" / "project.iml.json").exists()
    manifest = (tmp_path / "package" / "manifest.yaml").read_text(encoding="utf-8")
    assert ".iml.json" not in manifest


@pytest.mark.integration
def test_iml_file_is_absent_from_report(tmp_path: Path) -> None:
    assert _definition_file(tmp_path).exists()
    data = ReportData(
        run={
            "run_id": "R-01",
            "kind": "simulation",
            "status": "finished",
            "started_at": "2026-12-06T10:00:00Z",
            "finished_at": "2026-12-06T10:00:02Z",
            "project_hash": "sha256:" + "0" * 64,
            "pipeline_id": None,
            "mission_id": "M-01",
            "exercise_id": None,
            "seed": 1,
            "reason": "миссия завершена",
            "config": {},
            "app_version": "0.19.0",
        }
    )

    result = render_report(
        data,
        ReportConfig(sections=["metadata"], export=["md"]),
        output_dir=tmp_path / "report",
    )

    assert result.markdown
    assert ".iml.json" not in result.markdown
    assert "zone.count" not in result.markdown


@pytest.mark.integration
def test_iml_file_is_absent_from_dataset(tmp_path: Path) -> None:
    assert _definition_file(tmp_path).exists()

    build_dataset(
        tmp_path / "dataset",
        DatasetConfig(scenes=1, frames_per_scene=1, val_scenes=1, width=16, height=16),
    )

    manifest = json.loads((tmp_path / "dataset" / "manifest.json").read_text(encoding="utf-8"))
    assert ".iml.json" not in json.dumps(manifest)
    assert not (tmp_path / "dataset" / "project.iml.json").exists()
