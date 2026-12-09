"""Хранилище определения ИМ: sidecar-файл рядом с проектом (T18-04, T18-07).

Определение лежит отдельно от ``project.json``: ``<каталог>/<имя>.iml.json``
(TRD 16.10.4). Запись атомарная — временный файл, ``fsync`` и ``os.replace``,
предыдущая версия сохраняется как ``.bak``. Сбой на любом шаге оставляет
прежний файл целым, а повреждённый файл восстанавливается из ``.bak``.

Формат — JSON, а не CSV: записи содержат вложенные ``transform``,
``dynamics`` и ``rules``. Файл не входит в ``project.json`` и ни в один
пользовательский экспорт, поэтому читать его внешними инструментами нельзя.

Лимиты (1000 ключей и 1 МБ на территорию) не блокируют сохранение:
превышение возвращается предупреждением, чтобы окно показало его, но
работа не остановилась.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from pydantic import ValidationError

from simorph.core.canonical import payload_hash
from simorph.core.errors import ProjectFormatError, ProjectNotFoundError
from simorph.core.iml.model import ImlDefinition, ImlDocument, ImlTerritory
from simorph.core.iml.schema import parse_iml_payload
from simorph.core.issues import Issue, IssueCode, Severity, has_errors, issue
from simorph.core.profile.nda import is_nda_path
from simorph.core.repository import BACKUP_SUFFIX, write_text_atomic

__all__ = [
    "IML_SUFFIX",
    "MAX_BYTES_PER_TERRITORY",
    "MAX_KEYS_PER_TERRITORY",
    "LoadedDefinition",
    "SavedDefinition",
    "check_nda_location",
    "definition_hash",
    "definition_issues",
    "dump_definition",
    "iml_path",
    "load_definition",
    "read_iml_identity",
    "save_definition",
]

#: Расширение файла определения.
IML_SUFFIX: Final = ".iml.json"

#: Предел числа ключей на территорию.
MAX_KEYS_PER_TERRITORY: Final = 1000

#: Предел размера определения территории в байтах (1 МБ).
MAX_BYTES_PER_TERRITORY: Final = 1024 * 1024


@dataclass(frozen=True, slots=True)
class LoadedDefinition:
    """Результат чтения: документ, признак восстановления и замечания."""

    document: ImlDocument
    path: Path
    recovered: bool = False
    issues: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Чтение прошло без ошибок (предупреждения допустимы)."""
        return not has_errors(self.issues)

    def definition(self, territory_id: str | None = None) -> ImlDefinition | None:
        """Определение территории; по умолчанию первая."""
        if territory_id is None:
            return self.document.definition_or_first()
        return self.document.definition(territory_id)


@dataclass(frozen=True, slots=True)
class SavedDefinition:
    """Результат записи: путь, резервная копия, размер и предупреждения."""

    path: Path
    backup: Path | None
    size: int
    issues: list[Issue] = field(default_factory=list)


def iml_path(directory: str | Path, name: str) -> Path:
    """Путь файла определения: ``<каталог>/<имя>.iml.json``."""
    return Path(directory) / f"{name}{IML_SUFFIX}"


def dump_definition(document: ImlDocument) -> str:
    """Канонический текст файла: UTF-8, ``\\n``, ключи по алфавиту."""
    payload = document.model_dump(by_alias=True, mode="json")
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"


