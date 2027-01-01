"""r/CrackWatch as a signal only. Never unlocks Apply; never claims a pack exists."""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
import httpx

from sff.core.utils import sff_data_dir

logger = logging.getLogger(__name__)

_SEARCH = "https://www.reddit.com/r/CrackWatch/search.json"
_UA = "KrakenCrackWatch/1.0 (desktop; +https://github.com/haker146/Kraken)"
_TTL = 6 * 3600.0
_TIMEOUT = 12.0
_STALE_DAYS = 90

KINDS = ("released", "denuvo_removed", "update_crack", "request", "unrelated")

_FLAIR = (
    (re.compile(r"crack\s*request|request", re.I), "request"),
    (re.compile(r"denuvo\s*removed|drm\s*removed", re.I), "denuvo_removed"),
    (re.compile(r"\bdenuvo\b", re.I), "unrelated"),
    (re.compile(r"cracked|release|nfo|scene", re.I), "released"),
)

_TITLE = (
    (re.compile(r"\b(any|looking for|need|request(ing)?)\b.{0,24}\bcrack\b|\bcrack\s*request\b", re.I), "request"),
    (re.compile(r"denuvo.{0,40}(removed|stripped|dropped|retired)|(removed|stripped).{0,24}denuvo", re.I), "denuvo_removed"),
    (re.compile(r"\b(update|hotfix|crackfix|crack fix)\b.{0,24}\b(crack|release)\b|\b(crack|release).{0,24}\b(update|hotfix)\b", re.I), "update_crack"),
    (re.compile(r"\b(cracked|crack released|scene release|released by)\b", re.I), "released"),
    (re.compile(r"\b(fitgirl|dodi|repack)\b", re.I), "released"),
)


def _cache_path(key: str) -> Path:
    folder = sff_data_dir() / "crackwatch_cache"
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^a-zA-Z0-9._-]+", "_", key)[:80]
    return folder / f"{safe}.json"


def _load_cache(key: str) -> dict | None:
    path = _cache_path(key)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if time.time() - float(data.get("cached_at") or 0) > _TTL:
        return None
    payload = data.get("payload")
    return payload if isinstance(payload, dict) else None


def _save_cache(key: str, payload: dict) -> None:
    try:
        _cache_path(key).write_text(
            json.dumps({"cached_at": time.time(), "payload": payload}, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as exc:
        logger.debug("crackwatch cache write: %s", exc)


def classify_post(flair: str, title: str) -> str:
    blob_flair = str(flair or "").strip()
    blob_title = str(title or "").strip()
    for rx, kind in _FLAIR:
        if blob_flair and rx.search(blob_flair):
            if kind == "unrelated" and re.search(r"removed|stripped|dropped", blob_title, re.I):
                return "denuvo_removed"
            return kind
    for rx, kind in _TITLE:
        if blob_title and rx.search(blob_title):
            return kind
    if not blob_flair and not blob_title:
        return "unrelated"
    return ""


def _age_days(created_utc) -> int | None:
    try:
        ts = float(created_utc)
    except (TypeError, ValueError):
        return None
    now = time.time()
    if ts <= 0 or ts > now + 86400:
        return None
    return max(0, int((now - ts) / 86400))


def _as_of(created_utc) -> str:
    try:
        ts = float(created_utc)
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _empty(query: str) -> dict:
    return {
        "ok": False,
        "kind": "",
        "active": False,
        "stale": False,
        "as_of": "",
        "age_days": None,
        "title": "",
        "flair": "",
        "url": "",
        "permalink": "",
        "repack": False,
        "query": query,
        "posts": [],
        "ambiguous": [],
        "source": "reddit_crackwatch",
    }


def lookup_signal(game_name: str, app_id="") -> dict:
    """Deterministic CrackWatch signal. Request ≠ crack. Reddit never unlocks Apply."""
    name = str(game_name or "").strip()
    aid = str(app_id or "").strip()
    query = name or aid
    if not query:
        return _empty("")
    cache_key = aid if aid.isdigit() else query.lower()
    cached = _load_cache(cache_key)
    if cached:
        return cached

    params = {
        "q": query[:80],
        "restrict_sr": "1",
        "sort": "new",
        "t": "year",
        "limit": "15",
        "raw_json": "1",
    }
    try:
        resp = httpx.get(
            _SEARCH,
            params=params,
            timeout=_TIMEOUT,
            follow_redirects=True,
            headers={"User-Agent": _UA, "Accept": "application/json"},
        )
        if resp.status_code != 200:
            logger.debug("crackwatch %s -> %s", query, resp.status_code)
            empty = _empty(query)
            _save_cache(cache_key, empty)
            return empty
        data = resp.json()
    except Exception as exc:
        logger.debug("crackwatch fetch: %s", exc)
        return _empty(query)

    children = ((data.get("data") or {}).get("children") or []) if isinstance(data, dict) else []
    posts = []
    ambiguous = []
    for child in children:
        rec = (child or {}).get("data") or {}
        title = str(rec.get("title") or "").strip()
        flair = str(rec.get("link_flair_text") or "").strip()
        if not title:
            continue
        kind = classify_post(flair, title)
        permalink = str(rec.get("permalink") or "").strip()
        url = f"https://www.reddit.com{permalink}" if permalink.startswith("/") else str(rec.get("url") or "")
        age = _age_days(rec.get("created_utc"))
        item = {
            "kind": kind or "unrelated",
            "title": title[:240],
            "flair": flair,
            "url": url,
            "as_of": _as_of(rec.get("created_utc")),
            "age_days": age,
            "stale": bool(age is not None and age > _STALE_DAYS),
            "repack": bool(re.search(r"\b(fitgirl|dodi|repack)\b", title, re.I)),
        }
        posts.append(item)
        if not kind:
            ambiguous.append(item)

    # Prefer the newest non-request signal; request never wins over a later release.
    best = None
    for preferred in ("released", "update_crack", "denuvo_removed"):
        fresh = [p for p in posts if p["kind"] == preferred and not p["stale"]]
        if fresh:
            best = min(fresh, key=lambda p: p.get("age_days") if p.get("age_days") is not None else 9999)
            break
    if best is None:
        stale_rel = [p for p in posts if p["kind"] in ("released", "update_crack", "denuvo_removed")]
        if stale_rel:
            best = min(stale_rel, key=lambda p: p.get("age_days") if p.get("age_days") is not None else 9999)
        else:
            req = [p for p in posts if p["kind"] == "request" and not p["stale"]]
            best = req[0] if req else (posts[0] if posts else None)

    payload = _empty(query)
    payload["ok"] = bool(posts)
    payload["posts"] = posts[:12]
    payload["ambiguous"] = ambiguous[:6]
    if best:
        payload.update({
            "kind": best["kind"],
            "active": bool(best["kind"] in ("released", "update_crack") and not best["stale"]),
            "stale": bool(best["stale"]),
            "as_of": best["as_of"],
            "age_days": best["age_days"],
            "title": best["title"],
            "flair": best["flair"],
            "url": best["url"],
            "permalink": best["url"],
            "repack": bool(best.get("repack")),
        })
    _save_cache(cache_key, payload)
    return payload
