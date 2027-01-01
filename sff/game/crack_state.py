"""Persisted per-app crack apply state (applied / verified / stale / pin)."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path

from sff.core.utils import sff_data_dir

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_STATE_NAME = "crack_state.json"


def _path() -> Path:
    return sff_data_dir() / _STATE_NAME


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_all() -> dict:
    path = _path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        logger.debug("crack_state load failed: %s", exc)
        return {}


def get(app_id) -> dict:
    return dict(load_all().get(str(app_id or "").strip()) or {})


def save(app_id, patch: dict) -> dict:
    aid = str(app_id or "").strip()
    if not aid:
        return {}
    with _lock:
        data = load_all()
        rec = dict(data.get(aid) or {})
        rec.update({k: v for k, v in (patch or {}).items() if v is not None})
        rec["app_id"] = aid
        rec["updated_at"] = _now()
        data[aid] = rec
        dest = _path()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return dict(rec)


def clear(app_id) -> None:
    aid = str(app_id or "").strip()
    with _lock:
        data = load_all()
        if aid in data:
            data.pop(aid, None)
            _path().write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def file_sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def refresh_stale(app_id, installed_buildid: str = "", game_dir=None) -> dict:
    rec = get(app_id)
    if not rec.get("applied"):
        return rec
    stale = False
    reason = ""
    pinned = str(rec.get("applied_buildid") or rec.get("pinned_buildid") or "").strip()
    current = str(installed_buildid or "").strip()
    if pinned and current and pinned != current:
        stale = True
        reason = f"Steam build moved {pinned} → {current}"
    files = rec.get("applied_files") or []
    root = Path(game_dir) if game_dir else None
    if root and root.is_dir() and files and not stale:
        mismatch = []
        for item in files:
            rel = str((item or {}).get("path") or "").strip()
            want = str((item or {}).get("sha256") or "").strip().lower()
            if not rel or not want:
                continue
            suffix = Path(rel).suffix.lower()
            if suffix not in {".exe", ".dll"}:
                continue
            target = root / rel
            if not target.is_file():
                mismatch.append(rel)
                continue
            try:
                if file_sha256(target).lower() != want:
                    mismatch.append(rel)
            except Exception:
                mismatch.append(rel)
        if mismatch:
            stale = True
            reason = "Steam (or another tool) overwrote: " + ", ".join(mismatch[:4])
    if rec.get("stale") != stale or rec.get("stale_reason") != reason:
        rec = save(app_id, {"stale": stale, "stale_reason": reason})
    else:
        rec["stale"] = stale
        rec["stale_reason"] = reason
    return rec
