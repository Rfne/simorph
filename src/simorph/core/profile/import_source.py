"""Источник импорта профиля: файл Симурфа или реестр заказчика (T3-01).

Мастер импорта показывает один и тот же экран для двух форматов, поэтому
разбор и приведение к профилю вынесены из интерфейса: ``load_import_source``
читает файл, определяет формат и отдаёт готовые территории-кандидаты.
Мастер только рисует их и передаёт отметки пользователя обратно в
``ImportSource.build``.

Форматы:

- профиль Симурфа (``schema_version`` + ``territories``) — территории
  берутся как есть, отметка фильтрует список;
- реестр заказчика (``customer-profile-registry``) — каждый профиль
  реестра конвертируется в территорию по ``field_map``.

Заказчик файла переносится целиком: имя, ``customer_id`` и регион. Для
реестра это единственный источник сведений о компании, иначе проект
остался бы с именем демо-заказчика.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from simorph.core.issues import Issue
from simorph.core.models.profile import CustomerSection, ProfileSection, TerritorySection
from simorph.core.profile.completeness import territory_completeness
from simorph.core.profile.importing import (
    ImportedProfile,
    UnknownField,
    import_profile_payload,
    parse_profile_json,
)
from simorph.core.profile.registry import (
    ProfileRegistry,
    is_registry_payload,
    parse_registry,
    registry_to_section,
)

__all__ = [
    "ImportEntry",
    "ImportKind",
    "ImportSource",
    "load_import_source",
    "load_import_source_text",
]

#: Формат файла импорта.
ImportKind = Literal["profile", "registry"]


@dataclass(frozen=True, slots=True)
class ImportEntry:
    """Территория-кандидат на вкладке «Территории»."""

    key: str
    title: str
    asset_type: str | None
    parameter_count: int
    kappa_text: str
    kappa_plus_text: str
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "title": self.title,
            "asset_type": self.asset_type,
            "parameter_count": self.parameter_count,
            "kappa": self.kappa_text,
            "kappa_plus": self.kappa_plus_text,
            "note": self.note,
        }


@dataclass(slots=True)
class ImportSource:
    """Разобранный файл импорта: профиль-кандидат и его территории."""

    path: Path
    kind: ImportKind
    section: ProfileSection
    entries: list[ImportEntry] = field(default_factory=list)
    unknown: list[UnknownField] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    registry: ProfileRegistry | None = None

    @property
    def customer(self) -> CustomerSection:
        """Заказчик из файла."""
        return self.section.customer

    @property
    def format_title(self) -> str:
        """Название формата для сводки мастера."""
        return "реестр профилей заказчика" if self.kind == "registry" else "профиль Симурфа"

    @property
    def territory_count(self) -> int:
        return len(self.section.territories)

    @property
    def parameter_count(self) -> int:
        return self.section.parameter_count

    def entry(self, key: str) -> ImportEntry | None:
        """Территория-кандидат по ключу."""
        for item in self.entries:
            if item.key == key:
                return item
        return None

    def build(self, selected: Sequence[str] | None = None) -> ProfileSection:
        """Профиль из отмеченных территорий; ``None`` — все территории."""
        if selected is None:
            return self.section
        keys = set(selected)
        territories = [item for item in self.section.territories if item.territory_id in keys]
        return self.section.model_copy(update={"territories": territories})


def load_import_source(path: str | Path) -> ImportSource:
    """Читает файл импорта и определяет его формат.

    Raises:
        OSError: файл не читается.
        ProjectError: JSON не разбирается или профиль не соответствует схеме.
    """
    target = Path(path)
    text = target.read_text(encoding="utf-8")
    return load_import_source_text(text, name=target.name, path=target)


def load_import_source_text(
    text: str,
    *,
    name: str = "profile.json",
    path: Path | None = None,
) -> ImportSource:
    """Разбирает текст файла импорта.

    Args:
        text: содержимое файла.
        name: имя файла для ``TerritorySection.source``.
        path: путь для отчёта; по умолчанию — ``name``.

    Raises:
        ProjectError: JSON не разбирается или профиль не соответствует схеме.
    """
    payload = parse_profile_json(text)
    target = path if path is not None else Path(name)
    if is_registry_payload(payload):
        registry = parse_registry(payload)
        section = registry_to_section(registry, source=name)
        source = ImportSource(
            path=target,
            kind="registry",
            section=section,
            issues=list(registry.issues),
            registry=registry,
        )
        source.entries = _registry_entries(source)
        return source

    imported: ImportedProfile = import_profile_payload(payload)
    source = ImportSource(
        path=target,
        kind="profile",
        section=imported.section,
        unknown=list(imported.unknown),
        issues=list(imported.issues),
    )
    source.entries = _profile_entries(source)
    return source


def _entry(territory: TerritorySection, *, note: str = "") -> ImportEntry:
    """Строка таблицы территорий с показателями полноты."""
    metrics = territory_completeness(territory)
    return ImportEntry(
        key=territory.territory_id,
        title=territory.display_name,
        asset_type=territory.asset_type,
        parameter_count=len(territory.parameters),
        kappa_text=metrics.kappa_text,
        kappa_plus_text=metrics.kappa_plus_text,
        note=note,
    )


def _profile_entries(source: ImportSource) -> list[ImportEntry]:
    """Территории файла профиля в порядке документа."""
    return [_entry(item, note=item.source or "") for item in source.section.territories]


def _registry_entries(source: ImportSource) -> list[ImportEntry]:
    """Территории из профилей реестра с исходными идентификаторами."""
    entries: list[ImportEntry] = []
    registry = source.registry
    for territory in source.section.territories:
        profile_id = str(territory.extra.get("registry_profile_id") or "")
        note_parts = [f"реестр {profile_id}"] if profile_id else []
        registry_size = _registry_size(territory)
        if registry_size is not None:
            note_parts.append(f"объектов {registry_size}")
        if registry is not None:
            profile = registry.profile(profile_id)
            hint = profile.prototype_hint if profile is not None else None
            if hint:
                note_parts.append(hint)
        entries.append(_entry(territory, note=" · ".join(note_parts)))
    return entries


def _registry_size(territory: TerritorySection) -> int | None:
    """Размер реестра объектов из параметра П-15."""
    for parameter in territory.parameters:
        if parameter.id == "П-15" and isinstance(parameter.value, (int, float)):
            return int(parameter.value)
    return None
