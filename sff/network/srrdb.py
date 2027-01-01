"""srrdb.com metadata only — existence, group, date. No downloads."""

from __future__ import annotations

import logging
import re
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

_TIMEOUT = 8.0
_UA = "Kraken-SRRDB/1.0"
_SEARCH = "https://www.srrdb.com/api/search/query:{query}/"
_SEARCH_ALT = "https://api.srrdb.com/v1/search/{query}"


def _slug(name: str) -> str:
    text = re.sub(r"[^A-Za-z0-9]+", ".", str(name or "")).strip(".")
    return text[:80]


def _group_of(release: str) -> str:
    if "-" in release:
        return release.rsplit("-", 1)[-1]
    return ""


def _parse_results(data) -> list[dict]:
    rows = []
    if isinstance(data, dict):
        raw = data.get("results") or data.get("releases") or data.get("data") or []
    elif isinstance(data, list):
        raw = data
    else:
        raw = []
    for item in raw:
        if isinstance(item, str):
            name = item
            date = ""
        elif isinstance(item, dict):
            name = str(item.get("release") or item.get("name") or item.get("rls") or "").strip()
            date = str(item.get("date") or item.get("posted") or "").strip()
        else:
            continue
        if not name:
            continue
        rows.append({
            "release": name,
            "group": _group_of(name),
            "date": date,
        })
    return rows


def search_releases(name: str, limit: int = 8) -> dict:
    """Soft-fail metadata lookup. Never raises into the UI path."""
    query = _slug(name)
    if not query:
        return {"ok": False, "releases": [], "scene_release_exists": False, "error": "empty query"}
    headers = {"User-Agent": _UA, "Accept": "application/json"}
    last_err = ""
    for url in (
        _SEARCH.format(query=quote(query, safe=".")),
        _SEARCH_ALT.format(query=quote(query, safe=".")),
    ):
        try:
            resp = httpx.get(url, headers=headers, timeout=_TIMEOUT, follow_redirects=True)
            if resp.status_code != 200:
                last_err = f"HTTP {resp.status_code}"
                continue
            rows = _parse_results(resp.json())[: max(1, int(limit))]
            return {
                "ok": True,
                "releases": rows,
                "scene_release_exists": bool(rows),
                "error": "",
                "query": query,
            }
        except Exception as exc:
            last_err = str(exc)
            logger.debug("srrdb %s: %s", url, exc)
    return {
        "ok": False,
        "releases": [],
        "scene_release_exists": False,
        "error": last_err or "srrdb unreachable",
        "query": query,
    }
