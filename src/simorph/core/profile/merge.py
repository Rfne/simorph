"""Слияние профилей одного заказчика (T15-01…T15-04, TRD 16.3.2).

Слияние выполняется при импорте второго и последующих файлов в открытый
проект. Заказчик считается тем же, если после нормализации совпал
``display_name`` **и** хотя бы одно подтверждающее поле: ``customer_id``,
``inn`` или ``region``. Совпадение только по имени требует явного
подтверждения, а различающееся подтверждающее поле запрещает слияние:
молчаливое объединение двух организаций недопустимо.

Территории добавляются в конец списка и получают свободные ``territory_id``
(``T-01``, ``T-02``, …). Существующие идентификаторы не меняются никогда:
на них ссылаются сцены, прогоны и артефакты. Совпадение территории
определяется нормализованными ``display_name`` и ``source``; исход
конфликта («Заменить», «Переименовать», «Пропустить») выбирает
пользователь — здесь он приходит явно, поэтому правило проверяемо тестом.

NDA-профиль нельзя слить с открытым: флаг обязан совпадать (FR-PRF-08,
NFR-SEC-02). Параметры внутри территории не сливаются по одному —
территория атомарна, иначе классы C/E и проекция могут разойтись.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Final, Literal

from simorph.core.errors import ProjectError
from simorph.core.issues import Issue, IssueCode, Severity, issue
from simorph.core.models.profile import (
    CustomerSection,
    ProfileSection,
    TerritorySection,
)

__all__ = [
    "CONFIRM_FIELDS",
    "ConflictAction",
    "CustomerMatch",
    "MergeConflictError",
    "MergeError",
    "MergeResult",
    "TerritoryConflict",
    "match_customer",
    "merge_profiles",
    "next_territory_id",
    "normalize_name",
    "normalize_value",
    "territory_key",
    "unique_display_name",
]

#: Подтверждающие поля заказчика: хотя бы одно должно совпасть.
CONFIRM_FIELDS: Final[tuple[str, ...]] = ("customer_id", "inn", "region")

#: Исход конфликта территории.
ConflictAction = Literal["replace", "rename", "skip"]

#: Кавычки, которые унифицируются при нормализации.
_QUOTES: Final = str.maketrans(
    {
        "«": '"',
        "»": '"',
        "“": '"',
        "”": '"',
        "„": '"',
        "‟": '"',
        "‘": "'",
        "’": "'",
        "‚": "'",
    }
)

#: Многократные пробелы и неразрывные пробелы.
_SPACES: Final = re.compile(r"\s+")


def normalize_name(text: str | None) -> str:
    """Нормализация имени для сравнения: регистр, пробелы и кавычки.

    Обрезка, приведение регистра (``casefold`` работает и с кириллицей),
    сжатие внутренних пробелов и унификация кавычек. Пунктуация значима:
    «АО «Ромашка»» и «АО Ромашка» — разные заказчики, пока не совпало
    подтверждающее поле.
    """
    if text is None:
        return ""
    unified = str(text).translate(_QUOTES).casefold()
    return _SPACES.sub(" ", unified).strip()


def normalize_value(name: str, value: Any) -> str:
    """Нормализация подтверждающего поля.

    ИНН сравнивается по цифрам: пробелы, дефисы и точки в анкетах
    встречаются, но к организации не относятся.
    """
    if value is None:
        return ""
    text = str(value)
    if name == "inn":
        digits = "".join(char for char in text if char.isdigit())
        return digits or normalize_name(text)
    return normalize_name(text)


@dataclass(frozen=True, slots=True)
class CustomerMatch:
    """Результат сравнения заказчиков по правилу 16.3.2.

    ``status``: ``match`` — слияние разрешено; ``confirm`` — совпало только
    имя, нужно подтверждение; ``conflict`` — подтверждающее поле различается;
    ``different`` — различается имя.
    """

    status: Literal["match", "confirm", "conflict", "different"]
    matching: tuple[str, ...] = ()
    conflicting: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()

    @property
    def allowed(self) -> bool:
        """Слияние разрешено без вопросов."""
        return self.status == "match"

    @property
    def needs_confirmation(self) -> bool:
        return self.status == "confirm"

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "matching": list(self.matching),
            "conflicting": list(self.conflicting),
            "missing": list(self.missing),
        }


def _field_value(customer: CustomerSection, name: str) -> Any:
    return getattr(customer, name)


def match_customer(existing: CustomerSection, incoming: CustomerSection) -> CustomerMatch:
    """Сравнивает заказчиков по имени и подтверждающим полям."""
    if normalize_name(existing.display_name) != normalize_name(incoming.display_name):
        return CustomerMatch(status="different")

    matching: list[str] = []
    conflicting: list[str] = []
    missing: list[str] = []
    for name in CONFIRM_FIELDS:
        left = normalize_value(name, _field_value(existing, name))
        right = normalize_value(name, _field_value(incoming, name))
        if not left or not right:
            missing.append(name)
            continue
        if left == right:
            matching.append(name)
        else:
            conflicting.append(name)

    if conflicting:
        return CustomerMatch(
            status="conflict",
            matching=tuple(matching),
            conflicting=tuple(conflicting),
        )
    if matching:
        return CustomerMatch(status="match", matching=tuple(matching))
    return CustomerMatch(status="confirm", missing=tuple(missing))


def next_territory_id(section: ProfileSection) -> str:
    """Свободный идентификатор вида ``T-01``, не занятый в профиле."""
    used = {item.territory_id for item in section.territories}
    number = 1
    while f"T-{number:02d}" in used:
        number += 1
    return f"T-{number:02d}"


def territory_key(territory: TerritorySection) -> tuple[str, str]:
    """Ключ совпадения территории: нормализованные имя и источник."""
    return normalize_name(territory.display_name), normalize_name(territory.source)


def unique_display_name(section: ProfileSection, name: str) -> str:
    """Свободное имя территории: «Имя (2)», «Имя (3)», …"""
    used = {normalize_name(item.display_name) for item in section.territories}
    if normalize_name(name) not in used:
        return name
    number = 2
    while normalize_name(f"{name} ({number})") in used:
        number += 1
    return f"{name} ({number})"


@dataclass(frozen=True, slots=True)
class TerritoryConflict:
    """Совпадение импортируемой территории с существующей."""

    incoming_index: int
    territory_id: str
    display_name: str
    source: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "incoming_index": self.incoming_index,
            "territory_id": self.territory_id,
            "display_name": self.display_name,
            "source": self.source,
        }


@dataclass(slots=True)
class MergeResult:
    """Итог слияния: новый профиль и что именно произошло."""

    section: ProfileSection
    match: CustomerMatch
    added: list[str] = field(default_factory=list)
    replaced: list[str] = field(default_factory=list)
    renamed: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        """Профиль изменился: сцены затронутых территорий нужно пометить stale."""
        return bool(self.added or self.replaced or self.renamed)

    @property
    def affected_territory_ids(self) -> list[str]:
        """Территории, которых коснулось слияние."""
        return [*self.added, *self.replaced, *self.renamed]

    def to_dict(self) -> dict[str, Any]:
        return {
            "match": self.match.to_dict(),
            "added": list(self.added),
            "replaced": list(self.replaced),
            "renamed": list(self.renamed),
            "skipped": list(self.skipped),
            "changed": self.changed,
            "issues": [item.to_dict() for item in self.issues],
        }


class MergeError(ProjectError):
    """Слияние запрещено: разные заказчики, NDA или нет подтверждения."""

    def __init__(
        self,
        message: str,
        *,
        match: CustomerMatch | None = None,
        issues: list[Issue] | None = None,
    ) -> None:
        super().__init__(message)
        self.match = match
        self.issues = issues or []


class MergeConflictError(MergeError):
    """Есть конфликты территорий, требующие выбора пользователя."""

    def __init__(self, conflicts: list[TerritoryConflict]) -> None:
        super().__init__(
            "территории уже есть в проекте: выберите «Заменить», «Переименовать» или «Пропустить»",
            issues=[
                issue(
                    IssueCode.DUPLICATE_ID,
                    f"profile.territories.{item.territory_id}",
                    f"территория {item.display_name!r} уже есть в проекте",
                    severity=Severity.WARNING,
                )
                for item in conflicts
            ],
        )
        self.conflicts = conflicts


def _check_nda(section: ProfileSection, incoming: ProfileSection) -> list[Issue]:
    """NDA-профиль нельзя слить с открытым (FR-PRF-08, NFR-SEC-02)."""
    if section.nda == incoming.nda:
        return []
    return [
        issue(
            IssueCode.INVALID_VALUE,
            "profile.nda",
            "NDA-профиль нельзя слить с открытым: флаг nda различается",
        )
    ]


def _conflicts(
    section: ProfileSection,
    incoming: ProfileSection,
) -> list[TerritoryConflict]:
    """Совпадения импортируемых территорий с существующими."""
    existing = {territory_key(item): item for item in section.territories}
    found: list[TerritoryConflict] = []
    for index, territory in enumerate(incoming.territories):
        twin = existing.get(territory_key(territory))
        if twin is None:
            continue
        found.append(
            TerritoryConflict(
                incoming_index=index,
                territory_id=twin.territory_id,
                display_name=territory.display_name,
                source=territory.source,
            )
        )
    return found


def merge_profiles(
    section: ProfileSection,
    incoming: ProfileSection,
    *,
    confirm_name_only: bool = False,
    resolutions: dict[int, ConflictAction] | None = None,
    on_conflict: ConflictAction | None = None,
    rename: dict[int, str] | None = None,
) -> MergeResult:
    """Сливает профиль импортируемого файла в открытый проект.

    Args:
        section: профиль открытого проекта.
        incoming: профиль из импортируемого файла.
        confirm_name_only: пользователь подтвердил слияние по одному имени.
        resolutions: исход конфликта по индексу импортируемой территории.
        on_conflict: исход по умолчанию для неразрешённых конфликтов.
        rename: имена для исхода «Переименовать» по индексу территории.

    Raises:
        MergeError: заказчики различаются, NDA не совпадает или нет
            подтверждения совпадения только по имени.
        MergeConflictError: есть конфликты территорий без выбора.
    """
    nda_issues = _check_nda(section, incoming)
    if nda_issues:
        raise MergeError(nda_issues[0].message, issues=nda_issues)

    match = match_customer(section.customer, incoming.customer)
    if match.status == "different":
        raise MergeError(
            "заказчики различаются: создайте отдельный проект",
            match=match,
            issues=[
                issue(
                    IssueCode.INVALID_VALUE,
                    "profile.customer.display_name",
                    f"имя заказчика {incoming.customer.display_name!r} не совпадает"
                    f" с {section.customer.display_name!r}",
                )
            ],
        )
    if match.status == "conflict":
        fields = ", ".join(match.conflicting)
        raise MergeError(
            f"заказчик совпал по имени, но различается подтверждающее поле: {fields}",
            match=match,
            issues=[
                issue(
                    IssueCode.INVALID_VALUE,
                    f"profile.customer.{name}",
                    f"поле {name!r} различается у заказчиков",
                )
                for name in match.conflicting
            ],
        )
    if match.status == "confirm" and not confirm_name_only:
        missing = ", ".join(match.missing) or "customer_id, inn, region"
        raise MergeError(
            "совпало только имя заказчика: нужно подтверждение",
            match=match,
            issues=[
                issue(
                    IssueCode.INVALID_VALUE,
                    "profile.customer.display_name",
                    f"нет подтверждающих метаданных: {missing}",
                    severity=Severity.WARNING,
                )
            ],
        )

    conflicts = _conflicts(section, incoming)
    unresolved = [
        item
        for item in conflicts
        if item.incoming_index not in (resolutions or {}) and on_conflict is None
    ]
    if unresolved:
        raise MergeConflictError(unresolved)

    territories = list(section.territories)
    by_id = {item.territory_id: index for index, item in enumerate(territories)}
    result = MergeResult(section=section, match=match)

    for index, territory in enumerate(incoming.territories):
        conflict = next((item for item in conflicts if item.incoming_index == index), None)
        action: ConflictAction | None = None
        if conflict is not None:
            action = (resolutions or {}).get(index, on_conflict)
        if action == "skip":
            result.skipped.append(conflict.territory_id if conflict else territory.territory_id)
            continue
        if action == "replace" and conflict is not None:
            position = by_id[conflict.territory_id]
            replacement = territory.model_copy(
                update={
                    "territory_id": conflict.territory_id,
                    "excluded": False,
                    "excluded_at": None,
                    "exclusion_reason": None,
                }
            )
            territories[position] = replacement
            result.replaced.append(conflict.territory_id)
            continue

        display_name = territory.display_name
        if action == "rename":
            display_name = (rename or {}).get(index) or unique_display_name(
                section.model_copy(update={"territories": territories}),
                territory.display_name,
            )
        new_id = next_territory_id(section.model_copy(update={"territories": territories}))
        territories.append(
            territory.model_copy(
                update={
                    "territory_id": new_id,
                    "display_name": display_name,
                    "excluded": False,
                    "excluded_at": None,
                    "exclusion_reason": None,
                }
            )
        )
        if action == "rename":
            result.renamed.append(new_id)
        else:
            result.added.append(new_id)

    merged = section.model_copy(update={"territories": territories})
    result.section = merged
    if not result.changed:
        result.issues.append(
            issue(
                IssueCode.INVALID_VALUE,
                "profile.territories",
                "слияние не изменило профиль: все территории пропущены",
                severity=Severity.WARNING,
            )
        )
    return result
