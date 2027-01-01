"""Persist unplayable-title watches and detect new catalog packs."""

from __future__ import annotations

import json
import logging

from sff.core.storage.settings import get_setting, set_setting
from sff.core.structs import Settings

logger = logging.getLogger(__name__)

_MAX_ITEMS = 80


def _parse_items(raw) -> list[dict]:
    try:
        data = json.loads(raw) if isinstance(raw, str) and raw else (raw or [])
    except Exception:
        data = []
    out = []
    seen = set()
    if isinstance(data, dict):
        data = data.get("items") or data.get("games") or []
    if not isinstance(data, list):
        return []
    for item in data:
        app_id = ""
        name = ""
        if isinstance(item, dict):
            app_id = str(item.get("app_id") or item.get("appid") or "").strip()
            name = str(item.get("name") or "").strip()
        else:
            app_id = str(item or "").strip()
        if not app_id.isdigit() or app_id in seen:
            continue
        seen.add(app_id)
        out.append({"app_id": app_id, "name": name})
        if len(out) >= _MAX_ITEMS:
            break
    return out


def _parse_seen(raw) -> dict[str, str]:
    try:
        data = json.loads(raw) if isinstance(raw, str) and raw else (raw or {})
    except Exception:
        data = {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for key, value in data.items():
        aid = str(key or "").strip()
        if aid.isdigit():
            out[aid] = str(value or "")
    return out


def load_items() -> list[dict]:
    return _parse_items(get_setting(Settings.KRAKEN_WATCHLIST) or "[]")


def load_seen() -> dict[str, str]:
    return _parse_seen(get_setting(Settings.KRAKEN_WATCHLIST_SEEN) or "{}")


def save_items(items: list[dict]) -> list[dict]:
    clean = _parse_items(items)
    set_setting(Settings.KRAKEN_WATCHLIST, json.dumps(clean[:_MAX_ITEMS]))
    return clean


def save_seen(seen: dict[str, str]) -> dict[str, str]:
    clean = _parse_seen(seen)
    set_setting(Settings.KRAKEN_WATCHLIST_SEEN, json.dumps(clean))
    return clean


def fingerprint(app_id, game_name="") -> str:
    try:
        from sff.network.crack_catalog import lookup
    except Exception:
        return ""
    entry = lookup(app_id, game_name) or {}
    hrefs = []
    for item in entry.get("fixes") or []:
        href = str((item or {}).get("href") or "").strip()
        if href:
            hrefs.append(href)
    hrefs = sorted(set(hrefs))
    bid = str(entry.get("buildid") or "").strip()
    parts = hrefs[:]
    if bid:
        parts.append(f"b:{bid}")
    return "|".join(parts)


def has_pack_fp(fp: str) -> bool:
    return any(part and not part.startswith("b:") for part in str(fp or "").split("|"))


def href_key(fp: str) -> str:
    return "|".join(part for part in str(fp or "").split("|") if part and not part.startswith("b:"))


def snapshot(app_id, game_name="") -> str:
    fp = fingerprint(app_id, game_name)
    seen = load_seen()
    seen[str(app_id)] = fp
    save_seen(seen)
    return fp


def set_watch(app_id, game_name="", enabled=True) -> list[dict]:
    aid = str(app_id or "").strip()
    if not aid.isdigit():
        return load_items()
    items = [row for row in load_items() if row["app_id"] != aid]
    if enabled:
        items.insert(0, {"app_id": aid, "name": str(game_name or "").strip()})
        snapshot(aid, game_name)
    else:
        seen = load_seen()
        seen.pop(aid, None)
        save_seen(seen)
    return save_items(items)


def catalog_pack_fields(app_id=None, game_name="") -> dict:
    try:
        from sff.network.crack_catalog import lookup, pick_fix
    except Exception:
        return {"catalog_pack": False, "crack_buildid": ""}
    entry = lookup(app_id, game_name)
    fix = pick_fix(entry) if entry else None
    bid = str((entry or {}).get("buildid") or (fix or {}).get("buildid") or "").strip()
    return {
        "catalog_pack": bool(fix and fix.get("href")),
        "crack_buildid": bid,
    }


def scan_new_packs() -> list[dict]:
    """Compare catalog fingerprints for watched titles. First sighting is silent."""
    try:
        from sff.network.crack_catalog import prefetch
        prefetch()
    except Exception as exc:
        logger.debug("watchlist catalog prefetch failed: %s", exc)
        return []
    items = load_items()
    if not items:
        return []
    seen = load_seen()
    next_seen = dict(seen)
    hits = []
    for item in items:
        aid = item["app_id"]
        name = item.get("name") or ""
        fp = fingerprint(aid, name)
        old = seen.get(aid)
        next_seen[aid] = fp
        if old is None:
            continue
        if not has_pack_fp(fp):
            continue
        if href_key(fp) == href_key(old):
            continue
        arrived = not has_pack_fp(old)
        hits.append({
            "app_id": aid,
            "name": name or f"App {aid}",
            "fingerprint": fp,
            "new_pack": arrived,
        })
    save_seen(next_seen)
    return hits
