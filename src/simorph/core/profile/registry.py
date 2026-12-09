"""Реестр профилей заказчика: разбор и конвертация в профиль территории.

Реестр — файл вида ``customer-profile-registry/mock``: один заказчик и
список профилей объектов (``profiles[]``). Каждый профиль описывает актив
вложенными разделами (``identification``, ``territory``, ``objects``,
``tasks``, ``thresholds``, ``integrations``, ``fleet``, ``environment``,
``economics``, ``organization``), а не 75 параметрами A–J. Реестр несёт
``field_map`` — соответствие «путь поля реестра → идентификатор параметра»,
и ``parameter_blocks`` — границы блоков.

Конвертация детерминирована: базовый набор параметров берётся из
спецификации профиля (``spec.py``) с умолчаниями, затем поля реестра
подставляются по ``field_map``. Значение приводится к виду параметра:
число остаётся числом, список склеивается через запятую, строка для
числового параметра уходит в ``comment`` (данные не теряются). Поля,
которых нет в ``field_map``, сохраняются в ``extra`` территории, чтобы
мастер импорта мог их показать.

Заказчик переносится из реестра: имя, ``customer_id`` и регион — это
сведения о компании, а не о территории, поэтому они попадают в
``CustomerSection``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from simorph.core.issues import Issue, IssueCode, Severity, issue
from simorph.core.models.profile import (
    CustomerSection,
    ProfileParameter,
    ProfileSection,
    TerritorySection,
)
from simorph.core.profile.spec import PROFILE_SPEC, SPEC_BY_ID
from simorph.core.schema_version import CURRENT_VERSION

__all__ = [
    "REGISTRY_SCHEMA_PREFIX",
    "ProfileRegistry",
    "RegistryCustomer",
    "RegistryProfile",
    "is_registry_payload",
    "parse_registry",
    "registry_to_section",
    "territory_from_registry",
]

#: Начало имени схемы реестра профилей.
REGISTRY_SCHEMA_PREFIX: Final = "customer-profile-registry"

#: Значение рельефа → диапазон высот, м (П-08).
_RELIEF_RANGES: Final[dict[str, tuple[float, float]]] = {
    "flat": (0.0, 8.0),
    "hilly": (0.0, 40.0),
    "mixed": (0.0, 60.0),
    "mountainous": (0.0, 120.0),
}

#: Форма территории → значение П-07.
_SHAPE_VALUES: Final[dict[str, str]] = {
    "multi_contour": "multi",
    "linear": "linear",
    "elongated": "linear",
    "compact": "compact",
}

#: Класс производства реестра → значение П-03.
_PRODUCTION_VALUES: Final[dict[str, str]] = {
    "continuous": "continuous",
    "discrete": "discrete",
    "distributed_field": "distributed_field",
    "linear": "linear",
    "logistics": "logistics",
    "environmental": "environmental",
}

#: Профиль канала связи реестра → значение П-53.
_COMM_VALUES: Final[dict[str, str]] = {
    "wifi": "wifi6",
    "wi-fi": "wifi6",
    "lte": "lte",
    "5g": "lte",
    "ретранслятор": "wifi6",
}


def _text(value: Any) -> str:
    """Значение реестра в строку: списки и словари — через запятую."""
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item) for item in value)
    if isinstance(value, Mapping):
        return ", ".join(str(key) for key in value)
    return str(value)


def _number(value: Any) -> float | None:
    """Первое число в значении; ``None`` — числа нет."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"-?\d+(?:[.,]\d+)?", _text(value))
    if match is None:
        return None
    return float(match.group(0).replace(",", "."))


def _numbers(value: Any) -> list[float]:
    """Все числа в значении (для списков и строк вида «2 пруда, 1 ручей»)."""
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return [float(value)]
    return [
        float(item.replace(",", ".")) for item in re.findall(r"-?\d+(?:[.,]\d+)?", _text(value))
    ]


def _lookup(payload: Mapping[str, Any], path: str) -> Any:
    """Значение по пути ``a.b.c`` или ``None``."""
    current: Any = payload
    for part in path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return None
        current = current[part]
    return current


