"""Команды ``simorph iml``: export и validate (T20-03, 16.10.5).

Команды работают headless: тот же рендер Markdown и та же проверка словаря,
что в окне «Имитационная модель», только без Qt. ``export`` пишет
``<имя проекта>.iml.md`` рядом с проектом (или туда, куда указал ``--out``):
без ``--territory`` — всю модель со всеми территориями и ключами, с флагом —
одну территорию. ``validate`` печатает замечания и возвращает код 1, если
есть ошибки.

Код возврата: 0 — успех, 1 — ошибка данных (нет определения, словарь
с ошибками, экспорт NDA-проекта за пределы защищённого каталога).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

from simorph.cli.exit_codes import ExitCode
from simorph.cli.project import add_common_options
from simorph.core.errors import ProjectNotFoundError
from simorph.core.iml import (
    IML_FORMATS,
    ImlDefinition,
    ImlDocument,
    check_definition,
    definition_hash,
    iml_path,
    load_definition,
    validate_iml_payload,
)
from simorph.core.iml.export import (
    check_export_location,
    definition_summary,
    export_name,
    render_definition_markdown,
    render_model_markdown,
)
from simorph.core.issues import Issue, has_errors
from simorph.core.models.project import ProjectDocument
from simorph.core.repository import load_project

__all__ = ["build_iml_parser", "run_iml_command"]


def build_iml_parser(subparsers: Any) -> None:
    """Регистрирует подкоманды ``iml``."""
    iml = subparsers.add_parser("iml", help="определение имитационной модели")
    add_common_options(iml)
    actions = iml.add_subparsers(dest="iml_command", metavar="ДЕЙСТВИЕ")

    export_parser = actions.add_parser("export", help="выгрузить определение в Markdown")
    add_common_options(export_parser)
    _add_project_options(export_parser)
    export_parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="куда писать; по умолчанию <имя проекта>.iml.md рядом с проектом",
    )
    export_parser.add_argument(
        "--format",
        choices=IML_FORMATS,
        default="table",
        help="table — таблица 11 колонок, outline — вложенный список",
    )
    export_parser.add_argument(
        "--nda-root",
        type=Path,
        action="append",
        default=None,
        help="защищённый каталог (можно несколько); по умолчанию SIMORPH_NDA_ROOTS",
    )

    validate_parser = actions.add_parser("validate", help="проверить определение")
    add_common_options(validate_parser)
    _add_project_options(validate_parser)


def _add_project_options(parser: argparse.ArgumentParser) -> None:
    """Флаги выбора проекта и территории — общие для обеих команд."""
    parser.add_argument("--project", type=Path, required=True, help="путь к project.json")
    parser.add_argument(
        "--territory",
        default=None,
        help="идентификатор территории; без флага выгружается вся модель",
    )


def _write(text: str) -> None:
    sys.stdout.write(f"{text}\n")


def _write_json(payload: object) -> None:
    _write(json.dumps(payload, ensure_ascii=False, indent=2))


def _load_model(project_path: Path) -> tuple[ProjectDocument, ImlDocument, Path]:
    """Читает проект и файл определения; без файла — ошибка данных."""
    document = load_project(project_path).document
    path = iml_path(project_path.parent, project_path.stem)
    if not path.exists():
        raise ProjectNotFoundError(f"определение не найдено: {path} (сначала сохраните словарь)")
    return document, load_definition(path).document, path


def _territory_definition(model: ImlDocument, territory_id: str, path: Path) -> ImlDefinition:
    """Определение одной территории по идентификатору (фильтр ``--territory``)."""
    definition = model.definition(territory_id)
    if definition is None:
        raise ProjectNotFoundError(f"в определении нет территории {territory_id!r}: {path}")
    return definition


def _check_model(
    document: ProjectDocument,
    model: ImlDocument,
    territory_id: str | None,
) -> list[Issue]:
    """Замечания одной территории (фильтр) или всех территорий модели."""
    if territory_id is None:
        territories = list(model.territories)
    else:
        territories = [
            territory for territory in model.territories if territory.territory_id == territory_id
        ]
    return [
        item
        for territory in territories
        for item in check_definition(territory, profile=document.profile, world=document.world)
    ]


def _scope(model: ImlDocument, definition: ImlDefinition | None) -> str:
    """Строка состава выгрузки: одна территория или вся модель."""
    if definition is not None:
        return f"территория {definition.territory_id} · ключей {len(definition.entries)}"
    total = sum(len(territory.entries) for territory in model.territories)
    return f"модель · территорий {len(model.territories)} · ключей {total}"


def _cmd_export(
    args: argparse.Namespace,
    *,
    as_json: bool,
    logger: logging.Logger,
) -> int:
    """Пишет Markdown-выгрузку модели или одной территории, соблюдая NDA."""
    project_path = Path(args.project)
    document, model, path = _load_model(project_path)
    definition = (
        _territory_definition(model, args.territory, path) if args.territory is not None else None
    )
    target = (
        Path(args.out)
        if args.out is not None
        else project_path.with_name(export_name(project_path, fmt=args.format))
    )

    violations = check_export_location(
        nda=document.profile.nda,
        destination=target,
        roots=args.nda_root,
    )
    if violations:
        for item in violations:
            logger.error("%s", item.message)
        if as_json:
            _write_json(
                {
                    "status": "error",
                    "error": "экспорт запрещён",
                    "issues": [item.to_dict() for item in violations],
                }
            )
        else:
            for item in violations:
                sys.stderr.write(f"simorph: {item.message}\n")
        return int(ExitCode.DATA_ERROR)

    issues = _check_model(document, model, args.territory)
    if definition is not None:
        text = render_definition_markdown(
            definition,
            project_name=document.name,
            seed=document.world.seed,
            issues=issues,
            fmt=args.format,
        )
        digest = definition_hash(definition)
        counts = definition_summary(definition, issues=issues)
    else:
        text = render_model_markdown(
            model,
            project_name=document.name,
            seed=document.world.seed,
            issues=issues,
            fmt=args.format,
        )
        digest = definition_hash(model)
        counts = definition_summary(model, issues=issues)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")

    if document.profile.nda:
        # Аудит: выгрузка NDA-определения остаётся в журнале команды.
        logger.warning(
            "экспорт NDA-определения %s (%s): %s",
            model.iml_id,
            _scope(model, definition),
            target,
        )

    if as_json:
        _write_json(
            {
                "status": "ok",
                "path": str(target),
                "format": args.format,
                "territory_id": definition.territory_id if definition is not None else None,
                "territories": model.territory_ids,
                "iml_id": model.iml_id,
                "hash": digest,
                "keys": counts["total"],
                "nda": document.profile.nda,
            }
        )
    else:
        if definition is not None:
            _write(f"экспортировано определение: {target}")
        else:
            _write(f"экспортирована модель: {target}")
        _write(_scope(model, definition))
        _write(f"hash {digest}")
        if document.profile.nda:
            _write("внимание: NDA-проект, файл записан в защищённый каталог")
    return int(ExitCode.OK)


def _cmd_validate(
    args: argparse.Namespace,
    *,
    as_json: bool,
    logger: logging.Logger,
) -> int:
    """Проверяет словарь и схему файла; ошибки дают код 1."""
    project_path = Path(args.project)
    document, model, path = _load_model(project_path)
    definition = (
        _territory_definition(model, args.territory, path) if args.territory is not None else None
    )
    loaded = load_definition(path)

    issues = [
        *_check_model(document, model, args.territory),
        *validate_iml_payload(loaded.document.model_dump(by_alias=True, mode="json")),
    ]
    ok = not has_errors(issues)
    counts = definition_summary(definition or model, issues=issues)
    if not ok:
        logger.error("определение не прошло проверку: %s замечаний", len(issues))

    if as_json:
        _write_json(
            {
                "status": "ok" if ok else "error",
                "project": str(project_path),
                "territory_id": definition.territory_id if definition is not None else None,
                "territories": model.territory_ids,
                "iml_id": model.iml_id,
                "hash": definition_hash(definition or model),
                "keys": counts["total"],
                "summary": counts,
                "issues": [item.to_dict() for item in issues],
            }
        )
    else:
        _write(f"определение  {path}")
        _write(_scope(model, definition))
        _write(f"статус  {'ok' if ok else 'error'}")
        for item in issues:
            _write(f"  {item.severity}: {item.path}: {item.message}")
        if not issues:
            _write("замечаний нет")
    return int(ExitCode.OK) if ok else int(ExitCode.DATA_ERROR)


def run_iml_command(args: argparse.Namespace, *, as_json: bool, logger: logging.Logger) -> int:
    """Диспетчер подкоманд ``iml``."""
    command = getattr(args, "iml_command", None)
    if command == "export":
        return _cmd_export(args, as_json=as_json, logger=logger)
    if command == "validate":
        return _cmd_validate(args, as_json=as_json, logger=logger)
    logger.error("не указано действие для iml: export или validate")
    return int(ExitCode.DATA_ERROR)
