"""Проекция профиля в ``P_gen``, ``P_sim``, ``P_hw`` (T3-04, T13-03).

Проекция — это отображение «параметр профиля → ключ вектора». Параметр
класса ``C`` синтезирует геометрию мира, ``E`` — эмулируемое поведение,
``M`` — метаданные прогона, ``N`` не проецируется вовсе.

Схема 1.1 считает проекцию по каждой территории отдельно, а сводка по
проекту — объединением проекций **неисключённых** территорий. Поэтому
исключённая территория не блокирует проект и не попадает в сводные
векторы, хотя её параметры остаются в файле (FR-PRF-12, FR-PRF-15).

Проекция блокируется, если параметр класса ``C``/``E`` не имеет целевого
вектора или у параметра не указан класс: в этом случае векторы территории
не строятся, а замечания объясняют причину (G3-03, G3-04). Класс ``M``
с пустым ``target`` — не ошибка: часть метаданных в прогон не попадает.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Final

from simorph.core.issues import Issue, IssueCode, Severity, issue
from simorph.core.models.profile import ProfileParameter, ProfileSection, TerritorySection

__all__ = [
    "TARGETS",
    "ProjectionEntry",
    "ProjectionResult",
    "UncoveredParameter",
    "project_profile",
    "project_territory",
]

#: Порядок векторов в отчётах и интерфейсе.
TARGETS: Final[tuple[str, ...]] = ("P_gen", "P_sim", "P_hw")


@dataclass(frozen=True, slots=True)
class ProjectionEntry:
    """Одно попадание параметра в вектор."""

    parameter_id: str
    block: str | None
    klass: str
    target: str
    keys: tuple[str, ...]
    value: Any
    unit: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "parameter_id": self.parameter_id,
            "block": self.block,
            "class": self.klass,
            "target": self.target,
            "keys": list(self.keys),
            "value": self.value,
            "unit": self.unit,
        }


@dataclass(frozen=True, slots=True)
class UncoveredParameter:
    """Параметр, который не попал в целевой вектор."""

    parameter_id: str
    klass: str | None
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "parameter_id": self.parameter_id,
            "class": self.klass,
            "reason": self.reason,
        }


@dataclass(slots=True)
class ProjectionResult:
    """Результат проекции: векторы, непокрытые параметры и замечания."""

    vectors: dict[str, list[ProjectionEntry]] = field(default_factory=dict)
    uncovered: list[UncoveredParameter] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    blocked: bool = False
    territory_id: str | None = None
    territories: dict[str, ProjectionResult] = field(default_factory=dict)

    @property
    def ready(self) -> bool:
        """Проекция построена и готова к использованию миром и агентом."""
        return not self.blocked

    def counts(self) -> dict[str, int]:
        return {target: len(self.vectors.get(target, [])) for target in TARGETS}

    def key_map(self, target: str) -> dict[str, list[str]]:
        """Ключ вектора → параметры, которые его заполняют."""
        mapping: dict[str, list[str]] = {}
        for entry in self.vectors.get(target, []):
            for key in entry.keys:
                mapping.setdefault(key, []).append(entry.parameter_id)
        return mapping

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "ready": self.ready,
            "blocked": self.blocked,
            "counts": self.counts(),
            "vectors": {
                target: [entry.to_dict() for entry in self.vectors.get(target, [])]
                for target in TARGETS
            },
            "uncovered": [item.to_dict() for item in self.uncovered],
            "issues": [item.to_dict() for item in self.issues],
        }
        if self.territory_id is not None:
            payload["territory_id"] = self.territory_id
        if self.territories:
            payload["territories"] = {
                key: value.to_dict() for key, value in self.territories.items()
            }
        return payload


def _empty_vectors() -> dict[str, list[ProjectionEntry]]:
    return {target: [] for target in TARGETS}


def _project_parameters(
    parameters: list[ProfileParameter],
    *,
    prefix: str,
    territory_id: str | None = None,
) -> ProjectionResult:
    """Проекция одного набора параметров с путями от указанного префикса."""
    result = ProjectionResult(vectors=_empty_vectors(), territory_id=territory_id)
    blocking: list[Issue] = []

    for index, parameter in enumerate(parameters):
        path = f"{prefix}.{index}"
        if parameter.klass is None:
            blocking.append(
                issue(
                    IssueCode.INVALID_VALUE,
                    f"{path}.class",
                    "класс не указан: проекция заблокирована",
                )
            )
            result.uncovered.append(UncoveredParameter(parameter.id, None, "класс не указан"))
            continue

        if parameter.klass == "N":
            continue

        if parameter.target is None:
            # Класс М без вектора — норма: часть метаданных в прогон не идёт.
            if parameter.klass in {"C", "E"}:
                blocking.append(
                    issue(
                        IssueCode.INVALID_VALUE,
                        f"{path}.target",
                        f"параметр класса {parameter.klass!r} не проецируется ни в один вектор",
                    )
                )
            result.uncovered.append(
                UncoveredParameter(parameter.id, parameter.klass, "нет целевого вектора")
            )
            continue

        if not parameter.projection:
            result.issues.append(
                issue(
                    IssueCode.INVALID_VALUE,
                    f"{path}.projection",
                    "не перечислены ключи проекции",
                    severity=Severity.WARNING,
                )
            )

        value = parameter.value if parameter.value is not None else list(parameter.range or ())
        result.vectors[parameter.target].append(
            ProjectionEntry(
                parameter_id=parameter.id,
                block=parameter.block,
                klass=parameter.klass,
                target=parameter.target,
                keys=tuple(parameter.projection),
                value=value,
                unit=parameter.unit,
            )
        )

    if blocking:
        result.blocked = True
        result.issues = blocking + result.issues
        result.vectors = _empty_vectors()
    return result


def project_territory(
    territory: TerritorySection,
    *,
    index: int | None = None,
) -> ProjectionResult:
    """Строит векторы одной территории.

    Пути замечаний указывают на место параметра в документе: при известном
    индексе территории это ``profile.territories.{index}.parameters``.
    """
    prefix = (
        f"profile.territories.{index}.parameters" if index is not None else "profile.parameters"
    )
    return _project_parameters(
        territory.parameters,
        prefix=prefix,
        territory_id=territory.territory_id,
    )


def project_profile(section: ProfileSection) -> ProjectionResult:
    """Строит сводные векторы по неисключённым территориям."""
    summary = ProjectionResult(vectors=_empty_vectors())
    blocked = False

    for index, territory in enumerate(section.territories):
        if territory.excluded:
            continue
        result = project_territory(territory, index=index)
        summary.territories[territory.territory_id] = result
        summary.uncovered.extend(result.uncovered)
        summary.issues.extend(result.issues)
        if result.blocked:
            blocked = True
            continue
        for target in TARGETS:
            summary.vectors[target].extend(result.vectors[target])

    if blocked:
        summary.blocked = True
        summary.vectors = _empty_vectors()
    return summary
