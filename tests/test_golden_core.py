"""Golden-тесты ядра: эталонные JSON и стабильный хэш (T1-08, G1-07, G13-06).

Два эталона: ``demo_project_v1.json`` — проект схемы 1.0, ``demo_project_v1_1.json``
— проект схемы 1.1 с территориями и сценами. Старый файл и его хэш не
переписываются: миграция обязана читать его без потерь (правило WP 3.2).

Эталоны лежат в репозитории с переводами строк ``\\n``. Если тест падает
на Windows и проходит на Linux (или наоборот), значит форматирование
перестало быть каноническим.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from simorph.core.canonical import compute_hash, dump_document, payload_hash
from simorph.core.models.project import ProjectDocument
from simorph.core.repository import load_project, save_project
from simorph.core.schema_version import CURRENT_VERSION

GOLDEN = Path(__file__).parent / "golden" / "demo_project_v1.json"
GOLDEN_1_1 = Path(__file__).parent / "golden" / "demo_project_v1_1.json"

#: Хэш эталонного проекта 1.0: меняется только вместе с эталоном и ADR.
#: 0.5.0 — профиль получил блок, проекцию, флаг NDA и слот неизвестных полей
#: (ADR-0004), поэтому эталон перегенерирован.
#: 0.7.0 — схема агента получила параметры сенсоров и актуаторов и блок
#: бортовых констант ``P_hw`` (ADR-0006), поэтому эталон перегенерирован.
#: 0.14.0 — эталон 1.0 заморожен: схема 1.1 описана отдельным файлом.
GOLDEN_HASH = "sha256:27a0fd376e1eac2e11670c46b4807bfb2a5353f71bcbbc89e20f879bd51c3821"

#: Хэш эталонного проекта 1.1: территории и сцены (ADR-0013).
GOLDEN_1_1_HASH = "sha256:0fb294d225ffd505f544ad5acfe65e953df8f1618a3e84abdc4c4be5428b2670"


@pytest.mark.regression
def test_dump_matches_golden(project_document: ProjectDocument) -> None:
    document = project_document.model_copy(update={"name": "demo"})
    expected = GOLDEN_1_1.read_text(encoding="utf-8")
    assert dump_document(document) == expected


@pytest.mark.regression
def test_golden_has_no_crlf() -> None:
    assert b"\r\n" not in GOLDEN.read_bytes()
    assert b"\r\n" not in GOLDEN_1_1.read_bytes()


@pytest.mark.regression
def test_golden_parses_and_validates() -> None:
    loaded = load_project(GOLDEN)
    assert loaded.document.name == "demo"
    assert loaded.document.schema_version == CURRENT_VERSION
    assert loaded.applied_migrations == ["project:1.0→1.1"]


@pytest.mark.regression
def test_golden_1_1_parses_without_migration() -> None:
    loaded = load_project(GOLDEN_1_1)
    assert loaded.document.schema_version == CURRENT_VERSION
    assert loaded.applied_migrations == []
    assert loaded.document.profile.territories[0].territory_id == "T-01"
    assert loaded.document.world.scenes[0].territory_id == "T-01"


@pytest.mark.regression
def test_save_load_save_is_byte_stable(tmp_path: Path, project_document: ProjectDocument) -> None:
    path = tmp_path / "project.json"
    save_project(project_document, path, make_backup=False)
    first = path.read_bytes()

    save_project(load_project(path).document, path, make_backup=False)
    assert path.read_bytes() == first


@pytest.mark.regression
def test_hash_is_reproducible_from_golden() -> None:
    first = compute_hash(load_project(GOLDEN).document)
    second = compute_hash(load_project(GOLDEN).document)
    assert first == second
    assert first.startswith("sha256:")
    assert len(first) == 71


@pytest.mark.regression
def test_golden_hash_is_stable() -> None:
    """Хэш эталона 1.0 фиксирован: файл заморожен, меняется только новый."""
    raw = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert payload_hash(raw) == GOLDEN_HASH


@pytest.mark.regression
def test_golden_1_1_hash_is_stable() -> None:
    digest = compute_hash(load_project(GOLDEN_1_1).document)
    assert digest == GOLDEN_1_1_HASH
