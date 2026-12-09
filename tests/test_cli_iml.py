"""Тесты CLI ``simorph iml``: export и validate (T20-03, G20-02…G20-04).

Команды работают без GUI: экспорт пишет ``<имя проекта>.iml.md`` рядом
с проектом, ``--out`` и ``--format`` меняют место и вид файла, ``--json``
отдаёт машиночитаемый ответ. ``validate`` различает успех и ошибку данных,
а NDA-определение выгружается только в защищённый каталог.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from simorph.cli.exit_codes import ExitCode
from simorph.cli.main import main
from simorph.core.iml import iml_path, load_definition, save_definition
from simorph.core.repository import load_project, save_project

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo" / "project.json"


def _copy_demo(tmp_path: Path, *, nda: bool = False) -> Path:
    """Копия демо-проекта вместе с определением ИМ."""
    document = load_project(DEMO).document
    if nda:
        document = document.model_copy(
            update={"profile": document.profile.model_copy(update={"nda": True})}
        )
    target = tmp_path / "project.json"
    save_project(document, target, make_backup=False)
    loaded = load_definition(iml_path(DEMO.parent, DEMO.stem))
    save_definition(loaded.document, iml_path(tmp_path, "project"), make_backup=False)
    return target


@pytest.mark.integration
def test_export_writes_default_file(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    project = _copy_demo(tmp_path)

    code = main(["iml", "export", "--project", str(project), "--json"])
    out, _ = capfd.readouterr()
    payload = json.loads(out)

    assert code == int(ExitCode.OK)
    target = tmp_path / "project.iml.md"
    assert target.exists()
    assert payload["path"] == str(target)
    # Без --territory выгружается вся модель: территории перечислены списком.
    assert payload["territory_id"] is None
    assert payload["territories"] == ["T-01"]
    assert payload["keys"] == 9
    text = target.read_text(encoding="utf-8")
    assert text.startswith("# Имитационная модель")
    assert "## Территория T-01" in text
    assert "| Ключ |" in text
    assert "zone_partition_count" in text


@pytest.mark.integration
def test_export_territory_filter_keeps_old_scope(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    project = _copy_demo(tmp_path)
    target = tmp_path / "one.md"

    code = main(
        [
            "iml",
            "export",
            "--project",
            str(project),
            "--territory",
            "T-01",
            "--out",
            str(target),
            "--json",
        ]
    )
    out, _ = capfd.readouterr()
    payload = json.loads(out)

    assert code == int(ExitCode.OK)
    assert payload["territory_id"] == "T-01"
    assert payload["territories"] == ["T-01"]
    text = target.read_text(encoding="utf-8")
    assert text.startswith("# Определение ИМ: T-01")
    assert "## Территория" not in text


@pytest.mark.integration
def test_export_unknown_territory_is_data_error(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    project = _copy_demo(tmp_path)

    code = main(["iml", "export", "--project", str(project), "--territory", "T-99"])
    _, err = capfd.readouterr()

    assert code == int(ExitCode.DATA_ERROR)
    assert "T-99" in err


@pytest.mark.integration
def test_export_outline_format(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    project = _copy_demo(tmp_path)
    target = tmp_path / "iml.md"

    code = main(
        [
            "iml",
            "export",
            "--project",
            str(project),
            "--out",
            str(target),
            "--format",
            "outline",
        ]
    )
    out, _ = capfd.readouterr()

    assert code == int(ExitCode.OK)
    text = target.read_text(encoding="utf-8")
    assert "- **zone_partition_count**" in text
    assert "| Ключ |" not in text
    assert "экспортирована модель" in out
    assert "территорий 1" in out


@pytest.mark.integration
def test_two_exports_are_byte_equal(tmp_path: Path) -> None:
    project = _copy_demo(tmp_path)
    first = tmp_path / "a.md"
    second = tmp_path / "b.md"

    assert main(["iml", "export", "--project", str(project), "--out", str(first)]) == 0
    assert main(["iml", "export", "--project", str(project), "--out", str(second)]) == 0

    assert first.read_bytes() == second.read_bytes()
    assert str(tmp_path).encode() not in first.read_bytes()


@pytest.mark.integration
def test_validate_ok(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    project = _copy_demo(tmp_path)

    code = main(["iml", "validate", "--project", str(project), "--json"])
    out, _ = capfd.readouterr()
    payload = json.loads(out)

    assert code == int(ExitCode.OK)
    assert payload["status"] == "ok"
    assert payload["issues"] == []
    assert payload["summary"]["total"] == 9


@pytest.mark.integration
def test_validate_reports_broken_key(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    project = _copy_demo(tmp_path)
    path = iml_path(tmp_path, "project")
    loaded = load_definition(path)
    territory = loaded.document.territories[0]
    broken = territory.entries[0].model_copy(
        update={
            "profile": territory.entries[0].profile.model_copy(update={"parameter_id": "П-404"})
        }
    )
    save_definition(
        loaded.document.model_copy(
            update={"territories": [territory.model_copy(update={"entries": [broken]})]}
        ),
        path,
        make_backup=False,
    )

    code = main(["iml", "validate", "--project", str(project), "--json"])
    out, _ = capfd.readouterr()
    payload = json.loads(out)

    assert code == int(ExitCode.DATA_ERROR)
    assert payload["status"] == "error"
    assert any("П-404" in item["message"] for item in payload["issues"])


@pytest.mark.integration
def test_missing_definition_is_data_error(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "project.json"
    save_project(load_project(DEMO).document, project, make_backup=False)

    code = main(["iml", "export", "--project", str(project)])
    _, err = capfd.readouterr()

    assert code == int(ExitCode.DATA_ERROR)
    assert "определение не найдено" in err


@pytest.mark.integration
def test_nda_export_needs_protected_root(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    project = _copy_demo(tmp_path, nda=True)

    code = main(["iml", "export", "--project", str(project), "--out", str(tmp_path / "out.md")])
    _, err = capfd.readouterr()

    assert code == int(ExitCode.DATA_ERROR)
    assert "NDA" in err
    assert not (tmp_path / "out.md").exists()


@pytest.mark.integration
def test_nda_export_to_protected_root(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    project = _copy_demo(tmp_path, nda=True)
    protected = tmp_path / "nda"
    protected.mkdir()
    target = protected / "iml.md"

    code = main(
        [
            "iml",
            "export",
            "--project",
            str(project),
            "--out",
            str(target),
            "--nda-root",
            str(protected),
        ]
    )
    out, _ = capfd.readouterr()

    assert code == int(ExitCode.OK)
    assert target.exists()
    assert "NDA-проект" in out


@pytest.mark.integration
def test_unknown_action_is_data_error(capfd: pytest.CaptureFixture[str]) -> None:
    code = main(["iml"])
    _, err = capfd.readouterr()

    assert code == int(ExitCode.DATA_ERROR)
    assert "не указано действие" in err
