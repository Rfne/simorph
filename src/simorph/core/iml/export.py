"""Экспорт определения ИМ в Markdown (T20-01, T20-02, T20-04, 16.10.5).

Экспортируется **определение**, а не экземпляр: геометрия, позы и кадры
в таблицу не попадают. Файл идёт на ревью и передачу, поэтому в нём есть
шапка с идентификаторами и хэшами, таблица ключей (или вложенный список
``outline``) и сводка.

Выгружается либо одна территория (:func:`render_definition_markdown`),
либо вся модель (:func:`render_model_markdown`): все территории файла
``<имя>.iml.json`` со всеми их ключами — то же, что видно в окне
«Имитационная модель».

Порядок детерминирован: территории по ``territory_id``, записи по ``key``
(их так сортирует модель). Время запуска и абсолютные пути не пишутся
(NFR-REP-08), поэтому два экспорта одного определения дают побайтово
равный файл. Запись не отбрасывается из-за пустого поля: пустое значение
пишется как ``—``, а колонки, скрытые в «Компактном» режиме окна,
выгружаются всегда.

Для NDA-проекта экспорт разрешён только в защищённый каталог
(``SIMORPH_NDA_ROOTS``, NFR-SEC-02): проверка возвращает замечания, а CLI
и окно показывают их рядом с кнопкой экспорта.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Final, Literal

from simorph.core.iml.model import (
    ImlDefinition,
    ImlDocument,
    ImlDynamics,
    ImlEntry,
    ImlTerritory,
    ImlTransform,
)
from simorph.core.iml.store import definition_hash
from simorph.core.issues import Issue, IssueCode, Severity, issue
from simorph.core.markdown import EMPTY_CELL, escape_cell
from simorph.core.profile.nda import is_nda_path, nda_roots
from simorph.logging_setup import NDA_ROOTS_ENV

__all__ = [
    "IML_COLUMNS",
    "IML_FORMATS",
    "ImlFormat",
    "check_export_location",
    "definition_summary",
    "export_name",
    "render_definition_markdown",
    "render_model_markdown",
]

#: Форматы выгрузки определения.
ImlFormat = Literal["table", "outline"]

#: Форматы для argparse и диалогов.
IML_FORMATS: Final[tuple[str, ...]] = ("table", "outline")

#: Колонки таблицы определения (11 колонок, TRD 16.10.5).
IML_COLUMNS: Final[tuple[str, ...]] = (
    "Ключ",
    "Параметр",
    "Класс",
    "Проекция",
    "Элемент мира",
    "Категория",
    "Ассет",
    "Правило",
    "Преобразование",
    "Динамика",
    "Примечание",
)


def _text(value: Any) -> str:
    """Значение поля или ``—``: пустая ячейка не отбрасывает запись."""
    if value is None or value == "" or value == []:
        return EMPTY_CELL
    return str(value)


def _param(value: Any) -> str:
    """Параметр преобразования: строка как есть, остальное — компактный JSON."""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def transform_text(transform: ImlTransform | None) -> str:
    """Преобразование в одну ячейку: ``op(k=v, …)`` с сортировкой параметров."""
    if transform is None:
        return EMPTY_CELL
    if not transform.params:
        return transform.op
    params = ", ".join(f"{key}={_param(value)}" for key, value in sorted(transform.params.items()))
    return f"{transform.op}({params})"


def dynamics_text(dynamics: ImlDynamics | None) -> str:
    """Динамика в одну ячейку: модель, читаемые ключи состояния и момент обновления."""
    if dynamics is None:
        return EMPTY_CELL
    parts: list[str] = [dynamics.model]
    if dynamics.state:
        parts.append("state: " + ", ".join(dynamics.state))
    parts.append(dynamics.update)
    return "; ".join(parts)


def _cells(entry: ImlEntry) -> tuple[str, ...]:
    """Одна строка таблицы: значения 11 колонок."""
    world = entry.world
    world_text = _text(world.object_id)
    if world.category is not None and world.object_id is None:
        world_text = EMPTY_CELL
    return (
        entry.key,
        _text(entry.profile.parameter_id),
        _text(entry.profile.klass),
        _text(entry.profile.projection),
        world_text,
        _text(world.category),
        _text(world.asset),
        entry.rule,
        transform_text(entry.transform),
        dynamics_text(entry.dynamics),
        _text(entry.note),
    )


def _rows(rows: Sequence[tuple[str, str]]) -> list[str]:
    """Таблица «поле → значение» для шапки: две колонки без пустых строк."""
    lines = ["| Поле | Значение |", "| --- | --- |"]
    lines.extend(f"| {name} | {escape_cell(value)} |" for name, value in rows)
    return lines


def _header(
    definition: ImlDefinition | ImlTerritory,
    *,
    project_name: str | None,
    seed: int | None,
) -> list[str]:
    """Шапка: проект, территория, идентификаторы и хэши. Без времени."""
    return _rows(
        (
            ("проект", _text(project_name)),
            ("территория", definition.territory_id),
            # Определение одной территории (``ImlTerritory``) приходит без
            # идентификаторов файла: пустая ячейка честнее выдуманного значения.
            ("iml_id", _text(getattr(definition, "iml_id", None))),
            ("schema_version", _text(getattr(definition, "schema_version", None))),
            ("хэш определения", definition_hash(definition)),
            ("source_profile_hash", _text(definition.source_profile_hash)),
            ("seed", _text(seed)),
        )
    )


def _model_header(
    document: ImlDocument,
    *,
    project_name: str | None,
    seed: int | None,
) -> list[str]:
    """Шапка файла модели: идентификаторы документа и число территорий."""
    return _rows(
        (
            ("проект", _text(project_name)),
            ("iml_id", document.iml_id),
            ("schema_version", document.schema_version),
            ("территорий", str(len(document.territories))),
            ("хэш определения", definition_hash(document)),
            ("seed", _text(seed)),
        )
    )


def _territory_header(territory: ImlTerritory) -> list[str]:
    """Шапка раздела территории: хэш профиля, хэш словаря и число ключей."""
    return _rows(
        (
            ("source_profile_hash", _text(territory.source_profile_hash)),
            ("хэш определения", definition_hash(territory)),
            ("ключей", str(len(territory.entries))),
        )
    )


def _table(definition: ImlTerritory) -> list[str]:
    """Таблица ключей: все колонки, порядок записей — по ключу."""
    lines = [
        "| " + " | ".join(IML_COLUMNS) + " |",
        "| " + " | ".join("---" for _ in IML_COLUMNS) + " |",
    ]
    for entry in definition.entries:
        lines.append("| " + " | ".join(escape_cell(cell) for cell in _cells(entry)) + " |")
    return lines


def _outline(definition: ImlTerritory) -> list[str]:
    """Вложенный список: запись и её поля отдельными пунктами."""
    lines: list[str] = []
    for entry in definition.entries:
        lines.append(f"- **{escape_cell(entry.key)}** · {escape_cell(entry.rule)}")
        profile = (
            f"параметр: {escape_cell(_text(entry.profile.parameter_id))}"
            f" · класс: {escape_cell(_text(entry.profile.klass))}"
            f" · проекция: {escape_cell(_text(entry.profile.projection))}"
        )
        world = (
            f"элемент мира: {escape_cell(_text(entry.world.object_id))}"
            f" · категория: {escape_cell(_text(entry.world.category))}"
            f" · ассет: {escape_cell(_text(entry.world.asset))}"
        )
        lines.append(f"  - {profile}")
        lines.append(f"  - {world}")
        lines.append(f"  - преобразование: {escape_cell(transform_text(entry.transform))}")
        lines.append(f"  - динамика: {escape_cell(dynamics_text(entry.dynamics))}")
        lines.append(f"  - примечание: {escape_cell(_text(entry.note))}")
    return lines


def definition_summary(
    definition: ImlDocument | ImlTerritory,
    *,
    issues: Sequence[Issue] = (),
) -> dict[str, int]:
    """Сводка: всего ключей, сопоставлено, не сопоставлено, ручных, ошибок.

    Для документа ``ImlDocument`` цифры складываются по всем территориям:
    сводка файла модели считается той же функцией, что и сводка территории.
    """
    territories = definition.territories if isinstance(definition, ImlDocument) else [definition]
    total = sum(len(territory.entries) for territory in territories)
    matched = sum(1 for territory in territories for entry in territory.entries if entry.matched)
    manual = sum(territory.manual_count for territory in territories)
    errors = sum(1 for item in issues if item.severity is Severity.ERROR)
    return {
        "total": total,
        "matched": matched,
        "unmatched": total - matched,
        "manual": manual,
        "errors": errors,
    }


def _summary_lines(counts: dict[str, int]) -> list[str]:
    """Сводка отдельным списком: цифры видны без чтения таблицы."""
    return [
        f"- всего ключей: {counts['total']}",
        f"- сопоставлено: {counts['matched']}",
        f"- не сопоставлено: {counts['unmatched']}",
        f"- ручных: {counts['manual']}",
        f"- ошибок: {counts['errors']}",
    ]


def render_definition_markdown(
    definition: ImlDefinition | ImlTerritory,
    *,
    project_name: str | None = None,
    seed: int | None = None,
    issues: Sequence[Issue] = (),
    fmt: ImlFormat = "table",
) -> str:
    """Рендерит определение территории в Markdown.

    Args:
        definition: определение территории (``ImlDefinition`` или ``ImlTerritory``).
        project_name: имя проекта для шапки; абсолютный путь не пишется.
        seed: seed мира — он же seed генерации.
        issues: замечания проверки: из них в сводку попадают ошибки.
        fmt: ``table`` (таблица 11 колонок) или ``outline`` (вложенный список).

    Returns:
        Текст файла: UTF-8, ``\\n``, порядок записей — по ключу.

    Raises:
        ValueError: неизвестный формат.
    """
    if fmt not in IML_FORMATS:
        raise ValueError(f"неизвестный формат выгрузки определения: {fmt}")

    title = f"# Определение ИМ: {definition.territory_id}"
    if project_name:
        title = f"{title} · {escape_cell(project_name)}"
    lines = [
        title,
        "",
        "## Идентификаторы",
        "",
        *_header(definition, project_name=project_name, seed=seed),
        "",
        "## Ключи",
        "",
    ]
    lines.extend(_table(definition) if fmt == "table" else _outline(definition))
    lines.extend(
        ["", "## Сводка", "", *_summary_lines(definition_summary(definition, issues=issues))]
    )
    return "\n".join(lines) + "\n"


def render_model_markdown(
    document: ImlDocument,
    *,
    project_name: str | None = None,
    seed: int | None = None,
    issues: Sequence[Issue] = (),
    fmt: ImlFormat = "table",
) -> str:
    """Рендерит всю имитационную модель: все территории и все их ключи.

    Файл ``<имя>.iml.json`` выгружается целиком: шапка с идентификаторами
    документа, раздел на каждую территорию (её ключи и сводка) и общая
    сводка по модели. Порядок территорий — по ``territory_id``, записей —
    по ключу, поэтому два экспорта одного документа побайтово равны.

    Args:
        document: файл модели (``ImlDocument``) с любым числом территорий.
        project_name: имя проекта для шапки; абсолютный путь не пишется.
        seed: seed мира — он же seed генерации.
        issues: замечания проверки всех территорий: из них в сводку
            попадают ошибки.
        fmt: ``table`` (таблица 11 колонок) или ``outline`` (вложенный список).

    Returns:
        Текст файла: UTF-8, ``\\n``, территории и записи отсортированы.

    Raises:
        ValueError: неизвестный формат.
    """
    if fmt not in IML_FORMATS:
        raise ValueError(f"неизвестный формат выгрузки определения: {fmt}")

    title = "# Имитационная модель"
    if project_name:
        title = f"{title} · {escape_cell(project_name)}"
    lines = [
        title,
        "",
        "## Идентификаторы",
        "",
        *_model_header(document, project_name=project_name, seed=seed),
    ]
    for territory in document.territories:
        lines.extend(["", f"## Территория {territory.territory_id}", ""])
        lines.extend(_territory_header(territory))
        lines.extend(["", "### Ключи", ""])
        lines.extend(_table(territory) if fmt == "table" else _outline(territory))
        lines.extend(["", "### Сводка", "", *_summary_lines(definition_summary(territory))])
    lines.extend(
        [
            "",
            "## Сводка по модели",
            "",
            f"- территорий: {len(document.territories)}",
            *_summary_lines(definition_summary(document, issues=issues)),
        ]
    )
    return "\n".join(lines) + "\n"


def export_name(project_path: str | Path, *, fmt: ImlFormat = "table") -> str:
    """Имя файла по умолчанию: ``<имя проекта>.iml.md`` (формат в тексте файла)."""
    if fmt not in IML_FORMATS:
        raise ValueError(f"неизвестный формат выгрузки определения: {fmt}")
    return f"{Path(project_path).stem}.iml.md"


def check_export_location(
    *,
    nda: bool,
    destination: str | Path,
    roots: Iterable[str | Path] | None = None,
) -> list[Issue]:
    """Проверяет, можно ли выгружать определение в указанное место (T20-04).

    NDA-определение выгружается только в защищённый каталог; если каталоги
    не заданы, экспорт запрещён целиком — иначе путь утечёт в общий файл.
    """
    if not nda:
        return []
    if not nda_roots(roots):
        return [
            issue(
                IssueCode.INVALID_VALUE,
                "iml.path",
                f"проект помечен как NDA, но защищённый каталог не задан ({NDA_ROOTS_ENV})",
            )
        ]
    if is_nda_path(destination, roots):
        return []
    return [
        issue(
            IssueCode.INVALID_VALUE,
            "iml.path",
            f"экспорт NDA-определения за пределы защищённого каталога запрещён: {destination}",
        )
    ]