@dataclass(slots=True)
class RegistryCustomer:
    """Заказчик реестра: общие сведения для профиля проекта."""

    display_name: str
    customer_id: str | None = None
    region: str | None = None
    sector: tuple[str, ...] = ()
    raw: dict[str, Any] = field(default_factory=dict)

    def to_section(self) -> CustomerSection:
        """Заказчик профиля: неизвестные поля реестра — в ``extra``."""
        known = {"display_name", "customer_id", "region"}
        extra = {key: value for key, value in self.raw.items() if key not in known}
        return CustomerSection(
            display_name=self.display_name,
            customer_id=self.customer_id,
            region=self.region,
            extra=extra,
        )


@dataclass(slots=True)
class RegistryProfile:
    """Один профиль объекта из реестра."""

    profile_id: str
    display_name: str
    asset_type: str | None
    prototype_hint: str | None
    payload: dict[str, Any] = field(default_factory=dict)

    @property
    def completeness(self) -> dict[str, Any]:
        """Проектные оценки κ/κ+ из реестра (если есть)."""
        value = self.payload.get("completeness_estimate")
        return dict(value) if isinstance(value, Mapping) else {}

    @property
    def registry_size(self) -> int | None:
        """Размер реестра объектов (``objects.registry_size``)."""
        number = _number(_lookup(self.payload, "objects.registry_size"))
        return int(number) if number is not None else None


@dataclass(slots=True)
class ProfileRegistry:
    """Разобранный реестр: заказчик, профили и карта полей."""

    customer: RegistryCustomer
    profiles: list[RegistryProfile] = field(default_factory=list)
    field_map: dict[str, str] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)

    def profile(self, profile_id: str) -> RegistryProfile | None:
        """Профиль по идентификатору."""
        for item in self.profiles:
            if item.profile_id == profile_id:
                return item
        return None


def is_registry_payload(payload: Any) -> bool:
    """Похож ли файл на реестр профилей заказчика."""
    if not isinstance(payload, Mapping):
        return False
    if not isinstance(payload.get("profiles"), list):
        return False
    schema = str(payload.get("schema", ""))
    return schema.startswith(REGISTRY_SCHEMA_PREFIX) or "field_map" in payload


def parse_registry(payload: Mapping[str, Any]) -> ProfileRegistry:
    """Разбирает реестр профилей.

    Ошибки данных не бросаются: профиль без идентификатора или названия
    пропускается, а замечание попадает в ``issues`` — мастер импорта
    покажет его, но остальные профили останутся доступны.
    """
    issues: list[Issue] = []
    raw_customer = payload.get("customer")
    customer_payload = dict(raw_customer) if isinstance(raw_customer, Mapping) else {}
    display_name = _text(customer_payload.get("display_name") or "").strip()
    if not display_name:
        display_name = "Заказчик"
        issues.append(
            issue(
                IssueCode.INVALID_VALUE,
                "customer.display_name",
                "в реестре нет имени заказчика: подставлено «Заказчик»",
                severity=Severity.WARNING,
            )
        )
    sector = customer_payload.get("sector")
    customer = RegistryCustomer(
        display_name=display_name,
        customer_id=_optional_text(customer_payload.get("customer_id")),
        region=_optional_text(customer_payload.get("region")),
        sector=tuple(str(item) for item in sector) if isinstance(sector, list) else (),
        raw=customer_payload,
    )

    profiles: list[RegistryProfile] = []
    for index, item in enumerate(payload.get("profiles") or []):
        if not isinstance(item, Mapping):
            issues.append(
                issue(
                    IssueCode.INVALID_VALUE,
                    f"profiles.{index}",
                    "запись реестра не объект JSON",
                    severity=Severity.WARNING,
                )
            )
            continue
        profile_id = _optional_text(item.get("profile_id"))
        name = _optional_text(item.get("name_mock")) or _optional_text(item.get("name"))
        if not profile_id or not name:
            issues.append(
                issue(
                    IssueCode.INVALID_VALUE,
                    f"profiles.{index}",
                    "у профиля нет profile_id или названия: запись пропущена",
                    severity=Severity.WARNING,
                )
            )
            continue
        profiles.append(
            RegistryProfile(
                profile_id=profile_id,
                display_name=name,
                asset_type=_optional_text(item.get("asset_type")),
                prototype_hint=_optional_text(item.get("prototype_hint")),
                payload=dict(item),
            )
        )

    raw_map = payload.get("field_map")
    field_map = (
        {str(key): str(value) for key, value in raw_map.items()}
        if isinstance(raw_map, Mapping)
        else {}
    )
    if not field_map:
        issues.append(
            issue(
                IssueCode.INVALID_VALUE,
                "field_map",
                "в реестре нет field_map: поля профилей не переносятся в параметры",
                severity=Severity.WARNING,
            )
        )
    return ProfileRegistry(customer=customer, profiles=profiles, field_map=field_map, issues=issues)


