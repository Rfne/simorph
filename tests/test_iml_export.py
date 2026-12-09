"""Тесты экспорта определения ИМ в Markdown (T20-01…T20-05, G20-01…G20-05).

Проверяется таблица 11 колонок с экранированием, шапка с хэшами, сводка,
детерминированный порядок (два экспорта побайтово равны, без времени
и абсолютных путей), формат ``outline`` с тем же составом данных и запрет
экспорта NDA-определения за пределы защищённого каталога.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from simorph.core.iml import (
    ImlDefinition,
    ImlDocument,
    ImlDynamics,
    ImlEntry,
    ImlProfileLink,
    ImlTerritory,
    ImlTransform,
    ImlWorldLink,
    check_export_location,
    definition_hash,
    definition_summary,
    export_name,
    render_definition_markdown,
    render_model_markdown,
)


def _definition() -> ImlDefinition:
    """Определение с полным набором полей и опасными для таблицы символами."""
    return ImlDefinition(
        schema_version="1.0",
        iml_id="IML-T-01-abcd",
        territory_id="T-01",
        source_profile_hash="sha256:" + "1" * 64,
        entries=[
            ImlEntry(
                key="zone.count",
                profile=ImlProfileLink.model_validate(
                    {"parameter_id": "П-01", "projection": "zone_count", "class": "C"}
                ),
                world=ImlWorldLink(object_id="Z-01", category="zone", asset="zone.glb"),
                rule="derived",
                transform=ImlTransform(op="count", params={"max": 12, "min": 1}),
                dynamics=ImlDynamics(model="agent.motion", state=["phase"], update="on_event"),
                note="строка с | и <br> внутри",
            ),
            ImlEntry(key="wind.speed", rule="manual", note=None),
        ],
    )


@pytest.mark.unit
def test_table_has_eleven_columns_and_all_keys() -> None:
    text = render_definition_markdown(_definition(), project_name="demo", seed=42)

    header = next(line for line in text.splitlines() if line.startswith("| Ключ |"))
    assert header.count("|") == 12  # 11 колонок + две границы
    assert "| zone.count |" in text
    assert "| wind.speed |" in text


@pytest.mark.unit
def test_header_contains_identifiers_and_hash() -> None:
    definition = _definition()

    text = render_definition_markdown(definition, project_name="demo", seed=42)

    assert "| iml_id | IML-T-01-abcd |" in text
    assert "| schema_version | 1.0 |" in text
    assert f"| хэш определения | {definition_hash(definition)} |" in text
    assert "| source_profile_hash | sha256:" in text
    assert "| seed | 42 |" in text


@pytest.mark.unit
def test_pipe_in_note_does_not_shift_columns() -> None:
    text = render_definition_markdown(_definition())

    row = next(line for line in text.splitlines() if line.startswith("| zone.count |"))
    assert row.count("|") - row.count(r"\|") == 12
    assert r"строка с \| и" in row


@pytest.mark.unit
def test_transform_and_dynamics_are_readable() -> None:
    text = render_definition_markdown(_definition())

    assert "count(max=12, min=1)" in text
    assert "agent.motion; state: phase; on_event" in text


@pytest.mark.unit
def test_empty_fields_are_dash_not_dropped() -> None:
    text = render_definition_markdown(_definition())

    row = next(line for line in text.splitlines() if line.startswith("| wind.speed |"))
    assert row.count("—") >= 6


@pytest.mark.unit
def test_summary_counts_entries() -> None:
    definition = _definition()

    counts = definition_summary(definition)

    assert counts == {"total": 2, "matched": 1, "unmatched": 1, "manual": 1, "errors": 0}
    text = render_definition_markdown(definition)
    assert "- всего ключей: 2" in text
    assert "- ручных: 1" in text


@pytest.mark.unit
def test_two_exports_are_byte_equal() -> None:
    first = render_definition_markdown(_definition(), project_name="demo", seed=42)
    second = render_definition_markdown(_definition(), project_name="demo", seed=42)

    assert first == second
    assert first.endswith("\n")


@pytest.mark.unit
def test_export_has_no_paths_or_time() -> None:
    text = render_definition_markdown(_definition(), project_name="demo")

    assert ":\\" not in text
    assert "/home/" not in text
    assert "2026-" not in text


@pytest.mark.unit
def test_outline_keeps_same_entries() -> None:
    definition = _definition()

    table = render_definition_markdown(definition, fmt="table")
    outline = render_definition_markdown(definition, fmt="outline")

    for entry in definition.entries:
        assert f"| {entry.key} |" in table
        assert f"- **{entry.key}**" in outline
    assert "преобразование: count(max=12, min=1)" in outline


@pytest.mark.unit
def test_unknown_format_is_rejected() -> None:
    with pytest.raises(ValueError):
        render_definition_markdown(_definition(), fmt="json")  # type: ignore[arg-type]


@pytest.mark.unit
def test_export_name_uses_project_stem() -> None:
    assert export_name(Path("examples/demo/project.json")) == "project.iml.md"


@pytest.mark.unit
def test_nda_export_needs_protected_root(tmp_path: Path) -> None:
    outside = tmp_path / "iml.md"
    protected = tmp_path / "nda"
    protected.mkdir()

    assert check_export_location(nda=True, destination=outside, roots=[protected])
    assert check_export_location(nda=True, destination=outside, roots=None)
    assert not check_export_location(nda=True, destination=protected / "iml.md", roots=[protected])
    assert not check_export_location(nda=False, destination=outside, roots=[protected])


@pytest.mark.unit
def test_territory_form_is_rendered_too() -> None:
    territory = ImlTerritory(
        territory_id="T-02",
        entries=[ImlEntry(key="a.key", rule="manual")],
    )

    text = render_definition_markdown(territory, fmt="outline")

    assert "# Определение ИМ: T-02" in text
    assert "- **a.key** · manual" in text


# --- вся модель: все территории и все ключи -------------------------------


def _model() -> ImlDocument:
    """Файл модели: две территории, у каждой свой набор ключей."""
    return ImlDocument(
        schema_version="1.0",
        iml_id="IML-ALL-0001",
        territories=[
            _definition(),
            ImlTerritory(
                territory_id="T-02",
                source_profile_hash="sha256:" + "2" * 64,
                entries=[
                    ImlEntry(
                        key="tree.density",
                        profile=ImlProfileLink.model_validate(
                            {"parameter_id": "П-07", "projection": "trees_per_zone", "class": "M"}
                        ),
                        world=ImlWorldLink(object_id="zone-*", category="tree"),
                        rule="one_to_many",
                    ),
                    ImlEntry(key="light.level", rule="manual"),
                ],
            ),
        ],
    )


@pytest.mark.unit
def test_model_export_contains_every_territory_and_key() -> None:
    model = _model()

    text = render_model_markdown(model, project_name="demo", seed=42)

    assert text.startswith("# Имитационная модель · demo")
    for territory in model.territories:
        assert f"## Территория {territory.territory_id}" in text
        for entry in territory.entries:
            assert f"| {entry.key} |" in text
    assert "## Сводка по модели" in text
    assert "- территорий: 2" in text


@pytest.mark.unit
def test_model_export_header_has_document_identifiers() -> None:
    model = _model()

    text = render_model_markdown(model, seed=7)

    assert "| iml_id | IML-ALL-0001 |" in text
    assert "| schema_version | 1.0 |" in text
    assert "| территорий | 2 |" in text
    assert f"| хэш определения | {definition_hash(model)} |" in text
    assert "| seed | 7 |" in text


@pytest.mark.unit
def test_model_summary_counts_all_territories() -> None:
    counts = definition_summary(_model())

    assert counts == {"total": 4, "matched": 2, "unmatched": 2, "manual": 2, "errors": 0}
    text = render_model_markdown(_model())
    assert "- всего ключей: 4" in text
    assert "- ручных: 2" in text


@pytest.mark.unit
def test_model_export_is_deterministic() -> None:
    first = render_model_markdown(_model(), project_name="demo", seed=42)
    second = render_model_markdown(_model(), project_name="demo", seed=42)

    assert first == second
    assert first.endswith("\n")
    assert ":\\" not in first


@pytest.mark.unit
def test_model_outline_keeps_every_key() -> None:
    model = _model()

    outline = render_model_markdown(model, fmt="outline")

    assert "| Ключ |" not in outline
    for territory in model.territories:
        for entry in territory.entries:
            assert f"- **{entry.key}**" in outline
