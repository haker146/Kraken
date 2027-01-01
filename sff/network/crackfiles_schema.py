"""Lightweight crackfiles.json checks used by CI and catalog load."""

from __future__ import annotations

import json
import re
from pathlib import Path

ALLOWED_BADGES = {
    "crack only",
    "crack",
    "crackfix",
    "update",
    "hotfix",
    "online-fix",
    "steamstub",
    "dlc",
}
ALLOWED_PLATFORMS = {"windows", "linux", "macos"}
_SHA = re.compile(r"^[0-9a-fA-F]{64}$")
_NUM = re.compile(r"^[0-9]{1,12}$")


def _num_ok(value) -> bool:
    if value is None or value == "":
        return True
    if isinstance(value, int) and value > 0:
        return True
    return bool(_NUM.fullmatch(str(value).strip()))


def _hash_items(raw) -> list[str]:
    errors = []
    if raw is None:
        return errors
    if not isinstance(raw, list):
        return ["target_hashes must be an array"]
    for i, item in enumerate(raw):
        if isinstance(item, str):
            if not _SHA.fullmatch(item):
                errors.append(f"target_hashes[{i}] is not a SHA-256")
            continue
        if not isinstance(item, dict):
            errors.append(f"target_hashes[{i}] must be an object or SHA-256 string")
            continue
        digest = str(item.get("sha256") or "").strip()
        if not _SHA.fullmatch(digest):
            errors.append(f"target_hashes[{i}].sha256 is not a SHA-256")
    return errors


def validate_entries(data) -> list[str]:
    if isinstance(data, dict):
        data = data.get("games") or data.get("entries") or []
    if not isinstance(data, list):
        return ["crackfiles.json must be a JSON array (or {games:[...]})"]
    errors = []
    seen_app = {}
    for idx, raw in enumerate(data):
        loc = f"entries[{idx}]"
        if not isinstance(raw, dict):
            errors.append(f"{loc} is not an object")
            continue
        name = str(raw.get("name") or "").strip()
        if not name:
            errors.append(f"{loc}.name is required")
        appid = raw.get("appid", raw.get("app_id"))
        if appid not in (None, "") and not _num_ok(appid):
            errors.append(f"{loc}.appid must be numeric")
        if _num_ok(appid) and str(appid or "").strip():
            aid = str(appid).strip()
            prev = seen_app.get(aid)
            if prev is not None:
                errors.append(f"{loc}.appid {aid} duplicates entries[{prev}]")
            else:
                seen_app[aid] = idx
        if not _num_ok(raw.get("buildid")):
            errors.append(f"{loc}.buildid must be numeric")
        platform = str(raw.get("platform") or "").strip().lower()
        if platform and platform not in ALLOWED_PLATFORMS:
            errors.append(f"{loc}.platform must be windows|linux|macos")
        conf = raw.get("confidence")
        if conf is not None and not (isinstance(conf, int) and 0 <= conf <= 100):
            errors.append(f"{loc}.confidence must be 0-100")
        for field in ("source_crack", "original_download"):
            if raw.get(field) is not None and not isinstance(raw.get(field), list):
                errors.append(f"{loc}.{field} must be an array of URLs")
        for j, item in enumerate(raw.get("fixes") or []):
            floc = f"{loc}.fixes[{j}]"
            if not isinstance(item, dict):
                errors.append(f"{floc} is not an object")
                continue
            href = str(item.get("href") or "").strip()
            if not href:
                errors.append(f"{floc}.href is required")
            elif not re.match(r"^https?://", href, re.I):
                errors.append(f"{floc}.href must be http(s)")
            if not _num_ok(item.get("buildid")):
                errors.append(f"{floc}.buildid must be numeric")
            plat = str(item.get("platform") or "").strip().lower()
            if plat and plat not in ALLOWED_PLATFORMS:
                errors.append(f"{floc}.platform must be windows|linux|macos")
            fconf = item.get("confidence")
            if fconf is not None and not (isinstance(fconf, int) and 0 <= fconf <= 100):
                errors.append(f"{floc}.confidence must be 0-100")
            for badge in item.get("badges") or []:
                if str(badge).strip().lower() not in ALLOWED_BADGES:
                    errors.append(
                        f"{floc}.badges contains {badge!r} — allowlist: {sorted(ALLOWED_BADGES)}"
                    )
            errors.extend(f"{floc}.{msg}" for msg in _hash_items(item.get("target_hashes")))
    return errors


def validate_file(path) -> list[str]:
    path = Path(path)
    if not path.is_file():
        return [f"{path} does not exist"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"{path} is not valid JSON: {exc}"]
    return validate_entries(data)
