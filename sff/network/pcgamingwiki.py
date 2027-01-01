"""PCGamingWiki protection lookup. Cargo + wikitext, cached. No API key."""

from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from urllib.parse import quote as _quote_path

import httpx

from sff.core.utils import sff_data_dir

logger = logging.getLogger(__name__)

_API = "https://www.pcgamingwiki.com/w/api.php"
_APPID = "https://www.pcgamingwiki.com/api/appid.php"
_UA = "KrakenProtection/1.0 (https://github.com/haker146/Kraken)"
_TTL = 12 * 3600.0
_TIMEOUT = 12.0

_DRM_ROW = re.compile(
    r"\{\{\s*DRM/(?:row|Denuvo)[^|}]*\|([^}|]+)\|([^}]*)\}\}",
    re.I,
)
_DRM_SIMPLE = re.compile(r"\{\{\s*DRM\s*\|([^}]+)\}\}", re.I)


def _cache_path(app_id: str) -> Path:
    folder = sff_data_dir() / "pcgw_cache"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{app_id}.json"


def _load_cache(app_id: str) -> dict | None:
    path = _cache_path(app_id)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if time.time() - float(data.get("cached_at") or 0) > _TTL:
        return None
    return data.get("payload") if isinstance(data.get("payload"), dict) else None


def _save_cache(app_id: str, payload: dict) -> None:
    try:
        _cache_path(app_id).write_text(
            json.dumps({"cached_at": time.time(), "payload": payload}, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as exc:
        logger.debug("pcgw cache write: %s", exc)


def _get(url: str, params: dict | None = None) -> dict | str | None:
    try:
        resp = httpx.get(
            url,
            params=params,
            timeout=_TIMEOUT,
            follow_redirects=True,
            headers={"User-Agent": _UA, "Accept": "application/json, text/plain"},
        )
        if resp.status_code != 200:
            logger.debug("pcgw %s -> %s", url, resp.status_code)
            return None
        ctype = (resp.headers.get("content-type") or "").lower()
        if "json" in ctype:
            return resp.json()
        return resp.text
    except Exception as exc:
        logger.debug("pcgw fetch: %s", exc)
        return None


def _page_from_cargo(app_id: str) -> str:
    data = _get(_API, {
        "action": "cargoquery",
        "tables": "Infobox_game",
        "fields": "Infobox_game._pageName=title,Infobox_game.Steam_AppID",
        "where": f"Infobox_game.Steam_AppID HOLDS '{app_id}'",
        "limit": "1",
        "format": "json",
    })
    if not isinstance(data, dict):
        return ""
    rows = data.get("cargoquery") or []
    if not rows:
        return ""
    title = ((rows[0] or {}).get("title") or {}).get("title") or ""
    return str(title).strip()


def _page_from_appid(app_id: str) -> str:
    try:
        resp = httpx.get(
            _APPID,
            params={"appid": app_id},
            timeout=_TIMEOUT,
            follow_redirects=True,
            headers={"User-Agent": _UA},
        )
    except Exception:
        return ""
    url = str(resp.url or "")
    if "/wiki/" not in url:
        return ""
    slug = url.split("/wiki/", 1)[-1].split("?", 1)[0]
    return slug.replace("_", " ").strip()


def _wikitext(title: str) -> str:
    data = _get(_API, {
        "action": "parse",
        "page": title,
        "prop": "wikitext",
        "format": "json",
        "redirects": "1",
    })
    if not isinstance(data, dict):
        return ""
    return str(((data.get("parse") or {}).get("wikitext") or {}).get("*") or "")


def _extract(wikitext: str) -> tuple[str, bool, str]:
    quotes = []
    removed = False
    bits = []
    for match in _DRM_ROW.finditer(wikitext or ""):
        name = str(match.group(1) or "").strip()
        note = str(match.group(2) or "").strip()
        if not name:
            continue
        quotes.append(match.group(0)[:180])
        bits.append(name)
        if re.search(r"removed|stripped|dropped|retired", f"{name} {note}", re.I):
            removed = True
    if not bits:
        for match in _DRM_SIMPLE.finditer(wikitext or ""):
            inner = str(match.group(1) or "")
            quotes.append(match.group(0)[:180])
            bits.append(inner)
            if re.search(r"removed|stripped|dropped|retired", inner, re.I):
                removed = True
    if not bits and re.search(r"denuvo", wikitext or "", re.I):
        bits.append("Denuvo")
        quotes.append("denuvo")
        if re.search(r"denuvo.{0,48}(removed|stripped|dropped|retired)", wikitext or "", re.I):
            removed = True
    text = " + ".join(dict.fromkeys(bits))
    if removed and "denuvo" in text.lower() and "removed" not in text.lower():
        text = "Denuvo removed by developer"
    return text, removed, " | ".join(quotes[:3])


def lookup_drm(app_id, game_name: str = "", *, cache_only: bool = False) -> dict:
    aid = str(app_id or "").strip()
    empty = {
        "ok": False,
        "protection": "",
        "denuvo_removed": False,
        "quote": "",
        "url": "",
        "title": "",
        "as_of": "",
    }
    if not aid.isdigit():
        return empty
    cached = _load_cache(aid)
    if cached:
        return cached
    if cache_only:
        return empty
    title = _page_from_cargo(aid) or _page_from_appid(aid)
    if not title and game_name:
        data = _get(_API, {
            "action": "query",
            "list": "search",
            "srsearch": str(game_name)[:80],
            "srlimit": "1",
            "format": "json",
        })
        if isinstance(data, dict):
            hits = ((data.get("query") or {}).get("search") or [])
            if hits:
                title = str(hits[0].get("title") or "")
    if not title:
        _save_cache(aid, empty)
        return empty
    wiki = _wikitext(title)
    protection, removed, quote = _extract(wiki)
    slug = _quote_path(title.replace(" ", "_"), safe="()!'")
    payload = {
        "ok": bool(protection or wiki),
        "protection": protection,
        "denuvo_removed": removed,
        "quote": quote,
        "url": f"https://www.pcgamingwiki.com/wiki/{slug}",
        "title": title,
        "as_of": time.strftime("%Y-%m-%d", time.gmtime()),
    }
    _save_cache(aid, payload)
    return payload
