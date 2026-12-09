"""Профиль заказчика: спецификация, импорт, проекция, полнота, NDA, экспорт.

Пакет не зависит от Qt: те же функции использует CLI и интерфейс, поэтому
проверка профиля в редакторе и в headless-прогоне даёт одинаковый результат.
"""

from __future__ import annotations

from simorph.core.profile.completeness import (
    Completeness,
    completeness,
    territory_completeness,
)
from simorph.core.profile.exclusion import (
    ExclusionResult,
    TerritoryNotFoundError,
    exclude_territory,
    restore_territory,
)
from simorph.core.profile.exporting import (
    PROFILE_EXPORT_VERSION,
    export_profile_payload,
    profile_hash,
    profile_payload,
    sanitize_paths,
)
from simorph.core.profile.import_source import (
    ImportEntry,
    ImportKind,
    ImportSource,
    load_import_source,
    load_import_source_text,
)
from simorph.core.profile.importing import (
    ImportedProfile,
    JsonPositionError,
    UnknownField,
    import_profile_payload,
    import_profile_text,
    parse_profile_json,
)
from simorph.core.profile.merge import (
    CONFIRM_FIELDS,
    ConflictAction,
    CustomerMatch,
    MergeConflictError,
    MergeError,
    MergeResult,
    TerritoryConflict,
    match_customer,
    merge_profiles,
    next_territory_id,
    normalize_name,
    normalize_value,
    territory_key,
    unique_display_name,
)
from simorph.core.profile.nda import (
    NdaViolation,
    check_nda_export,
    is_nda_path,
    nda_roots,
)
from simorph.core.profile.projection import (
    ProjectionEntry,
    ProjectionResult,
    UncoveredParameter,
    project_profile,
    project_territory,
)
from simorph.core.profile.reference import build_reference_profile
from simorph.core.profile.registry import (
    REGISTRY_SCHEMA_PREFIX,
    ProfileRegistry,
    RegistryCustomer,
    RegistryProfile,
    is_registry_payload,
    parse_registry,
    registry_to_section,
    territory_from_registry,
)
from simorph.core.profile.schema import (
    MAX_SCHEMA_ERRORS,
    SCHEMA_FILES,
    SCHEMA_VERSIONS,
    SchemaIssue,
    build_profile_schema,
    detect_version,
    load_schema,
    pointer_position,
    validate_profile_payload,
)
from simorph.core.profile.spec import (
    BLOCK_TITLES,
    CUSTOMER_CODES,
    PROFILE_SPEC,
    SPEC_BY_ID,
    ParameterSpec,
    spec_by_block,
)

__all__ = [
    "BLOCK_TITLES",
    "CONFIRM_FIELDS",
    "CUSTOMER_CODES",
    "MAX_SCHEMA_ERRORS",
    "PROFILE_EXPORT_VERSION",
    "PROFILE_SPEC",
    "REGISTRY_SCHEMA_PREFIX",
    "SCHEMA_FILES",
    "SCHEMA_VERSIONS",
    "SPEC_BY_ID",
    "Completeness",
    "ConflictAction",
    "CustomerMatch",
    "ExclusionResult",
    "ImportEntry",
    "ImportKind",
    "ImportSource",
    "ImportedProfile",
    "JsonPositionError",
    "MergeConflictError",
    "MergeError",
    "MergeResult",
    "NdaViolation",
    "ParameterSpec",
    "ProfileRegistry",
    "ProjectionEntry",
    "ProjectionResult",
    "RegistryCustomer",
    "RegistryProfile",
    "SchemaIssue",
    "TerritoryConflict",
    "TerritoryNotFoundError",
    "UncoveredParameter",
    "UnknownField",
    "build_profile_schema",
    "build_reference_profile",
    "check_nda_export",
    "completeness",
    "detect_version",
    "exclude_territory",
    "export_profile_payload",
    "import_profile_payload",
    "import_profile_text",
    "is_nda_path",
    "is_registry_payload",
    "load_import_source",
    "load_import_source_text",
    "load_schema",
    "match_customer",
    "merge_profiles",
    "nda_roots",
    "next_territory_id",
    "normalize_name",
    "normalize_value",
    "parse_profile_json",
    "parse_registry",
    "pointer_position",
    "profile_hash",
    "profile_payload",
    "project_profile",
    "project_territory",
    "registry_to_section",
    "restore_territory",
    "sanitize_paths",
    "spec_by_block",
    "territory_completeness",
    "territory_from_registry",
    "territory_key",
    "unique_display_name",
    "validate_profile_payload",
]