def _read_payload(path: Path) -> dict[str, Any]:
    """Читает JSON-объект определения.

    Raises:
        ProjectNotFoundError: файла нет.
        ProjectFormatError: файл не читается или это не JSON-объект.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ProjectNotFoundError(f"файл определения не найден: {path}") from exc
    except OSError as exc:
        raise ProjectFormatError(f"не удалось прочитать {path}: {exc}") from exc

    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProjectFormatError(
            f"{path}: некорректный JSON, строка {exc.lineno}, позиция {exc.colno}: {exc.msg}"
        ) from exc

    if not isinstance(payload, dict):
        raise ProjectFormatError(f"{path}: ожидался JSON-объект")
    return payload


def _parse(path: Path) -> ImlDocument:
    """Читает и разбирает определение; ошибки — как ошибки формата."""
    payload = _read_payload(path)
    try:
        return parse_iml_payload(payload)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first.get("loc", ())) or "iml"
        raise ProjectFormatError(
            f"{path}: определение не соответствует схеме, поле {where}: {first.get('msg', '')}"
        ) from exc


def load_definition(
    path: str | Path,
    *,
    restore_from_backup: bool = True,
) -> LoadedDefinition:
    """Читает определение, при повреждении восстанавливая его из ``.bak``.

    Args:
        path: путь ``<имя>.iml.json``.
        restore_from_backup: перезаписывать ли повреждённый файл копией.

    Raises:
        ProjectNotFoundError: нет ни файла, ни резервной копии.
        ProjectFormatError: не читается ни файл, ни копия.
    """
    target = Path(path)
    try:
        document = _parse(target)
    except ProjectFormatError as exc:
        backup = target.with_name(target.name + BACKUP_SUFFIX)
        if not restore_from_backup or not backup.exists():
            raise
        document = _parse(backup)
        write_text_atomic(target, dump_definition(document), make_backup=False)
        return LoadedDefinition(
            document=document,
            path=target,
            recovered=True,
            issues=[
                issue(
                    IssueCode.INVALID_VALUE,
                    "iml.path",
                    f"файл определения повреждён ({exc}); восстановлен из {backup.name}",
                    severity=Severity.WARNING,
                ),
                *definition_issues(document),
            ],
        )
    return LoadedDefinition(document=document, path=target, issues=definition_issues(document))


def save_definition(
    document: ImlDocument,
    path: str | Path,
    *,
    make_backup: bool = True,
) -> SavedDefinition:
    """Записывает определение атомарно, сохраняя прежнюю версию в ``.bak``.

    Raises:
        OSError: запись невозможна; исходный файл при этом не изменён.
    """
    target = Path(path)
    text = dump_definition(document)
    backup = write_text_atomic(target, text, make_backup=make_backup)
    return SavedDefinition(
        path=target,
        backup=backup,
        size=len(text.encode("utf-8")),
        issues=definition_issues(document),
    )


def _territory_size(territory: Any) -> int:
    """Размер определения территории в байтах канонического JSON."""
    payload = territory.model_dump(by_alias=True, mode="json")
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, allow_nan=False)
    return len(text.encode("utf-8"))


def definition_issues(document: ImlDocument) -> list[Issue]:
    """Предупреждения лимитов: ключи и размер на территорию.

    Превышение не блокирует сохранение (TRD 16.10.4): замечание показывает
    окно, а решение остаётся за пользователем.
    """
    issues: list[Issue] = []
    for territory in document.territories:
        count = len(territory.entries)
        if count > MAX_KEYS_PER_TERRITORY:
            issues.append(
                issue(
                    IssueCode.INVALID_RANGE,
                    f"territories.{territory.territory_id}.entries",
                    f"ключей {count} больше лимита {MAX_KEYS_PER_TERRITORY}:"
                    " сохранение не блокируется",
                    severity=Severity.WARNING,
                )
            )
        size = _territory_size(territory)
        if size > MAX_BYTES_PER_TERRITORY:
            issues.append(
                issue(
                    IssueCode.INVALID_RANGE,
                    f"territories.{territory.territory_id}",
                    f"определение территории занимает {size} байт,"
                    f" лимит {MAX_BYTES_PER_TERRITORY}: сохранение не блокируется",
                    severity=Severity.WARNING,
                )
            )
    return issues


def check_nda_location(
    path: str | Path,
    *,
    nda: bool,
    roots: Iterable[str | Path] | None = None,
) -> list[Issue]:
    """Проверяет, что определение NDA-проекта лежит в защищённом каталоге."""
    if not nda or is_nda_path(path, roots):
        return []
    return [
        issue(
            IssueCode.INVALID_VALUE,
            "iml.path",
            f"определение NDA-проекта должно лежать в защищённом каталоге: {path} (NFR-SEC-02)",
        )
    ]


def definition_hash(definition: ImlDefinition | ImlDocument | ImlTerritory) -> str:
    """Хэш определения: тот же ``payload_hash``, что в окне ИМ.

    Принимает определение территории или файл модели целиком: хэш считается
    от содержимого, поэтому правка словаря не переписывает прежние
    экземпляры (FR-IML-06, TRD 16.10.6).
    """
    payload = definition.model_dump(by_alias=True, mode="json")
    return payload_hash(payload)


def read_iml_identity(
    project_path: str | Path,
    territory_id: str | None = None,
) -> dict[str, str]:
    """Идентификаторы словаря для ``runs.config_json`` (TRD 16.10.6).

    Возвращает ``territory_id``, ``iml_id`` и ``iml_hash`` территории; без
    файла определения или при ошибке чтения — пустой словарь: прогон важнее
    трассировки, и отсутствие словаря не блокирует запись журнала.
    """
    project = Path(project_path)
    path = iml_path(project.parent, project.stem)
    try:
        loaded = load_definition(path)
    except (ProjectNotFoundError, ProjectFormatError):
        return {}
    definition = (
        loaded.definition(territory_id)
        if territory_id is not None
        else loaded.document.definition_or_first()
    )
    if definition is None:
        return {}
    return {
        "territory_id": definition.territory_id,
        "iml_id": definition.iml_id,
        "iml_hash": definition_hash(definition),
    }
