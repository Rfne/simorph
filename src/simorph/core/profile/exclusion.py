"""Исключение и возврат территории (T15-05, TRD 16.3.3).

Исключение — мягкое удаление: территория остаётся в файле проекта вместе
с параметрами, чтобы её можно было вернуть и чтобы прошлые прогоны
оставались прослеживаемыми. Меняются только ``excluded``, ``excluded_at``
и ``exclusion_reason``; дату ставит функция (или вызывающий код), поэтому
она всегда осознанная.

Возврат снимает признак и обнуляет дату с причиной — это делает тот же
валидатор модели. Сцена территории при исключении и возврате переходит
в ``stale``: раскладка пересобирается изменившимся набором территорий.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from simorph.core.errors import ProjectError
from simorph.core.models.profile import ProfileSection, TerritorySection

__all__ = [
    "ExclusionResult",
    "TerritoryNotFoundError",
    "exclude_territory",
    "restore_territory",
]


class TerritoryNotFoundError(ProjectError):
    """Территории с таким идентификатором нет в профиле."""


@dataclass(slots=True)
class ExclusionResult:
    """Итог исключения или возврата: новый профиль и изменённая территория."""

    section: ProfileSection
    territory: TerritorySection
    excluded: bool
    issues: list[object] = field(default_factory=list)

    @property
    def territory_id(self) -> str:
        return self.territory.territory_id


def _replace(section: ProfileSection, territory: TerritorySection) -> ProfileSection:
    """Заменяет территорию по идентификатору, сохраняя порядок."""
    territories = [
        territory if item.territory_id == territory.territory_id else item
        for item in section.territories
    ]
    return section.model_copy(update={"territories": territories})


def _find(section: ProfileSection, territory_id: str) -> TerritorySection:
    territory = section.territory(territory_id)
    if territory is None:
        raise TerritoryNotFoundError(f"территория {territory_id!r} не найдена в профиле")
    return territory


def exclude_territory(
    section: ProfileSection,
    territory_id: str,
    *,
    reason: str | None = None,
    at: datetime | None = None,
) -> ExclusionResult:
    """Помечает территорию исключённой; данные остаются в файле.

    Raises:
        TerritoryNotFoundError: территории нет в профиле.
    """
    territory = _find(section, territory_id)
    updated = territory.model_copy(
        update={
            "excluded": True,
            "excluded_at": at if at is not None else datetime.now().astimezone(),
            "exclusion_reason": reason,
        }
    )
    return ExclusionResult(
        section=_replace(section, updated),
        territory=updated,
        excluded=True,
    )


def restore_territory(section: ProfileSection, territory_id: str) -> ExclusionResult:
    """Возвращает территорию в проект: признак и причина снимаются.

    Raises:
        TerritoryNotFoundError: территории нет в профиле.
    """
    territory = _find(section, territory_id)
    updated = territory.model_copy(
        update={"excluded": False, "excluded_at": None, "exclusion_reason": None}
    )
    return ExclusionResult(
        section=_replace(section, updated),
        territory=updated,
        excluded=False,
    )
