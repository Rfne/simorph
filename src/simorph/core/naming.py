"""Имя проекта по умолчанию (T16-06, TRD 16.4).

Проект, созданный из импортированного профиля, называется «без имени»,
пока пользователь не задал имя сам. При первом сохранении подставляется
понятное имя: одна неисключённая территория даёт своё ``display_name``,
несколько — имя заказчика. Введённое пользователем имя не перезаписывается,
а имя файла по-прежнему выбирает пользователь в диалоге сохранения.
"""

from __future__ import annotations

from typing import Final

from simorph.core.models.project import ProjectDocument

__all__ = [
    "NO_NAME",
    "NO_TERRITORIES_NOTE",
    "apply_default_name",
    "default_project_name",
    "has_no_active_territories",
    "is_default_name",
]

#: Имя нового проекта до первого сохранения.
NO_NAME: Final = "без имени"

#: Пометка в статусе, когда все территории исключены.
NO_TERRITORIES_NOTE: Final = "без территорий"


def default_project_name(document: ProjectDocument) -> str:
    """Имя по таблице 16.4: территория, иначе заказчик."""
    active = document.profile.active_territories()
    if len(active) == 1:
        return active[0].display_name
    return document.profile.customer.display_name or NO_NAME


def is_default_name(name: str) -> bool:
    """Имя ещё не задано: пустое или служебное «без имени»."""
    return not name.strip() or name.strip() == NO_NAME


def has_no_active_territories(document: ProjectDocument) -> bool:
    """Территории есть, но все исключены."""
    return bool(document.profile.territories) and not document.profile.active_territories()


def apply_default_name(document: ProjectDocument) -> ProjectDocument:
    """Подставляет имя по умолчанию, не трогая введённое пользователем."""
    if not is_default_name(document.name):
        return document
    candidate = default_project_name(document)
    if not candidate or candidate == document.name:
        return document
    return document.model_copy(update={"name": candidate})
