"""Раздел ``profile``: заказчик и его территории (TRD 5.2, 6.1, 16.3).

Профиль проекта (схема 1.1) — это заказчик и список территорий. Территория
соответствует одному профилю объекта из реестра заказчика и содержит
параметры с блоками A–J («Проработка.md», 3.3.2). Проекция считается по
каждой территории отдельно, а сводка — по неисключённым территориям.

Класс параметра обязателен по смыслу: без него неизвестно, участвует ли
параметр в генерации, поэтому умолчания нет — незаполненный класс виден
и блокирует проекцию (T3-03).

Параметр проецируется в один из трёх векторов (``P_gen``, ``P_sim``,
``P_hw``) и перечисляет ключи, под которыми его значение попадает в вектор.
Класс ``N`` не проецируется вовсе: такие параметры сохраняются, но
в генерации и обучении не участвуют (FR-PRF-09).

Неизвестные поля импортированного профиля не теряются: они лежат в ``extra``
у параметра, территории, заказчика и раздела, а экспорт возвращает их на
прежнее место.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from simorph.core.models.base import (
    EntityId,
    Label,
    NonNegative,
    ParameterId,
    ParameterValue,
    SectionModel,
    StrictModel,
)

#: Класс параметра: синтез геометрии, эмуляция, метаданные, не воспроизводится.
ParameterClass = Literal["C", "E", "M", "N"]

#: Блок профиля A–J («Проработка.md», 3.3.2).
ProfileBlock = Literal["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"]

#: Целевой вектор, в который проецируется параметр.
ParameterTarget = Literal["P_gen", "P_sim", "P_hw"]


class ProfileParameter(StrictModel):
    """Один параметр профиля.

    Параметр задаётся либо точным значением ``value``, либо диапазоном
    ``range``; одновременное отсутствие обоих считается ошибкой.
    """

    id: ParameterId
    block: ProfileBlock | None = None
    value: ParameterValue | None = None
    range: tuple[NonNegative, NonNegative] | None = None
    klass: ParameterClass | None = Field(alias="class", default=None)
    target: ParameterTarget | None = None
    projection: list[str] = Field(default_factory=list)
    unit: str | None = Field(default=None, max_length=32)
    source: str | None = Field(default=None, max_length=200)
    comment: str | None = Field(default=None, max_length=2000)
    extra: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if self.value is None and self.range is None:
            raise ValueError("нужно значение 'value' или диапазон 'range'")
        if self.range is not None and self.range[0] > self.range[1]:
            raise ValueError("нижняя граница диапазона больше верхней")
        if self.klass == "N" and self.target is not None:
            raise ValueError("параметр класса 'N' не проецируется в целевой вектор")
        if self.klass == "N" and self.projection:
            raise ValueError("параметр класса 'N' не имеет проекции")
        return self


class CustomerSection(StrictModel):
    """Заказчик: общий для всех территорий проекта (TRD 16.3.1)."""

    display_name: Label
    customer_id: str | None = Field(default=None, max_length=64)
    region: str | None = Field(default=None, max_length=200)
    inn: str | None = Field(default=None, max_length=32)
    extra: dict[str, Any] = Field(default_factory=dict)


class TerritorySection(StrictModel):
    """Территория заказчика: параметры одного объекта автоматизации."""

    territory_id: EntityId
    display_name: Label
    asset_type: str | None = Field(default=None, max_length=64)
    source: str | None = Field(default=None, max_length=512)
    source_hash: str | None = Field(default=None, max_length=128)
    excluded: bool = False
    excluded_at: AwareDatetime | None = None
    exclusion_reason: str | None = Field(default=None, max_length=512)
    parameters: list[ProfileParameter] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_exclusion(self) -> Self:
        if self.excluded and self.excluded_at is None:
            # Мягкое удаление всегда фиксирует момент: иначе нельзя отличить
            # исключение от случайно снятого флага.
            self.excluded_at = datetime.now().astimezone()
        if not self.excluded:
            self.excluded_at = None
            self.exclusion_reason = None
        return self


class ProfileSection(SectionModel):
    """Профиль проекта: заказчик и список территорий (TRD 16.3.1)."""

    customer: CustomerSection
    nda: bool = False
    territories: list[TerritorySection] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)

    def territory(self, territory_id: str) -> TerritorySection | None:
        """Территория по идентификатору или ``None``."""
        for item in self.territories:
            if item.territory_id == territory_id:
                return item
        return None

    def active_territories(self) -> list[TerritorySection]:
        """Неисключённые территории в порядке документа."""
        return [item for item in self.territories if not item.excluded]

    @property
    def parameter_count(self) -> int:
        """Число параметров во всех территориях, включая исключённые."""
        return sum(len(item.parameters) for item in self.territories)
