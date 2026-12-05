"""Опубликованная JSON Schema профиля и валидация импорта (T14-01…T14-04).

Профиль — внешний контракт: файл приходит от заказчика или из реестра,
поэтому схема публикуется как документ и как машинно-проверяемый артефакт
(TRD 16.9). Схемы 1.0 и 1.1 генерируются из pydantic-моделей и лежат
в ``src/simorph/schemas``; те же файлы публикуются в ``schemas/`` и
``docs/schemas/``, поэтому изменить модель и забыть схему нельзя.

Валидация идёт по Draft 2020-12. Ошибка адресуется JSON Pointer
(``/territories/0/parameters/3/value``), поэтому редактор открывает нужное
поле, а CLI печатает адрес. Неизвестное поле вне ``extra`` — предупреждение
в мягком режиме и ошибка в строгом: политика «неизвестные поля не теряются»
сохраняется через ``extra`` (TRD 16.9.1).
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from pydantic import BaseModel, ConfigDict, Field

from simorph.core.issues import IssueCode, Severity
from simorph.core.models.profile import CustomerSection, ProfileParameter, ProfileSection
from simorph.core.schema_version import CURRENT_VERSION, SchemaVersion

__all__ = [
    "MAX_SCHEMA_ERRORS",
    "SCHEMA_DIR",
    "SCHEMA_FILES",
    "SCHEMA_VERSIONS",
    "LegacyProfileSection",
    "SchemaIssue",
    "build_profile_schema",
    "detect_version",
    "load_schema",
    "pointer_position",
    "schema_path",
    "unwrap_profile",
    "validate_profile_payload",
]

#: Версия плоского профиля: читается для старых файлов.
SCHEMA_VERSION_1_0: Final = "1.0"

#: Версии, для которых публикуется схема.
SCHEMA_VERSIONS: Final[tuple[str, ...]] = (SCHEMA_VERSION_1_0, CURRENT_VERSION)

#: Имя файла схемы для каждой версии.
SCHEMA_FILES: Final[dict[str, str]] = {
    SCHEMA_VERSION_1_0: f"profile-{SCHEMA_VERSION_1_0}.schema.json",
    CURRENT_VERSION: f"profile-{CURRENT_VERSION}.schema.json",
}

#: Каталог схем внутри пакета (входит в wheel через ``package-data``).
SCHEMA_DIR: Final = Path(__file__).resolve().parents[2] / "schemas"

#: Локальный ``$id``: сеть для проверки схемы не нужна.
SCHEMA_BASE_URL: Final = "https://simorph.local/schemas"

#: Больше ошибок не возвращается: список должен оставаться читаемым.
MAX_SCHEMA_ERRORS: Final = 50

#: Пробелы JSON между токенами.
_WHITESPACE: Final = " \t\r\n"

#: Экранированные символы строки JSON.
_ESCAPES: Final[dict[str, str]] = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}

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
    "minItems": IssueCode.INVALID_RANGE,
    "maxItems": IssueCode.INVALID_RANGE,
    "minLength": IssueCode.INVALID_RANGE,
    "maxLength": IssueCode.INVALID_RANGE,
    "pattern": IssueCode.INVALID_VALUE,
}


class LegacyProfileSection(BaseModel):
    """Профиль схемы 1.0 — только для опубликованной схемы и golden-тестов.

    Модель не участвует в импорте: файл 1.0 сразу уходит в миграцию. Она
    нужна, чтобы опубликованная схема 1.0 генерировалась из кода, а не
    переписывалась руками.
    """

    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        str_strip_whitespace=True,
    )

    schema_version: SchemaVersion
    customer: str | CustomerSection | None = None
    nda: bool = False
    parameters: list[ProfileParameter] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SchemaIssue:
    """Одно расхождение с опубликованной схемой."""

    code: IssueCode
    pointer: str
    schema_path: str
    message: str
    severity: Severity = Severity.ERROR

    @property
    def path(self) -> str:
        """Адрес для совместимости с замечаниями валидатора."""
        return self.pointer

    def to_dict(self) -> dict[str, str]:
        """Представление для JSON-вывода CLI."""
        return {
            "code": str(self.code),
            "pointer": self.pointer,
            "schema_path": self.schema_path,
            "message": self.message,
            "severity": str(self.severity),
        }


def schema_path(version: str) -> Path:
    """Путь опубликованной схемы версии внутри пакета."""
    return SCHEMA_DIR / SCHEMA_FILES[version]


def _require(schema: dict[str, Any], name: str) -> None:
    """Добавляет поле в список обязательных, не дублируя."""
    required = list(schema.get("required", []))
    if name not in required:
        required.append(name)
    schema["required"] = required


def _patch_parameter(parameter: dict[str, Any]) -> None:
    """Дополняет схему параметра правилами, которых нет в pydantic.

    - ``klass`` — второе имя поля ``class``: импорт принимает оба варианта;
    - ``oneOf`` — ровно одно из ``value``/``range`` не равно ``null``;
    - ``x-simorph-*`` — аннотации для документации, проверку не меняют.
    """
    properties: dict[str, Any] = parameter.setdefault("properties", {})
    class_schema = properties.get("class")
    if isinstance(class_schema, dict):
        if "klass" not in properties:
            properties["klass"] = copy.deepcopy(class_schema)
        class_schema["x-simorph-class"] = "класс параметра: C, E, M или N"
        properties["klass"]["x-simorph-class"] = "второе имя поля class"
    if "block" in properties:
        properties["block"]["x-simorph-block"] = "блок профиля A–J"
    if "projection" in properties:
        properties["projection"]["x-simorph-projection"] = "ключи векторов P_gen, P_sim, P_hw"
    parameter["oneOf"] = [
        {"required": ["value"], "properties": {"value": {"not": {"type": "null"}}}},
        {"required": ["range"], "properties": {"range": {"not": {"type": "null"}}}},
    ]


def build_profile_schema(version: str) -> dict[str, Any]:
    """Схема версии, готовая к публикации (Draft 2020-12).

    Источник истины — pydantic-модели: схема генерируется из них и только
    дополняется тем, что модель выразить не может (``const`` версии,
    ``oneOf`` у параметра, ``$id``). Этой же функцией пользуется тест
    синхронности, поэтому файл в репозитории не может разойтись с моделью.
    """
    if version not in SCHEMA_FILES:
        raise ValueError(f"нет опубликованной схемы версии {version!r}")
    model = ProfileSection if version == CURRENT_VERSION else LegacyProfileSection
    schema: dict[str, Any] = copy.deepcopy(model.model_json_schema(by_alias=True))
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = f"{SCHEMA_BASE_URL}/{SCHEMA_FILES[version]}"
    schema["title"] = f"simorph profile {version}"
    schema["description"] = (
        "Профиль заказчика simorph: заказчик и территории (1.1) "
        "или плоский список параметров (1.0)."
    )
    properties: dict[str, Any] = schema.setdefault("properties", {})
    properties["schema_version"] = {
        "const": version,
        "type": "string",
        "title": "Schema Version",
    }
    if version == CURRENT_VERSION:
        _require(schema, "territories")
    else:
        _require(schema, "parameters")
    definitions: dict[str, Any] = schema.get("$defs", {})
    parameter = definitions.get("ProfileParameter")
    if isinstance(parameter, dict):
        _patch_parameter(parameter)
    territory = definitions.get("TerritorySection")
    if isinstance(territory, dict):
        _require(territory, "parameters")
    return schema


@lru_cache(maxsize=len(SCHEMA_FILES))
def load_schema(version: str) -> dict[str, Any]:
    """Опубликованная схема версии; результат кэшируется и не меняется."""
    if version not in SCHEMA_FILES:
        raise ValueError(f"нет опубликованной схемы версии {version!r}")
    payload: dict[str, Any] = json.loads(schema_path(version).read_text(encoding="utf-8"))
    return payload


def unwrap_profile(payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Снимает обёртку экспорта: ``{"schema_version", "hash", "profile"}``."""
    inner = payload.get("profile")
    if isinstance(inner, dict) and (
        "export_version" in payload
        or "hash" in payload
        or "territories" in inner
        or "parameters" in inner
    ):
        envelope = {key: value for key, value in payload.items() if key != "profile"}
        return inner, envelope
    return payload, {}


