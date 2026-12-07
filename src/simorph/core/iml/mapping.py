"""Подача словаря ИМ в генерацию раскладки (T18-06, G18-06).

Словарь не меняет конвейер «профиль → ``generation_values`` → ``build_layout``
→ ``Scene``»: он лишь подставляет значения перед вызовом раскладки.
:func:`apply_definition` берёт уже собранные ``P_gen``, применяет к ним
перечислимые преобразования записей и возвращает новый словарь; пустое
определение возвращает значения без изменений, поэтому ``layout_hash``
совпадает с раскладкой без словаря.

Записи ``manual`` в значения не попадают: они описывают ручное размещение,
а не источник числа. Порядок обхода — по ``key``, поэтому две одинаковые
проекции разрешаются одинаково при любом порядке правок.
"""

from __future__ import annotations

from typing import Any

from simorph.core.iml.model import ImlDefinition, ImlTerritory, TransformOp
from simorph.core.models.profile import ProfileSection, TerritorySection
from simorph.core.models.world import WorldScene, WorldSection
from simorph.core.world.layout import (
    MAX_OBJECTS,
    SceneLayout,
    build_layout,
    generation_values,
    layout_hash,
)

__all__ = [
    "apply_definition",
    "build_layout_with_iml",
    "mark_scene_built_with_iml",
    "scene_hash_with_iml",
    "transform_value",
]


def _is_number(value: Any) -> bool:
    """Число, но не флаг: ``True`` значением параметра не считается."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _clamp(value: float, params: dict[str, Any]) -> float:
    """Ограничивает значение границами ``min``/``max`` из параметров."""
    low = params.get("min")
    high = params.get("max")
    if isinstance(low, (int, float)) and not isinstance(low, bool):
        value = max(float(low), value)
    if isinstance(high, (int, float)) and not isinstance(high, bool):
        value = min(float(high), value)
    return value


def _as_number(value: Any) -> float | None:
    """Число из значения параметра: число, пара или строка-число."""
    if _is_number(value):
        return float(value)
    if isinstance(value, (list, tuple)) and value:
        parts = [float(item) for item in value if _is_number(item)]
        if parts:
            return sum(parts) / len(parts)
    if isinstance(value, str):
        try:
            return float(value.replace(",", ".").strip())
        except ValueError:
            return None
    return None


def _as_pair(value: Any) -> tuple[float, float] | None:
    """Пара чисел из диапазона, числа или строки."""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        if all(_is_number(item) for item in value):
            return float(value[0]), float(value[1])
        return None
    number = _as_number(value)
    return (number, number) if number is not None else None


def transform_value(op: TransformOp, params: dict[str, Any], value: Any) -> Any:
    """Применяет перечислимое преобразование к значению параметра.

    Неподходящее значение возвращается без изменений: словарь не должен
    ломать генерацию из-за типа, который пользователь не предвидел.
    """
    if op == "identity" or op in {"polygon", "asset_hint"}:
        return value

    if op == "count":
        number = _as_number(value)
        return value if number is None else int(_clamp(number, params))

    if op == "range":
        pair = _as_pair(value)
        if pair is None:
            return value
        return [_clamp(pair[0], params), _clamp(pair[1], params)]

    if op == "scale":
        factor = params.get("factor", 1.0)
        if not _is_number(factor):
            return value
        if isinstance(value, (list, tuple)) and len(value) == 2:
            if all(_is_number(item) for item in value):
                return [float(value[0]) * float(factor), float(value[1]) * float(factor)]
            return value
        if _is_number(value):
            return float(value) * float(factor)
        return value

    # enum_map: перевод значения по таблице, а не вычисление.
    mapping = params.get("mapping")
    if isinstance(mapping, dict) and isinstance(value, str) and value in mapping:
        return mapping[value]
    return value


def apply_definition(
    values: dict[str, Any],
    definition: ImlDefinition | ImlTerritory | None,
) -> dict[str, Any]:
    """Подставляет значения словаря в ``generation_values``.

    Args:
        values: значения ``P_gen``, собранные из профиля.
        definition: определение территории или ``None``/пустое — тогда
            возвращается копия значений без изменений (G18-06).

    Returns:
        Новый словарь: исходные ключи плюс ключи словаря. Запись читает
        значение из ``profile.projection``, а пишет под своим ``key``; если
        ключи различаются, прежний ключ тоже обновляется — раскладка читает
        исторические имена проекций.
    """
    result = dict(values)
    if definition is None:
        return result

    for entry in definition.entries:
        if entry.manual:
            continue
        source = entry.profile.projection or entry.key
        if source in values:
            current = values[source]
        elif entry.key in values:
            current = values[entry.key]
        else:
            continue
        if entry.transform is not None:
            current = transform_value(entry.transform.op, entry.transform.params, current)
        result[entry.key] = current
        if source != entry.key:
            result[source] = current
    return result


def build_layout_with_iml(
    world: WorldSection,
    profile: ProfileSection | TerritorySection | None = None,
    definition: ImlDefinition | ImlTerritory | None = None,
    *,
    territory_id: str | None = None,
    limit: int = MAX_OBJECTS,
) -> SceneLayout:
    """Строит раскладку через словарь ИМ, не меняя сам генератор.

    Пустое определение даёт ту же раскладку и тот же ``layout_hash``, что
    прямой вызов :func:`~simorph.core.world.layout.build_layout`.
    """
    scene_territory = territory_id or world.scene.territory_id
    values = generation_values(profile, territory_id=scene_territory)
    return build_layout(
        world,
        profile,
        territory_id=territory_id,
        limit=limit,
        values=apply_definition(values, definition),
    )


def scene_hash_with_iml(
    world: WorldSection,
    profile: ProfileSection | TerritorySection | None,
    definition: ImlDefinition | ImlTerritory | None,
    territory_id: str,
) -> str:
    """Хэш раскладки, построенной с учётом словаря территории."""
    layout = build_layout_with_iml(world, profile, definition, territory_id=territory_id)
    return layout_hash(layout)


def mark_scene_built_with_iml(
    scene: WorldScene,
    world: WorldSection,
    profile: ProfileSection | TerritorySection | None,
    definition: ImlDefinition | ImlTerritory | None,
) -> str:
    """Фиксирует раскладку со словарём как актуальную и возвращает её хэш.

    Тот же результат, что ``mark_scene_built``, но значения проходят через
    словарь. Сцена меняется на месте, как и в ``core.world.status``: окно
    собирает из этого одну команду undo для документа.
    """
    digest = scene_hash_with_iml(world, profile, definition, scene.territory_id)
    scene.layout_hash = digest
    scene.status = "actual"
    return digest
