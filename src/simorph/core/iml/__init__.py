"""Определение имитационной модели: модели, схема, хранилище и подача в генерацию.

Пакет не зависит от Qt: те же функции используют окно «Имитационная
модель» (этап 19), CLI (этап 20) и тесты. Определение — отдельный
sidecar-документ рядом с проектом, поэтому правка словаря не меняет уже
построенные экземпляры: раскладка строится заново только явной командой.
"""

from __future__ import annotations

from simorph.core.iml.bootstrap import BootstrapResult, bootstrap_definition, normalize_key
from simorph.core.iml.mapping import (
    apply_definition,
    build_layout_with_iml,
    mark_scene_built_with_iml,
    scene_hash_with_iml,
    transform_value,
)
from simorph.core.iml.model import (
    AUTO_NOTE,
    IML_SCHEMA_VERSION,
    KEY_PATTERN,
    UNMATCHED_NOTE,
    ImlDefinition,
    ImlDocument,
    ImlDynamics,
    ImlEntry,
    ImlPayload,
    ImlProfileLink,
    ImlRule,
    ImlTerritory,
    ImlTransform,
    ImlWorldLink,
    check_definition,
    definition_of,
    iml_id_for,
)
from simorph.core.iml.schema import (
    IML_SCHEMA_FILE,
    IML_SCHEMA_ID,
    build_iml_schema,
    iml_schema_path,
    load_iml_schema,
    parse_iml_payload,
    validate_iml_payload,
)
from simorph.core.iml.store import (
    IML_SUFFIX,
    MAX_BYTES_PER_TERRITORY,
    MAX_KEYS_PER_TERRITORY,
    LoadedDefinition,
    SavedDefinition,
    check_nda_location,
    definition_hash,
    definition_issues,
    dump_definition,
    iml_path,
    load_definition,
    read_iml_identity,
    save_definition,
)

__all__ = [
    "AUTO_NOTE",
    "IML_SCHEMA_FILE",
    "IML_SCHEMA_ID",
    "IML_SCHEMA_VERSION",
    "IML_SUFFIX",
    "KEY_PATTERN",
    "MAX_BYTES_PER_TERRITORY",
    "MAX_KEYS_PER_TERRITORY",
    "UNMATCHED_NOTE",
    "BootstrapResult",
    "ImlDefinition",
    "ImlDocument",
    "ImlDynamics",
    "ImlEntry",
    "ImlPayload",
    "ImlProfileLink",
    "ImlRule",
    "ImlTerritory",
    "ImlTransform",
    "ImlWorldLink",
    "LoadedDefinition",
    "SavedDefinition",
    "apply_definition",
    "bootstrap_definition",
    "build_iml_schema",
    "build_layout_with_iml",
    "check_definition",
    "check_nda_location",
    "definition_hash",
    "definition_issues",
    "definition_of",
    "dump_definition",
    "iml_id_for",
    "iml_path",
    "iml_schema_path",
    "load_definition",
    "load_iml_schema",
    "mark_scene_built_with_iml",
    "normalize_key",
    "parse_iml_payload",
    "read_iml_identity",
    "save_definition",
    "scene_hash_with_iml",
    "transform_value",
    "validate_iml_payload",
]