def detect_version(payload: dict[str, Any]) -> tuple[str, bool]:
    """Версия схемы и признак «выбрана по структуре, а не по полю».

    Файл без ``schema_version`` встречается у анкет заказчика, поэтому это
    не ошибка: версия угадывается по наличию ``territories``/``parameters``,
    а импорт выдаёт предупреждение (TRD 16.9.1).
    """
    raw = payload.get("schema_version")
    if isinstance(raw, str):
        return raw, False
    if "territories" in payload:
        return CURRENT_VERSION, True
    if "parameters" in payload:
        return SCHEMA_VERSION_1_0, True
    return CURRENT_VERSION, True


def _escape(token: str) -> str:
    """Экранирование сегмента JSON Pointer (RFC 6901)."""
    return token.replace("~", "~0").replace("/", "~1")


def _pointer(parts: Iterable[str | int]) -> str:
    """JSON Pointer из сегментов пути."""
    return "".join(f"/{_escape(str(part))}" for part in parts)


def _code_for(error: ValidationError) -> IssueCode:
    return _SCHEMA_CODES.get(str(error.validator), IssueCode.INVALID_VALUE)


def _expand_error(error: ValidationError) -> list[SchemaIssue]:
    """Замечания по ошибке схемы: по одному на отсутствующее или лишнее поле."""
    base = _pointer(error.absolute_path)
    schema_pointer = _pointer(error.absolute_schema_path)

    if error.validator == "required" and isinstance(error.instance, dict):
        declared = error.validator_value
        if isinstance(declared, list):
            missing = [str(name) for name in declared if name not in error.instance]
            if missing:
                return [
                    SchemaIssue(
                        code=IssueCode.MISSING_FIELD,
                        pointer=f"{base}/{_escape(name)}",
                        schema_path=schema_pointer,
                        message=f"обязательное поле {name!r} отсутствует",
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
                SchemaIssue(
                    code=IssueCode.UNKNOWN_FIELD,
                    pointer=f"{base}/{_escape(name)}",
                    schema_path=schema_pointer,
                    message=f"лишнее поле {name!r} вне extra",
                    severity=Severity.WARNING,
                )
                for name in unknown
            ]

    return [
        SchemaIssue(
            code=_code_for(error),
            pointer=base,
            schema_path=schema_pointer,
            message=error.message,
        )
    ]


def validate_profile_payload(
    payload: dict[str, Any],
    *,
    max_errors: int = MAX_SCHEMA_ERRORS,
) -> list[SchemaIssue]:
    """Проверяет профиль по опубликованной схеме выбранной версии.

    Принимает и «голый» профиль, и обёртку экспорта. Версия берётся из
    ``schema_version``, а при его отсутствии — из структуры файла; тогда
    первым в списке идёт предупреждение. Неизвестные поля вне ``extra``
    помечаются предупреждением, остальные расхождения — ошибкой.

    Returns:
        Не более ``max_errors`` расхождений; пустой список — файл валиден.
    """
    inner, _envelope = unwrap_profile(payload)
    version, guessed = detect_version(inner)
    if version not in SCHEMA_FILES:
        return [
            SchemaIssue(
                code=IssueCode.UNKNOWN_VERSION,
                pointer="/schema_version",
                schema_path="/properties/schema_version",
                message=f"версия схемы {version!r} не поддерживается",
            )
        ]

    candidate = dict(inner)
    if guessed:
        candidate["schema_version"] = version
    validator = Draft202012Validator(load_schema(version))
    errors = sorted(
        validator.iter_errors(candidate),
        key=lambda item: (tuple(str(part) for part in item.absolute_path), str(item.validator)),
    )
    issues: list[SchemaIssue] = []
    if guessed:
        issues.append(
            SchemaIssue(
                code=IssueCode.UNKNOWN_VERSION,
                pointer="/schema_version",
                schema_path="/properties/schema_version",
                message=f"версия не указана: схема {version} выбрана по структуре файла",
                severity=Severity.WARNING,
            )
        )
    expanded: list[SchemaIssue] = []
    seen: set[tuple[str, str, str]] = set()
    for error in errors:
        for item in _expand_error(error):
            key = (item.pointer, str(item.code), item.message)
            if key in seen:
                continue
            seen.add(key)
            expanded.append(item)
        if len(expanded) >= max_errors:
            break
    return [*issues, *expanded[:max_errors]]


# --- позиция поля в тексте ------------------------------------------------


def _split_pointer(pointer: str) -> list[str] | None:
    """Сегменты JSON Pointer; ``None`` для некорректного указателя."""
    if pointer in {"", "/"}:
        return []
    if not pointer.startswith("/"):
        return None
    return [part.replace("~1", "/").replace("~0", "~") for part in pointer.split("/")[1:]]


def _skip_ws(text: str, index: int) -> int:
    while index < len(text) and text[index] in _WHITESPACE:
        index += 1
    return index


def _scan_string(text: str, index: int) -> tuple[str, int]:
    """Читает строку JSON начиная с открывающей кавычки."""
    index += 1
    chars: list[str] = []
    while index < len(text):
        char = text[index]
        if char == '"':
            return "".join(chars), index + 1
        if char == "\\" and index + 1 < len(text):
            escape = text[index + 1]
            if escape == "u" and index + 5 < len(text):
                try:
                    chars.append(chr(int(text[index + 2 : index + 6], 16)))
                except ValueError:
                    chars.append(escape)
                index += 6
                continue
            chars.append(_ESCAPES.get(escape, escape))
            index += 2
            continue
        chars.append(char)
        index += 1
    return "".join(chars), index


def _scan_value(
    text: str,
    index: int,
    path: list[str],
    target: list[str],
) -> tuple[int | None, int]:
    """Ищет значение по пути; возвращает (позиция, индекс за значением)."""
    index = _skip_ws(text, index)
    if path == target:
        return (index if index < len(text) else None), index
    if index >= len(text):
        return None, index
    char = text[index]
    if char == "{":
        return _scan_object(text, index + 1, path, target)
    if char == "[":
        return _scan_array(text, index + 1, path, target)
    if char == '"':
        _value, end = _scan_string(text, index)
        return None, end
    end = index
    while end < len(text) and text[end] not in ",]} \t\r\n":
        end += 1
    return None, end


def _scan_object(
    text: str,
    index: int,
    path: list[str],
    target: list[str],
) -> tuple[int | None, int]:
    index = _skip_ws(text, index)
    if index < len(text) and text[index] == "}":
        return None, index + 1
    while index < len(text):
        index = _skip_ws(text, index)
        if index >= len(text) or text[index] != '"':
            return None, index
        key, index = _scan_string(text, index)
        index = _skip_ws(text, index)
        if index < len(text) and text[index] == ":":
            index += 1
        found, index = _scan_value(text, index, [*path, key], target)
        if found is not None:
            return found, index
        index = _skip_ws(text, index)
        if index < len(text) and text[index] == ",":
            index += 1
            continue
        if index < len(text) and text[index] == "}":
            return None, index + 1
        return None, index
    return None, index


def _scan_array(
    text: str,
    index: int,
    path: list[str],
    target: list[str],
) -> tuple[int | None, int]:
    index = _skip_ws(text, index)
    if index < len(text) and text[index] == "]":
        return None, index + 1
    position = 0
    while index < len(text):
        found, index = _scan_value(text, index, [*path, str(position)], target)
        if found is not None:
            return found, index
        position += 1
        index = _skip_ws(text, index)
        if index < len(text) and text[index] == ",":
            index += 1
            continue
        if index < len(text) and text[index] == "]":
            return None, index + 1
        return None, index
    return None, index


def pointer_position(text: str, pointer: str) -> tuple[int, int] | None:
    """Строка и колонка значения по JSON Pointer (нумерация с единицы).

    Возвращает ``None``, если путь в тексте не найден: например, адрес
    ссылается на отсутствующее обязательное поле.
    """
    target = _split_pointer(pointer)
    if target is None:
        return None
    found, _end = _scan_value(text, 0, [], target)
    if found is None:
        return None
    line = text.count("\n", 0, found) + 1
    column = found - text.rfind("\n", 0, found)
    return line, column
