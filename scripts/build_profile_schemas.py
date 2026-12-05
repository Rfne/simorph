"""Публикация схем профиля (T14-01, T14-02).

Схемы не пишутся руками: они генерируются из pydantic-моделей, поэтому
изменение модели сразу видно в диффе, а тест синхронности не даёт забыть
перегенерировать файлы. Один и тот же текст кладётся в три места:

- ``src/simorph/schemas`` — внутрь wheel через ``package-data``;
- ``schemas`` — опубликованный контракт в корне репозитория;
- ``docs/schemas`` — тот же контракт рядом с документацией.

Запуск: ``python scripts/build_profile_schemas.py``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:  # pragma: no cover - запуск без установки
    sys.path.insert(0, str(ROOT / "src"))

from simorph.core.profile.schema import (  # noqa: E402 - путь добавляется выше
    SCHEMA_FILES,
    SCHEMA_VERSIONS,
    build_profile_schema,
)

#: Куда публикуются схемы.
TARGET_DIRS: tuple[Path, ...] = (
    ROOT / "src" / "simorph" / "schemas",
    ROOT / "schemas",
    ROOT / "docs" / "schemas",
)


def main() -> int:
    written: list[Path] = []
    for version in SCHEMA_VERSIONS:
        text = (
            json.dumps(
                build_profile_schema(version),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n"
        )
        name = SCHEMA_FILES[version]
        for directory in TARGET_DIRS:
            directory.mkdir(parents=True, exist_ok=True)
            target = directory / name
            target.write_text(text, encoding="utf-8", newline="\n")
            written.append(target)
            print(f"{version}: {target.relative_to(ROOT)}")
    return 0 if written else 1


if __name__ == "__main__":  # pragma: no cover - точка входа скрипта
    raise SystemExit(main())
