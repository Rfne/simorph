"""Опубликованная схема определения ИМ ``iml-1.0`` (T18-03, G18-01).

Схема генерируется из pydantic-моделей :mod:`simorph.core.iml.model` и
дополняется только тем, что модель выразить не может (``$id``, заголовок).
Тот же файл публикуется в ``src/simorph/schemas``, ``schemas/`` и
``docs/schemas/``, поэтому изменить модель и забыть схему нельзя.

Корень схемы — ``anyOf`` двух форм: файл с ``territories[]`` и определение
одной территории (пример TRD 16.10.2). В обеих формах
``additionalProperties: false``: неизвестное поле не теряется молча, а
отклоняется — для этого у каждого объекта есть ``extra``.
"""

from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from simorph.core.iml.model import IML_SCHEMA_VERSION, ImlDocument, ImlPayload, ImlTerritory
from simorph.core.issues import Issue, IssueCode, issue
from simorph.core.profile.schema import MAX_SCHEMA_ERRORS, SCHEMA_BASE_URL, SCHEMA_DIR

__all__ = [
    "IML_SCHEMA_FILE",
    "IML_SCHEMA_ID",
    "IML_SCHEMA_VERSION",
    "build_iml_schema",
    "iml_schema_path",
    "load_iml_schema",
    "parse_iml_payload",
    "validate_iml_payload",
]

#: Имя файла схемы внутри пакета.
IML_SCHEMA_FILE: Final = f"iml-{IML_SCHEMA_VERSION}.schema.json"

#: Локальный ``$id``: сеть для проверки не нужна.
IML_SCHEMA_ID: Final = f"{SCHEMA_BASE_URL}/{IML_SCHEMA_FILE}"

#: Класс замечания по проверяющему ключевику схемы.
_SCHEMA_CODES: Final[dict[str, IssueCode]] = {
    "required": IssueCode.MISSING_FIELD,
    "additionalProperties": IssueCode.UNKNOWN_FIELD,
    "type": IssueCode.INVALID_TYPE,
    "enum": IssueCode.INVALID_VALUE,
    "const": IssueCode.UNKNOWN_VERSION,
    "oneOf": IssueCode.INVALID_VALUE,
    "anyOf": IssueCode.INVALID_TYPE,
    "minimum": IssueCode.INVALID_RANGE,
    "maximum": IssueCode.INVALID_RANGE,
    "exclusiveMinimum": IssueCode.INVALID_RANGE,
    "exclusiveMaximum": IssueCode.INVALID_RANGE,
    "minItems": IssueCode.INVALID_RANGE,
    "maxItems": IssueCode.INVALID_RANGE,
    "minLength": IssueCode.INVALID_RANGE,
    "maxLength": IssueCode.INVALID_RANGE,
    "pattern": IssueCode.INVALID_VALUE,
}


def iml_schema_path() -> Path:
    """Путь опубликованной схемы внутри пакета."""
    return SCHEMA_DIR / IML_SCHEMA_FILE


def build_iml_schema() -> dict[str, Any]:
    """Схема определения, готовая к публикации (Draft 2020-12).

    Источник истины — модели: схема генерируется из них, поэтому тест
    синхронности сравнивает файл с этой функцией, а не с руками
    написанным JSON.
    """
    schema: dict[str, Any] = copy.deepcopy(ImlPayload.model_json_schema(by_alias=True))
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = IML_SCHEMA_ID
    schema["title"] = f"simorph iml {IML_SCHEMA_VERSION}"
    schema["description"] = (
        "Определение имитационной модели: словарь ключей «элемент профиля →"
        " элемент мира» с правилами, преобразованиями и динамикой."
    )
    return schema


@lru_cache(maxsize=1)
def load_iml_schema() -> dict[str, Any]:
    """Опубликованная схема определения; результат кэшируется."""
    payload: dict[str, Any] = json.loads(iml_schema_path().read_text(encoding="utf-8"))
    return payload


def _path(parts: Any) -> str:
    """Путь к полю в записи вида ``territories.0.entries.2.rule``."""
    segments = [str(part) for part in parts]
    return ".".join(segments) if segments else "iml"


def _expand_error(error: ValidationError) -> list[Issue]:
    """Замечания по ошибке схемы: по одному на отсутствующее или лишнее поле."""
    base = _path(error.absolute_path)
    prefix = "" if base == "iml" else f"{base}."

    if error.validator == "required" and isinstance(error.instance, dict):
        declared = error.validator_value
        if isinstance(declared, list):
            missing = [str(name) for name in declared if name not in error.instance]
            if missing:
                return [
                    issue(
                        IssueCode.MISSING_FIELD,
                        f"{prefix}{name}",
                        f"обязательное поле {name!r} отсутствует",
                    )
                    for name in missing
                ]

    if error.validator == "additionalProperties" and isinstance(error.instance, dict):
        allowed: set[Any] = set()
        if isinstance(error.schema, dict):
            allowed = set(error.schema.get("properties", {}))
        unknown = [name for name in error.instance if name not in allowed]
        if unknown:
            return [
                issue(
                    IssueCode.UNKNOWN_FIELD,
                    f"{prefix}{name}",
                    f"лишнее поле {name!r} вне extra",
                )
                for name in unknown
            ]

    return [
        issue(
            _SCHEMA_CODES.get(str(error.validator), IssueCode.INVALID_VALUE),
            base,
            error.message,
        )
    ]


def _flatten(error: ValidationError, depth: int = 0) -> list[Issue]:
    """Разворачивает ``anyOf``: полезнее ошибки ветки, а не «не подходит»."""
    if error.validator in {"anyOf", "oneOf"} and error.context and depth < 2:
        nested: list[Issue] = []
        for item in error.context:
            nested.extend(_flatten(item, depth + 1))
        return nested
    return _expand_error(error)


def validate_iml_payload(
    payload: dict[str, Any],
    *,
    max_errors: int = MAX_SCHEMA_ERRORS,
) -> list[Issue]:
    """Проверяет определение по опубликованной схеме ``iml-1.0``.

    Args:
        payload: JSON-объект определения в любой из двух допустимых форм.
        max_errors: сколько замечаний вернуть максимум.

    Returns:
        Список расхождений; пустой список — документ валиден. Лишнее поле
        вне ``extra`` — ошибка, а не предупреждение: файл отклоняется.
    """
    validator = Draft202012Validator(load_iml_schema())
    errors = sorted(
        validator.iter_errors(payload),
        key=lambda item: (tuple(str(part) for part in item.absolute_path), str(item.validator)),
    )
    issues: list[Issue] = []
    seen: set[tuple[str, str, str]] = set()
    for error in errors:
        for item in _flatten(error):
            key = (item.path, str(item.code), item.message)
            if key in seen:
                continue
            seen.add(key)
            issues.append(item)
        if len(issues) >= max_errors:
            break
    return issues[:max_errors]


def parse_iml_payload(payload: dict[str, Any]) -> ImlDocument:
    """Приводит обе формы к документу с ``territories[]``.

    Raises:
        pydantic.ValidationError: документ не соответствует моделям.
    """
    root = ImlPayload.model_validate(payload).root
    if isinstance(root, ImlDocument):
        return root
    territory = ImlTerritory(
        territory_id=root.territory_id,
        source_profile_hash=root.source_profile_hash,
        entries=list(root.entries),
        rules=list(root.rules),
        extra=dict(root.extra),
    )
    return ImlDocument(
        schema_version=root.schema_version,
        iml_id=root.iml_id,
        territories=[territory],
    )
