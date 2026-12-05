"""Импорт профиля заказчика (T3-01, FR-PRF-01).

Импорт не теряет данные: неизвестные поля раздела и параметра складываются
в ``extra`` и возвращаются на прежнее место при экспорте. Это важно для
анкет заказчика: файл часто содержит лишние колонки, и молча отбросить их
значит потерять сведения, которые ещё пригодятся.

Ошибка разбора JSON сообщает строку и колонку, а не только текст: редактор
по ней ставит курсор, CLI печатает позицию.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from simorph.core.errors import ProjectFormatError, ProjectValidationError
from simorph.core.issues import Issue, IssueCode, Severity, issue, issues_from_validation_error
from simorph.core.migrations import migrate_profile_payload
from simorph.core.models.profile import ProfileSection
from simorph.core.profile.schema import (
    SchemaIssue,
    unwrap_profile,
    validate_profile_payload,
)
from simorph.core.profile.spec import SPEC_BY_ID
from simorph.core.schema_version import CURRENT_VERSION

__all__ = [
    "ImportedProfile",
    "JsonPositionError",
    "UnknownField",
    "import_profile_payload",
    "import_profile_text",
    "parse_profile_json",
]

#: Поля раздела, известные схеме 1.1.
_SECTION_FIELDS = frozenset({"schema_version", "customer", "nda", "territories", "extra"})

#: Поля заказчика, известные схеме.
_CUSTOMER_FIELDS = frozenset({"display_name", "customer_id", "region", "inn", "extra"})

#: Поля территории, известные схеме.
_TERRITORY_FIELDS = frozenset(
    {
        "territory_id",
        "display_name",
        "asset_type",
        "source",
        "source_hash",
        "excluded",
        "excluded_at",
        "exclusion_reason",
        "parameters",
        "extra",
    }
)

#: Поля параметра, известные схеме (включая алиас ``class``).
_PARAMETER_FIELDS = frozenset(
    {
        "id",
        "block",
        "value",
        "range",
        "class",
        "klass",
        "target",
        "projection",
        "unit",
        "source",
        "comment",
        "extra",
    }
)


class JsonPositionError(ProjectFormatError):
    """JSON не разбирается; известны строка и колонка."""

    def __init__(self, message: str, *, line: int, column: int, position: int = 0) -> None:
        super().__init__(f"строка {line}, позиция {column}: {message}")
        self.message = message
        self.line = line
        self.column = column
        self.position = position


@dataclass(frozen=True, slots=True)
class UnknownField:
    """Неизвестное поле, сохранённое при импорте."""

    path: str
    name: str
    value: Any

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "name": self.name, "value": self.value}


@dataclass(slots=True)
class ImportedProfile:
    """Результат импорта: профиль, неизвестные поля и замечания."""

    section: ProfileSection
    unknown: list[UnknownField] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    @property
    def parameter_count(self) -> int:
        return self.section.parameter_count

    def report(self) -> dict[str, Any]:
        """Отчёт для CLI и журнала."""
        return {
            "customer": self.section.customer.display_name,
            "nda": self.section.nda,
            "territories": len(self.section.territories),
            "parameters": self.parameter_count,
            "unknown": [item.to_dict() for item in self.unknown],
            "issues": [item.to_dict() for item in self.issues],
        }


def parse_profile_json(text: str) -> dict[str, Any]:
    """Разбирает JSON профиля, сообщая строку и колонку ошибки.

    Raises:
        JsonPositionError: текст не является корректным JSON-объектом.
    """
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise JsonPositionError(
            exc.msg,
            line=exc.lineno,
            column=exc.colno,
            position=exc.pos,
        ) from exc
    if not isinstance(payload, dict):
        raise JsonPositionError("ожидался JSON-объект", line=1, column=1, position=0)
    return payload


def _unwrap(payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Снимает обёртку экспорта: ``{"schema_version", "hash", "profile"}``."""
    return unwrap_profile(payload)


def _schema_issue(item: SchemaIssue) -> Issue:
    """Переводит расхождение схемы в замечание импорта."""
    return Issue(
        code=item.code,
        path=item.pointer,
        message=item.message,
        severity=item.severity,
    )


def _split_unknown(
    payload: dict[str, Any],
    known: frozenset[str],
    *,
    path: str,
) -> tuple[dict[str, Any], dict[str, Any], list[UnknownField]]:
    """Делит объект на известные поля, ``extra`` и список неизвестных."""
    kept: dict[str, Any] = {}
    extra: dict[str, Any] = {}
    unknown: list[UnknownField] = []
    for name, value in payload.items():
        if name in known:
            if name == "extra" and isinstance(value, dict):
                extra.update(value)
            else:
                kept[name] = value
            continue
        extra[name] = value
        unknown.append(UnknownField(path=path, name=name, value=value))
    return kept, extra, unknown


def _unit_issues(parameters: list[dict[str, Any]], *, prefix: str) -> list[Issue]:
    """Единица измерения известного параметра должна совпадать со спекой."""
    issues: list[Issue] = []
    for index, parameter in enumerate(parameters):
        pid = parameter.get("id")
        spec = SPEC_BY_ID.get(pid) if isinstance(pid, str) else None
        if spec is None or spec.unit is None:
            continue
        unit = parameter.get("unit")
        if unit is not None and unit != spec.unit:
            issues.append(
                issue(
                    IssueCode.INVALID_VALUE,
                    f"{prefix}.{index}.unit",
                    f"единица {unit!r} не совпадает с профилем: ожидается {spec.unit!r}",
                    severity=Severity.WARNING,
                )
            )
    return issues


