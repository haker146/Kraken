#!/usr/bin/env python3
"""Validate crackfiles.json (and optional protection_overrides.json)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sff.network.crackfiles_schema import validate_file  # noqa: E402


def _validate_overrides(path: Path) -> list[str]:
    import json
    import re

    errors = []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return ["protection_overrides.json must be an object keyed by appid"]
    date_re = re.compile(r"^\d{4}-\d{2}-\d{2}")
    for key, value in raw.items():
        if not str(key).isdigit():
            errors.append(f"{key}: key must be a numeric appid")
            continue
        if not isinstance(value, dict):
            errors.append(f"{key}: value must be an object")
            continue
        if not str(value.get("protection") or value.get("drm") or "").strip():
            errors.append(f"{key}: protection is required")
        for field in ("as_of", "verified_at", "denuvo_removed_at"):
            stamp = value.get(field)
            if stamp and not date_re.match(str(stamp)):
                errors.append(f"{key}.{field} must be YYYY-MM-DD")
        evidence = value.get("evidence")
        if evidence is not None and not isinstance(evidence, list):
            errors.append(f"{key}.evidence must be a list")
    return errors


def main(argv: list[str]) -> int:
    target = Path(argv[1]) if len(argv) > 1 else ROOT / "crackfiles.json"
    errors = validate_file(target)
    overrides = ROOT / "protection_overrides.json"
    if overrides.is_file():
        errors.extend(_validate_overrides(overrides))
    if errors:
        print("\n".join(errors))
        return 1
    print(f"ok: {target}")
    if overrides.is_file():
        print(f"ok: {overrides}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