def _optional_text(value: Any) -> str | None:
    """Непустая строка или ``None``."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _base_parameters() -> dict[str, ProfileParameter]:
    """75 параметров спецификации с умолчаниями — база для конвертации."""
    result: dict[str, ProfileParameter] = {}
    for spec in PROFILE_SPEC:
        payload: dict[str, Any] = {
            "id": spec.id,
            "block": spec.block,
            "class": spec.klass,
            "target": spec.target,
            "projection": list(spec.projection),
            "unit": spec.unit,
            "source": spec.source,
        }
        if spec.kind == "range":
            default = spec.default if isinstance(spec.default, (list, tuple)) else (0.0, 1.0)
            payload["range"] = tuple(float(item) for item in default)
        else:
            payload["value"] = spec.default
        result[spec.id] = ProfileParameter.model_validate(payload)
    return result


def _apply_comment(parameter: ProfileParameter, text: str | None) -> ProfileParameter:
    """Дописывает пояснение к параметру, не теряя прежнее."""
    if not text:
        return parameter
    comment = f"{parameter.comment}; {text}" if parameter.comment else text
    return parameter.model_copy(update={"comment": comment[:2000]})


def _set(
    parameter: ProfileParameter,
    *,
    value: Any = None,
    range_: tuple[float, float] | None = None,
    comment: str | None = None,
) -> ProfileParameter:
    """Обновляет значение или диапазон параметра и дописывает пояснение."""
    update: dict[str, Any] = {}
    if range_ is not None:
        update["range"] = range_
        update["value"] = None
    elif value is not None:
        update["value"] = value
        update["range"] = None
    changed = parameter.model_copy(update=update) if update else parameter
    return _apply_comment(changed, comment)


#: Правила по идентификатору параметра: значение из профиля реестра.
_RULES: Final[dict[str, Callable[[RegistryProfile], ProfileParameter | None]]] = {}

_Rule = Callable[[RegistryProfile], ProfileParameter | None]


def _rule(parameter_id: str) -> Callable[[_Rule], _Rule]:
    """Регистрирует правило конвертации для параметра."""

    def decorator(func: _Rule) -> _Rule:
        _RULES[parameter_id] = func
        return func

    return decorator


def _field(profile: RegistryProfile, path: str) -> Any:
    return _lookup(profile.payload, path)


@_rule("П-03")
def _rule_production(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "identification.production_class")
    if raw is None:
        return None
    return _set(_base_parameters()["П-03"], value=_PRODUCTION_VALUES.get(_text(raw), _text(raw)))


@_rule("П-04")
def _rule_work_mode(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "identification.work_mode")
    return None if raw is None else _set(_base_parameters()["П-04"], value=_text(raw))


@_rule("П-05")
def _rule_digitalization(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "identification.digitalization")
    return None if raw is None else _set(_base_parameters()["П-05"], value=_text(raw))


@_rule("П-06")
def _rule_area(profile: RegistryProfile) -> ProfileParameter | None:
    area = _number(_field(profile, "territory.area_km2"))
    perimeter = _number(_field(profile, "territory.perimeter_km"))
    if area is None:
        return None
    comment = f"периметр {perimeter:g} км" if perimeter is not None else None
    return _set(_base_parameters()["П-06"], value=area, comment=comment)


@_rule("П-07")
def _rule_shape(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "territory.shape")
    if raw is None:
        return None
    text = _text(raw)
    return _set(
        _base_parameters()["П-07"],
        value=_SHAPE_VALUES.get(text, text),
        comment=f"форма: {text}" if text not in _SHAPE_VALUES else None,
    )


@_rule("П-08")
def _rule_relief(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "territory.relief")
    if raw is None:
        return None
    text = _text(raw)
    return _set(
        _base_parameters()["П-08"],
        range_=_RELIEF_RANGES.get(text, (0.0, 40.0)),
        comment=f"рельеф: {text}",
    )


@_rule("П-09")
def _rule_water(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "territory.water_bodies")
    if raw is None:
        return None
    count = sum(_numbers(raw)) or None
    if count is None:
        return _apply_comment(_base_parameters()["П-09"], _text(raw))
    return _set(_base_parameters()["П-09"], value=count, comment=_text(raw))


@_rule("П-10")
def _rule_segments(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "territory.segments")
    return None if raw is None else _set(_base_parameters()["П-10"], value=_text(raw))


@_rule("П-11")
def _rule_coverage(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "territory.coverage")
    return None if raw is None else _set(_base_parameters()["П-11"], value=_text(raw))


@_rule("П-12")
def _rule_magistrals(profile: RegistryProfile) -> ProfileParameter | None:
    number = _number(_field(profile, "territory.magistrals_km"))
    return None if number is None else _set(_base_parameters()["П-12"], value=number)


@_rule("П-13")
def _rule_vegetation(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "territory.vegetation")
    if raw is None:
        return None
    parameter = _base_parameters()["П-13"]
    number = _number(raw)
    if number is not None:
        return _set(parameter, value=number, comment=_text(raw))
    return _apply_comment(parameter, _text(raw))


@_rule("П-14")
def _rule_buildings(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "territory.buildings")
    if raw is None:
        return None
    parameter = _base_parameters()["П-14"]
    number = _number(raw)
    if number is None:
        return _apply_comment(parameter, _text(raw))
    return _set(parameter, value=number, comment=_text(raw))


@_rule("П-15")
def _rule_registry_size(profile: RegistryProfile) -> ProfileParameter | None:
    size = profile.registry_size
    return None if size is None else _set(_base_parameters()["П-15"], value=float(size))


@_rule("П-16")
def _rule_dimensions(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "territory.buildings")
    if raw is None:
        return None
    heights = _numbers(raw)
    if not heights:
        return None
    return _set(
        _base_parameters()["П-16"],
        range_=(min(heights), max(heights)),
        comment=f"высоты по реестру: {_text(raw)}",
    )


@_rule("П-17")
def _rule_criticality(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "objects.criticality")
    if raw is None:
        return None
    parameter = _base_parameters()["П-17"]
    numbers = _numbers(raw)
    if not numbers:
        return _apply_comment(parameter, _text(raw))
    # «категории 1–4, 120 объектов категории 1»: категория — первое число,
    # количество объектов остаётся в пояснении.
    return _set(parameter, value=numbers[0], comment=_text(raw))


@_rule("П-18")
def _rule_defects(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "objects.typical_defects")
    return None if raw is None else _set(_base_parameters()["П-18"], value=_text(raw))


@_rule("П-19")
def _rule_reference_state(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "objects.reference_state")
    return None if raw is None else _set(_base_parameters()["П-19"], value=_text(raw))


@_rule("П-20")
def _rule_classes(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "objects.classes")
    if raw is None:
        return None
    return _set(_base_parameters()["П-20"], value=_text(raw))


@_rule("П-21")
def _rule_hazard(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "objects.hazardous_zones")
    return None if raw is None else _set(_base_parameters()["П-21"], value=_text(raw))


@_rule("П-22")
def _rule_dynamics(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "objects.dynamics")
    if raw is None:
        return None
    text = _text(raw).lower()
    value = (
        "moving"
        if ("движен" in text or "подвиж" in text)
        else "fixed"
        if "статич" in text
        else "slow"
    )
    return _set(_base_parameters()["П-22"], value=value, comment=_text(raw))


@_rule("П-26")
def _rule_patrol(profile: RegistryProfile) -> ProfileParameter | None:
    hours = _number(_field(profile, "tasks.patrol_interval_h"))
    if hours is None:
        return None
    return _set(_base_parameters()["П-26"], value=hours * 60.0, comment=f"обход каждые {hours:g} ч")


@_rule("П-27")
def _rule_priorities(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "tasks.priorities")
    return None if raw is None else _set(_base_parameters()["П-27"], value=_text(raw))


@_rule("П-28")
def _rule_geo(profile: RegistryProfile) -> ProfileParameter | None:
    number = _number(_field(profile, "tasks.geo_accuracy_cm"))
    return None if number is None else _set(_base_parameters()["П-28"], value=number)


@_rule("П-29")
def _rule_gsd(profile: RegistryProfile) -> ProfileParameter | None:
    number = _number(_field(profile, "tasks.gsd_mm_px"))
    return None if number is None else _set(_base_parameters()["П-29"], value=number)


@_rule("П-31")
def _rule_false_alarm(profile: RegistryProfile) -> ProfileParameter | None:
    share = _number(_field(profile, "tasks.false_alarm_share_max"))
    if share is None:
        return None
    return _set(_base_parameters()["П-31"], value=round(share * 100.0, 2))


@_rule("П-32")
def _rule_sensor_thresholds(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "thresholds.sensor")
    return None if raw is None else _set(_base_parameters()["П-32"], value=_text(raw))


@_rule("П-33")
def _rule_alerting(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "thresholds.alerting")
    return None if raw is None else _set(_base_parameters()["П-33"], value=_text(raw))


@_rule("П-34")
def _rule_escalation(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "thresholds.escalation")
    return None if raw is None else _set(_base_parameters()["П-34"], value=_text(raw))


@_rule("П-37")
def _rule_airspace(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "thresholds.airspace")
    return None if raw is None else _set(_base_parameters()["П-37"], value=_text(raw))


@_rule("П-39")
def _rule_safety(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "thresholds.safety")
    return None if raw is None else _set(_base_parameters()["П-39"], value=_text(raw))


@_rule("П-41")
def _rule_bim(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "integrations.bim_strategy")
    return None if raw is None else _set(_base_parameters()["П-41"], value=_text(raw))


@_rule("П-43")
def _rule_erp(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "integrations.erp_tor")
    return None if raw is None else _set(_base_parameters()["П-43"], value=_text(raw))


@_rule("П-44")
def _rule_protocols(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "integrations.protocols")
    return None if raw is None else _set(_base_parameters()["П-44"], value=_text(raw))


@_rule("П-46")
def _rule_isolated(profile: RegistryProfile) -> ProfileParameter | None:
    isolated = _field(profile, "integrations.isolated_network")
    nda = _field(profile, "integrations.nda")
    if isolated is None and nda is None:
        return None
    return _set(_base_parameters()["П-46"], value=bool(isolated) or bool(nda))


@_rule("П-49")
def _rule_fleet(profile: RegistryProfile) -> ProfileParameter | None:
    nrtk = _number(_field(profile, "fleet.nrtk"))
    uav = _number(_field(profile, "fleet.uav"))
    stations = _number(_field(profile, "fleet.stations"))
    if nrtk is None and uav is None:
        return None
    parts = []
    if nrtk is not None:
        parts.append(f"{nrtk:g} НРТК")
    if uav is not None:
        parts.append(f"{uav:g} БВС")
    if stations is not None:
        parts.append(f"{stations:g} станции")
    return _set(_base_parameters()["П-49"], value=" + ".join(parts))


@_rule("П-50")
def _rule_chassis(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "fleet.chassis")
    return None if raw is None else _set(_base_parameters()["П-50"], value=_text(raw))


@_rule("П-51")
def _rule_payload(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "fleet.payload")
    return None if raw is None else _set(_base_parameters()["П-51"], value=_text(raw))


@_rule("П-52")
def _rule_battery(profile: RegistryProfile) -> ProfileParameter | None:
    number = _number(_field(profile, "fleet.battery_wh"))
    return None if number is None else _set(_base_parameters()["П-52"], value=number)


@_rule("П-53")
def _rule_comm(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "fleet.comm")
    if raw is None:
        return None
    text = _text(raw)
    lowered = text.lower()
    value = next((code for token, code in _COMM_VALUES.items() if token in lowered), "lte")
    return _set(_base_parameters()["П-53"], value=value, comment=text)


@_rule("П-54")
def _rule_charging(profile: RegistryProfile) -> ProfileParameter | None:
    number = _number(_field(profile, "fleet.charging"))
    return None if number is None else _set(_base_parameters()["П-54"], value=number)


@_rule("П-55")
def _rule_shadow(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "fleet.radio_shadow")
    return None if raw is None else _set(_base_parameters()["П-55"], value=_text(raw))


@_rule("П-57")
def _rule_climate(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "environment.climate")
    if raw is None:
        return None
    text = _text(raw)
    lowered = text.lower()
    value = (
        "arctic"
        if "арктич" in lowered
        else "tropical"
        if "тропич" in lowered
        else "continental"
        if "континент" in lowered
        else "temperate"
    )
    temperatures = _field(profile, "environment.temp_c")
    comment = f"{text}; температуры {_text(temperatures)} °C" if temperatures else text
    return _set(_base_parameters()["П-57"], value=value, comment=comment)


@_rule("П-58")
def _rule_wind(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "environment.wind_ms")
    if raw is None:
        return None
    speeds = _numbers(raw)
    if not speeds:
        return _apply_comment(_base_parameters()["П-58"], _text(raw))
    return _set(_base_parameters()["П-58"], value=max(speeds), comment=_text(raw))


@_rule("П-59")
def _rule_lighting(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "environment.lighting")
    if raw is None:
        return None
    return _apply_comment(_base_parameters()["П-59"], _text(raw))


@_rule("П-60")
def _rule_precipitation(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "environment.precipitation")
    if raw is None:
        return None
    return _apply_comment(_base_parameters()["П-60"], _text(raw))


@_rule("П-61")
def _rule_technogenic(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "environment.technogenic")
    if raw is None:
        return None
    text = _text(raw).lower()
    value = "steam" if "пар" in text else "smoke" if "дым" in text else "dust"
    return _set(_base_parameters()["П-61"], value=value, comment=_text(raw))


@_rule("П-62")
def _rule_seasonality(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "environment.seasonality")
    if raw is None:
        return None
    text = _text(raw).lower()
    value = "snow" if ("обмерзан" in text or "снег" in text or "зим" in text) else "heat"
    return _set(_base_parameters()["П-62"], value=value, comment=_text(raw))


@_rule("П-63")
def _rule_emi(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "environment.emi")
    if raw is None:
        return None
    text = _text(raw).lower()
    value = "high" if "высок" in text else "low" if "низк" in text else "medium"
    return _set(_base_parameters()["П-63"], value=value, comment=_text(raw))


@_rule("П-64")
def _rule_risk(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "economics.risk_model")
    if raw is None:
        return None
    return _apply_comment(_base_parameters()["П-64"], _text(raw))


@_rule("П-66")
def _rule_sla(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "economics.sla")
    return None if raw is None else _set(_base_parameters()["П-66"], value=_text(raw))


@_rule("П-69")
def _rule_scaling(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "economics.scaling")
    if raw is None:
        return None
    numbers = _numbers(raw)
    if not numbers:
        return _apply_comment(_base_parameters()["П-69"], _text(raw))
    return _set(_base_parameters()["П-69"], value=max(numbers), comment=_text(raw))


@_rule("П-71")
def _rule_services(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "organization.responsible_services")
    return None if raw is None else _set(_base_parameters()["П-71"], value=_text(raw))


@_rule("П-72")
def _rule_access(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "organization.access_windows")
    return None if raw is None else _set(_base_parameters()["П-72"], value=_text(raw))


@_rule("П-73")
def _rule_data_quality(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "organization.source_data_quality")
    if raw is None:
        return None
    text = _text(raw).lower()
    value = "high" if "высок" in text else "low" if "низк" in text else "medium"
    return _set(_base_parameters()["П-73"], value=value, comment=_text(raw))


@_rule("П-74")
def _rule_localization(profile: RegistryProfile) -> ProfileParameter | None:
    raw = _field(profile, "organization.import_substitution")
    return None if raw is None else _set(_base_parameters()["П-74"], value=_text(raw))


def _fallback(parameter_id: str, raw: Any) -> ProfileParameter | None:
    """Значение без специального правила: по типу параметра из спецификации."""
    spec = SPEC_BY_ID.get(parameter_id)
    if spec is None or raw is None:
        return None
    parameter = _base_parameters()[parameter_id]
    if spec.kind == "num":
        number = _number(raw)
        if number is not None:
            return _set(parameter, value=number, comment=_text(raw))
        return _apply_comment(parameter, _text(raw))
    if spec.kind == "bool":
        return _set(parameter, value=bool(raw))
    if spec.kind == "range":
        numbers = _numbers(raw)
        if len(numbers) >= 2:
            return _set(parameter, range_=(numbers[0], numbers[1]), comment=_text(raw))
        return _apply_comment(parameter, _text(raw))
    return _set(parameter, value=_text(raw))


def territory_from_registry(
    profile: RegistryProfile,
    *,
    field_map: Mapping[str, str] | None = None,
    territory_id: str,
    source: str | None = None,
) -> TerritorySection:
    """Собирает территорию профиля из записи реестра.

    Args:
        profile: профиль объекта из реестра.
        field_map: карта «поле реестра → параметр»; без неё параметры
            остаются умолчаниями спецификации.
        territory_id: идентификатор территории в проекте.
        source: имя файла реестра — попадает в ``TerritorySection.source``.

    Returns:
        Территория с 75 параметрами A–J; поля реестра, не попавшие
        в ``field_map``, сохранены в ``extra``.
    """
    parameters = _base_parameters()
    mapping = field_map or {}
    for path, target in mapping.items():
        raw = _lookup(profile.payload, path)
        if raw is None:
            continue
        for parameter_id in (item.strip() for item in target.split(",")):
            if not parameter_id:
                continue
            rule = _RULES.get(parameter_id)
            updated = rule(profile) if rule is not None else _fallback(parameter_id, raw)
            if updated is not None:
                parameters[parameter_id] = updated
    ordered = [parameters[spec.id] for spec in PROFILE_SPEC if spec.id in parameters]
    extra: dict[str, Any] = {
        "registry_profile_id": profile.profile_id,
        "registry_completeness": profile.completeness,
    }
    if profile.prototype_hint:
        extra["registry_prototype_hint"] = profile.prototype_hint
    for key, value in profile.payload.items():
        if key in {"profile_id", "name_mock", "name", "asset_type", "prototype_hint"}:
            continue
        if key == "completeness_estimate":
            continue
        if not any(path.startswith(f"{key}.") for path in mapping):
            extra.setdefault(f"registry_{key}", value)
    return TerritorySection(
        territory_id=territory_id,
        display_name=profile.display_name,
        asset_type=profile.asset_type,
        source=source,
        parameters=ordered,
        extra=extra,
    )


def registry_to_section(
    registry: ProfileRegistry,
    *,
    profile_ids: Iterable[str] | None = None,
    source: str | None = None,
    customer: CustomerSection | None = None,
    territory_ids: Mapping[str, str] | None = None,
) -> ProfileSection:
    """Профиль проекта из выбранных профилей реестра.

    Args:
        registry: разобранный реестр.
        profile_ids: какие профили переносить; ``None`` — все.
        source: имя файла реестра для ``TerritorySection.source``.
        customer: заказчик профиля; по умолчанию — из реестра.
        territory_ids: заранее назначенные идентификаторы территорий
            (``profile_id → territory_id``); иначе ``T-01``, ``T-02``, …

    Returns:
        Профиль: заказчик из реестра и территории в порядке реестра.
    """
    selected = set(profile_ids) if profile_ids is not None else None
    chosen = [item for item in registry.profiles if selected is None or item.profile_id in selected]
    territories: list[TerritorySection] = []
    for index, item in enumerate(chosen, start=1):
        territory_id = (
            territory_ids.get(item.profile_id) if territory_ids is not None else None
        ) or f"T-{index:02d}"
        territories.append(
            territory_from_registry(
                item,
                field_map=registry.field_map,
                territory_id=territory_id,
                source=source,
            )
        )
    return ProfileSection(
        schema_version=CURRENT_VERSION,
        customer=customer or registry.customer.to_section(),
        nda=False,
        territories=territories,
    )
