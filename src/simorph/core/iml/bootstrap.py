"""Автоматическое построение словаря из ``generation_values`` (T18-05, G18-04).

Если файла определения ещё нет, окно строит его само: по записи на каждый
ключ, который читает генератор. Такая запись получает правило ``derived``
и примечание «автоматически», потому что значение приходит из профиля без
правки пользователя.

Ключи, которые в генерацию не попадают, не исчезают: они становятся
записями ``manual`` с примечанием «не сопоставлено». Причина две — параметр
без класса (генератор его пропускает) и конфликт проекций, когда более
поздний параметр затирает значение раннего (например, enum затирает
числовую пару). Во втором случае ключ уже занят победителем, поэтому
проигравшая запись получает производный ключ ``<key>.2``: дефект профиля
виден в словаре, а не скрыт.

Ключ словаря подчиняется шаблону ``^[a-z][a-z0-9_.]*$`` (T18-02), а
проекции реальных профилей — нет: в эталонных ``agroforce`` и ``tatneft``
встречаются ``Q_max`` и ``TC-CMP-01``. Поэтому ключ записи нормализуется
(нижний регистр, недопустимые символы — подчёркивание), а исходное имя
проекции сохраняется в ``profile.projection``: раскладка читает значения по
нему, а словарь остаётся валидным по схеме.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Final

from simorph.core.iml.model import (
    AUTO_NOTE,
    UNMATCHED_NOTE,
    ImlDefinition,
    ImlEntry,
    ImlProfileLink,
    ImlTransform,
    iml_id_for,
)
from simorph.core.issues import Issue, IssueCode, Severity, issue
from simorph.core.models.profile import ProfileParameter, ProfileSection, TerritorySection
from simorph.core.world.layout import generation_values

__all__ = ["BootstrapResult", "bootstrap_definition", "normalize_key"]

#: С какого номера начинается производный ключ проигравшей записи.
_FIRST_ORDINAL: Final = 2

#: Символы, недопустимые в ключе словаря.
_KEY_JUNK: Final = re.compile(r"[^a-z0-9_.]+")


@dataclass(frozen=True, slots=True)
class BootstrapResult:
    """Итог построения: определение, счётчики и замечания о конфликтах."""

    definition: ImlDefinition
    matched: int = 0
    unmatched: int = 0
    issues: list[Issue] = field(default_factory=list)

    @property
    def entries(self) -> list[ImlEntry]:
        """Записи определения в порядке ключей."""
        return self.definition.entries


def _resolve_territory(
    profile: ProfileSection | TerritorySection,
    territory_id: str | None,
) -> TerritorySection | None:
    """Территория, для которой строится словарь."""
    if isinstance(profile, TerritorySection):
        return profile
    if territory_id is not None:
        return profile.territory(territory_id)
    active = profile.active_territories()
    if active:
        return active[0]
    return profile.territories[0] if profile.territories else None


def _link(parameter: ProfileParameter | None, projection: str) -> ImlProfileLink:
    """Ссылка на параметр профиля и ключ проекции."""
    if parameter is None:
        return ImlProfileLink(projection=projection)
    return ImlProfileLink.model_validate(
        {
            "parameter_id": parameter.id,
            "projection": projection,
            "class": parameter.klass,
        }
    )


def _derived_entry(key: str, projection: str, parameter: ProfileParameter | None) -> ImlEntry:
    """Запись для читаемого ключа: значение приходит из профиля."""
    return ImlEntry(
        key=key,
        profile=_link(parameter, projection),
        rule="derived",
        transform=ImlTransform(op="identity"),
        note=AUTO_NOTE,
    )


def _manual_entry(key: str, projection: str, parameter: ProfileParameter) -> ImlEntry:
    """Запись для несопоставленного ключа: только ручное размещение."""
    return ImlEntry(
        key=key,
        profile=_link(parameter, projection),
        rule="manual",
        note=UNMATCHED_NOTE,
    )


def _unique_key(base: str, taken: set[str]) -> str:
    """Свободный производный ключ ``<base>.2``, ``<base>.3``…"""
    ordinal = _FIRST_ORDINAL
    while f"{base}.{ordinal}" in taken:
        ordinal += 1
    return f"{base}.{ordinal}"


def normalize_key(projection: str) -> str:
    """Ключ словаря из имени проекции (T18-02, G18-04).

    Шаблон ``^[a-z][a-z0-9_.]*$`` не допускает заглавных букв и дефиса,
    поэтому ``Q_max`` становится ``q_max``, а ``TC-CMP-01`` — ``tc_cmp_01``.
    Исходное имя проекции не теряется: оно остаётся в
    ``profile.projection``, и генерация продолжает читать значение по нему.
    """
    cleaned = _KEY_JUNK.sub("_", projection.strip().lower())
    cleaned = re.sub(r"_{2,}", "_", cleaned).strip("_.")
    if not cleaned:
        return "key"
    if not cleaned[0].isascii() or not cleaned[0].isalpha():
        return f"key.{cleaned}"
    return cleaned


def bootstrap_definition(
    profile: ProfileSection | TerritorySection,
    *,
    territory_id: str | None = None,
    iml_id: str | None = None,
    source_profile_hash: str | None = None,
) -> BootstrapResult:
    """Строит определение из текущего ``generation_values`` территории.

    Args:
        profile: профиль проекта или одна территория.
        territory_id: какую территорию брать; по умолчанию первую активную.
        iml_id: идентификатор определения; по умолчанию — от территории и
            хэша профиля.
        source_profile_hash: хэш профиля, от которого построено определение.

    Returns:
        Определение с записями на все объявленные ключи: читаемые —
        ``derived``/«автоматически», остальные — ``manual``/«не сопоставлено».

    Raises:
        ValueError: в профиле нет территории.
    """
    territory = _resolve_territory(profile, territory_id)
    if territory is None:
        raise ValueError("в профиле нет территории для определения ИМ")

    values = generation_values(territory)
    declared: dict[str, list[ProfileParameter]] = {}
    for parameter in territory.parameters:
        for projection in parameter.projection:
            declared.setdefault(normalize_key(projection), []).append(parameter)

    entries: list[ImlEntry] = []
    issues: list[Issue] = []
    taken: set[str] = set()
    matched = 0
    unmatched = 0

    for projection in sorted(values):
        base = normalize_key(projection)
        key = base if base not in taken else _unique_key(base, taken)
        owners = declared.get(base, [])
        entries.append(_derived_entry(key, projection, owners[-1] if owners else None))
        taken.add(key)
        matched += 1
        for loser in owners[:-1]:
            unique = _unique_key(key, taken)
            entries.append(_manual_entry(unique, projection, loser))
            taken.add(unique)
            unmatched += 1
            issues.append(
                issue(
                    IssueCode.DUPLICATE_ID,
                    f"entries.{unique}.profile.projection",
                    f"ключ {projection!r}: параметр {loser.id!r} затирается более поздним"
                    " параметром и не участвует в генерации",
                    severity=Severity.WARNING,
                )
            )

    consumed = {normalize_key(projection) for projection in values}
    for key in sorted(set(declared) - consumed):
        for index, parameter in enumerate(declared[key]):
            unique = key if index == 0 and key not in taken else _unique_key(key, taken)
            projection = parameter.projection[0] if parameter.projection else key
            entries.append(_manual_entry(unique, projection, parameter))
            taken.add(unique)
            unmatched += 1
            issues.append(
                issue(
                    IssueCode.DANGLING_REFERENCE,
                    f"entries.{unique}.profile.parameter_id",
                    f"ключ {projection!r}: параметр {parameter.id!r} не попадает в генерацию",
                    severity=Severity.WARNING,
                )
            )

    definition = ImlDefinition(
        schema_version="1.0",
        iml_id=iml_id or iml_id_for(territory.territory_id, source_profile_hash),
        territory_id=territory.territory_id,
        source_profile_hash=source_profile_hash,
        entries=entries,
    )
    return BootstrapResult(
        definition=definition,
        matched=matched,
        unmatched=unmatched,
        issues=issues,
    )
