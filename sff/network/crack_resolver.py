"""On-demand crack pack resolver. Local TTL cache — never silent-upserts Ship-hold JSON."""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from sff.analysis.pe_hash import hash_install
from sff.core.utils import sff_data_dir
from sff.network.cs_rin import (
    CSRinClient,
    choose_crack_fix,
    pick_topic,
    to_catalog_fix,
)
from sff.network.srrdb import search_releases

logger = logging.getLogger(__name__)

_TTL = 6 * 3600
_lock = threading.Lock()
_CACHE_NAME = "crack_resolver_cache.json"


def _cache_path() -> Path:
    return sff_data_dir() / _CACHE_NAME


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_cache() -> dict:
    path = _cache_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _prune_cache(data: dict) -> dict:
    now = time.time()
    limit = max(_TTL * 8, 7 * 86400)
    keep = {}
    for key, rec in (data or {}).items():
        if not isinstance(rec, dict):
            continue
        try:
            ts = float(rec.get("ts") or 0)
        except (TypeError, ValueError):
            ts = 0
        if ts and (now - ts) > limit:
            continue
        keep[key] = rec
    return keep


def _save_cache(data: dict) -> None:
    path = _cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_prune_cache(data), indent=2, ensure_ascii=False), encoding="utf-8")


def _key(app_id, buildid="") -> str:
    aid = str(app_id or "").strip()
    bid = str(buildid or "").strip()
    return f"{aid}:{bid}" if bid else aid


def peek_cache(app_id, buildid="") -> dict | None:
    rec = _load_cache().get(_key(app_id, buildid))
    if not rec:
        rec = _load_cache().get(_key(app_id, ""))
    if not rec:
        return None
    ts = float(rec.get("ts") or 0)
    if ts and (time.time() - ts) > _TTL:
        return None
    return rec


def load_cookie() -> str:
    from sff.network.cs_rin_session import load_cookie as _load
    return _load()


def _score_item(item: dict, want_build: str) -> int:
    score = 0
    kind = str(item.get("kind") or "")
    if kind == "attachment":
        score += 50
    elif kind == "hoster":
        score += 10
    bid = str(item.get("buildid") or "").strip()
    if want_build and bid == want_build:
        score += 100
    elif bid:
        score += 20
    if item.get("badge") and item.get("badge") != "Crack":
        score += 5
    try:
        score += min(int(item.get("post_id") or 0) % 1000, 9)
    except (TypeError, ValueError):
        pass
    return score


def _mirrors_for(item: dict, siblings: list[dict]) -> list[str]:
    href = str(item.get("href") or "")
    out = []
    for other in siblings:
        other_href = str(other.get("href") or "")
        if not other_href or other_href == href:
            continue
        if other.get("kind") == "hoster":
            out.append(other_href)
    return out[:6]


def resolve_pack(
    app_id,
    game_name="",
    buildid="",
    game_dir="",
    *,
    force: bool = False,
) -> dict:
    aid = str(app_id or "").strip()
    name = str(game_name or "").strip()
    want = str(buildid or "").strip()
    if not force:
        cached = peek_cache(aid, want)
        if cached:
            cached = dict(cached)
            cached["from_cache"] = True
            return cached

    sources = []
    scene = {"ok": False, "releases": [], "scene_release_exists": False, "error": ""}
    try:
        scene = search_releases(name)
        sources.append({
            "id": "srrdb",
            "ok": bool(scene.get("ok")),
            "error": scene.get("error") or "",
        })
    except Exception as exc:
        sources.append({"id": "srrdb", "ok": False, "error": str(exc)})

    local_hashes = []
    if game_dir:
        try:
            local_hashes = hash_install(game_dir, name)
        except Exception as exc:
            logger.debug("pe_hash failed: %s", exc)

    cookie = load_cookie()
    session = {"ok": False, "code": "error", "msg": "cs.rin.ru client failed"}
    harvest: dict = {}
    topic = None
    client = None
    try:
        client = CSRinClient(cookie=cookie)
        session = client.session_status()
        sources.append({
            "id": "cs.rin.ru",
            "ok": bool(session.get("ok")),
            "error": "" if session.get("ok") else (session.get("msg") or session.get("code") or ""),
        })
        topics = client.search_topics(name, app_id=aid)
        topic = pick_topic(topics, name, app_id=aid)
        if topic and topic.get("topic_id"):
            harvest = client.harvest_topic(topic["topic_id"], build_hint=want)
        elif not topic:
            session = dict(session)
            session["search_empty"] = True
    except Exception as exc:
        logger.warning("cs.rin resolve failed: %s", exc)
        session = {"ok": False, "code": "error", "msg": str(exc)}
        sources.append({"id": "cs.rin.ru", "ok": False, "error": str(exc)})
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    assets = list(harvest.get("fixes") or []) + list(harvest.get("attachments") or [])
    # Unique by href, attachments already inside fixes; keep one list.
    seen = set()
    unique = []
    for item in assets:
        href = str((item or {}).get("href") or "")
        if not href or href in seen:
            continue
        seen.add(href)
        unique.append(item)
    ranked = sorted(unique, key=lambda item: _score_item(item, want), reverse=True)
    candidates = []
    for item in ranked[:12]:
        fix = to_catalog_fix(name, item)
        mirrors = _mirrors_for(item, ranked)
        if mirrors:
            fix["mirrors"] = mirrors
        if item.get("source_post"):
            fix["source_url"] = item.get("source_post")
        if item.get("kind"):
            fix["kind"] = item.get("kind")
        fix["confidence"] = min(100, _score_item(item, want))
        candidates.append(fix)

    best = choose_crack_fix(candidates, installed_build=want, latest_build="") if candidates else None
    verified = False
    payload = {
        "ok": bool(candidates),
        "app_id": aid,
        "name": name,
        "buildid": want,
        "from_cache": False,
        "ts": time.time(),
        "resolved_at": _now(),
        "cookie": session if isinstance(session, dict) else {"ok": False},
        "topic": topic or {},
        "scene": scene,
        "scene_release_exists": bool(scene.get("scene_release_exists") or candidates),
        "candidates": candidates,
        "best": best,
        "local_hashes": local_hashes,
        "verified_at": _now() if verified else "",
        "sources": sources,
        "pages_scanned": harvest.get("pages_scanned") or 0,
        "msg": "",
    }
    if candidates:
        guest = not payload["cookie"].get("ok")
        payload["code"] = "degraded" if guest else "ok"
        payload["msg"] = f"Found {len(candidates)} candidate pack(s)."
        if guest:
            payload["msg"] += " Guest search — some attachments need a cs.rin.ru login."
    elif not payload["cookie"].get("ok"):
        payload["msg"] = payload["cookie"].get("msg") or "cs.rin.ru session missing or expired."
        payload["code"] = payload["cookie"].get("code") or "cookie"
    else:
        payload["msg"] = "No crack-only attachment or hoster found for this appid/build."
        payload["code"] = "empty"

    with _lock:
        data = _load_cache()
        data[_key(aid, want)] = payload
        _save_cache(data)
    return payload
