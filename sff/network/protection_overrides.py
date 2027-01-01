"""AppID → protection overrides hosted next to crackfiles.json on Ship-hold."""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from urllib.parse import quote

import httpx

from sff.core.strings import GITHUB_USERNAME, REPO_NAME

CRACK_DATA_BRANCH = "Ship-hold"
CRACK_RELEASE_TAG = "ship-hold"

logger = logging.getLogger(__name__)

OVERRIDE_FILENAME = "protection_overrides.json"
_TTL = 6 * 3600.0
_TIMEOUT = 10.0

_lock = threading.Lock()
_cache: dict[str, dict] = {}
_cache_time = 0.0
_fetching = False


def override_urls() -> tuple[str, ...]:
    branch = quote(CRACK_DATA_BRANCH, safe="")
    return (
        f"https://github.com/{GITHUB_USERNAME}/{REPO_NAME}/releases/download/"
        f"{CRACK_RELEASE_TAG}/{OVERRIDE_FILENAME}",
        f"https://raw.githubusercontent.com/{GITHUB_USERNAME}/{REPO_NAME}/"
        f"{branch}/{OVERRIDE_FILENAME}",
        f"https://github.com/{GITHUB_USERNAME}/{REPO_NAME}/raw/refs/heads/"
        f"{branch}/{OVERRIDE_FILENAME}",
    )


def _local_paths() -> list[Path]:
    root = Path(__file__).resolve().parents[2]
    return [
        Path("protection_overrides.json"),
        root / "protection_overrides.json",
    ]


def _normalize_record(app_id: str, raw: dict) -> dict:
    prot = str(raw.get("protection") or raw.get("drm") or "").strip()
    removed = bool(raw.get("denuvo_removed"))
    if not removed and "removed" in prot.lower() and "denuvo" in prot.lower():
        removed = True
    evidence = raw.get("evidence") if isinstance(raw.get("evidence"), list) else []
    return {
        "appid": str(app_id),
        "protection": prot,
        "denuvo_removed": removed,
        "denuvo_removed_at": str(raw.get("denuvo_removed_at") or "").strip() or None,
        "source": str(raw.get("source") or "").strip(),
        "verified_at": str(raw.get("verified_at") or "").strip(),
        "as_of": str(raw.get("as_of") or "").strip(),
        "confidence": raw.get("confidence"),
        "notes": str(raw.get("notes") or "").strip(),
        "slug": str(raw.get("slug") or "").strip().lower(),
        "evidence": evidence,
    }


def _parse(raw) -> dict[str, dict]:
    if not isinstance(raw, dict):
        return {}
    out = {}
    for key, value in raw.items():
        aid = str(key).strip()
        if not aid.isdigit() or not isinstance(value, dict):
            continue
        out[aid] = _normalize_record(aid, value)
    return out


def _load_local() -> dict[str, dict]:
    for path in _local_paths():
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            parsed = _parse(data)
            if parsed:
                return parsed
        except Exception as exc:
            logger.debug("protection overrides %s: %s", path, exc)
    return {}


def _fetch_url(url: str) -> dict[str, dict]:
    try:
        resp = httpx.get(
            url,
            follow_redirects=True,
            timeout=_TIMEOUT,
            headers={"User-Agent": "Kraken-ProtectionOverrides/1.0", "Accept": "application/json"},
        )
        if resp.status_code != 200:
            return {}
        return _parse(resp.json())
    except Exception as exc:
        logger.debug("protection overrides %s: %s", url, exc)
        return {}


def prefetch(force: bool = False) -> None:
    global _cache, _cache_time, _fetching
    with _lock:
        if not force and _cache and (time.time() - _cache_time) < _TTL:
            return
        if _fetching:
            return
        _fetching = True
    try:
        merged = _load_local()
        for url in override_urls():
            remote = _fetch_url(url)
            if remote:
                merged = {**merged, **remote}
                break
        with _lock:
            if merged or force or not _cache:
                _cache = merged
                _cache_time = time.time()
    finally:
        with _lock:
            _fetching = False


def lookup_override(app_id=None, slug: str = "") -> dict | None:
    prefetch()
    aid = str(app_id or "").strip()
    if aid and aid in _cache:
        return dict(_cache[aid])
    key = str(slug or "").strip().lower()
    if key:
        for rec in _cache.values():
            if rec.get("slug") == key:
                return dict(rec)
    return None


def denuvo_removed_override(app_id=None, slug: str = "") -> bool:
    rec = lookup_override(app_id, slug)
    return bool(rec and rec.get("denuvo_removed"))