def _clean_parameters(
    raw_parameters: Any,
    *,
    path: str,
    unknown: list[UnknownField],
) -> list[dict[str, Any]]:
    """Делит параметры на известные поля и ``extra``, собирая неизвестные."""
    if not isinstance(raw_parameters, list):
        raise ProjectValidationError(
            "поле 'parameters' должно быть списком",
            issues=[
                issue(IssueCode.INVALID_TYPE, path, "ожидался список параметров"),
            ],
        )

    cleaned: list[dict[str, Any]] = []
    for index, item in enumerate(raw_parameters):
        if not isinstance(item, dict):
            raise ProjectValidationError(
                "параметр профиля должен быть объектом",
                issues=[
                    issue(
                        IssueCode.INVALID_TYPE,
                        f"{path}.{index}",
                        "ожидался объект параметра",
                    )
                ],
            )
        parameter, parameter_extra, parameter_unknown = _split_unknown(
            item,
            _PARAMETER_FIELDS,
            path=f"{path}.{index}",
        )
        if parameter_extra:
            parameter["extra"] = parameter_extra
        cleaned.append(parameter)
        unknown.extend(parameter_unknown)
    return cleaned


def import_profile_payload(payload: dict[str, Any], *, strict: bool = False) -> ImportedProfile:
    """Импортирует профиль из разобранного JSON.

    Принимает «голый» профиль и обёртку экспорта. Сначала файл проверяется
    по опубликованной JSON Schema выбранной версии (TRD 16.9.2): ошибки
    схемы импорт не выполняют. Неизвестные поля вне ``extra`` в мягком
    режиме сохраняются с предупреждением, а в строгом (``strict=True``) —
    отклоняются, как того требует контракт.

    Профиль 1.0 (плоский список ``parameters``) проходит ту же миграцию,
    что и проект: формат читается одним кодом, а не угадыванием полей.

    Raises:
        ProjectValidationError: профиль не соответствует схеме; замечания
            содержат JSON Pointer (``/territories/0/territory_id``).
    """
    schema_issues = validate_profile_payload(payload)
    blocking = [
        item
        for item in schema_issues
        if item.severity is Severity.ERROR or (strict and item.code is IssueCode.UNKNOWN_FIELD)
    ]
    if blocking:
        raise ProjectValidationError(
            "профиль не соответствует опубликованной схеме",
            issues=[_schema_issue(item) for item in blocking],
        )
    warnings = [_schema_issue(item) for item in schema_issues]

    inner, envelope = _unwrap(payload)
    if "territories" not in inner and "parameters" in inner:
        inner = migrate_profile_payload(inner)

    kept, section_extra, unknown = _split_unknown(inner, _SECTION_FIELDS, path="profile")
    # Анкета заказчика приходит без версии схемы: подставляем текущую.
    kept.setdefault("schema_version", CURRENT_VERSION)

    customer = kept.get("customer")
    if isinstance(customer, dict):
        cleaned_customer, customer_extra, customer_unknown = _split_unknown(
            customer,
            _CUSTOMER_FIELDS,
            path="customer",
        )
        if customer_extra:
            cleaned_customer["extra"] = customer_extra
        kept["customer"] = cleaned_customer
        unknown.extend(customer_unknown)

    raw_territories = kept.get("territories", [])
    if not isinstance(raw_territories, list):
        raise ProjectValidationError(
            "поле 'territories' должно быть списком",
            issues=[
                issue(IssueCode.INVALID_TYPE, "territories", "ожидался список территорий"),
            ],
        )

    cleaned_territories: list[dict[str, Any]] = []
    for index, item in enumerate(raw_territories):
        if not isinstance(item, dict):
            raise ProjectValidationError(
                "территория должна быть объектом",
                issues=[
                    issue(
                        IssueCode.INVALID_TYPE,
                        f"territories.{index}",
                        "ожидался объект территории",
                    )
                ],
            )
        territory, territory_extra, territory_unknown = _split_unknown(
            item,
            _TERRITORY_FIELDS,
            path=f"territories.{index}",
        )
        territory["parameters"] = _clean_parameters(
            territory.get("parameters", []),
            path=f"territories.{index}.parameters",
            unknown=unknown,
        )
        if territory_extra:
            territory["extra"] = territory_extra
        cleaned_territories.append(territory)
        unknown.extend(territory_unknown)

    if section_extra:
        kept["extra"] = section_extra
    kept["territories"] = cleaned_territories

    try:
        section = ProfileSection.model_validate(kept)
    except ValidationError as exc:
        raise ProjectValidationError(
            "профиль не прошёл проверку схемы",
            issues=issues_from_validation_error(exc),
        ) from exc

    issues: list[Issue] = [*warnings]
    for index, territory in enumerate(cleaned_territories):
        issues += _unit_issues(
            territory["parameters"],
            prefix=f"territories.{index}.parameters",
        )
    _ = envelope  # обёртка проверена на структуру, метаданные экспорта не импортируются
    return ImportedProfile(section=section, unknown=unknown, issues=issues)


def import_profile_text(text: str, *, strict: bool = False) -> ImportedProfile:
    """Импортирует профиль из текста JSON.

    Raises:
        JsonPositionError: текст не разбирается как JSON-объект.
        ProjectValidationError: профиль не соответствует схеме.
    """
    return import_profile_payload(parse_profile_json(text), strict=strict)
