"""Single crack-status document. UI must not merge three sources itself."""

from __future__ import annotations

import logging
from pathlib import Path

from sff.analysis.drm_fingerprint import fingerprint_install
from sff.game.crack_state import get as get_applied, refresh_stale
from sff.network.crack_catalog import (
    classify_protection,
    has_href_for_build,
    lookup as catalog_lookup,
    pick_fix,
    prefetch as prefetch_catalog,
    _fix_buildid,
)
from sff.network.protection_overrides import lookup_override, prefetch as prefetch_overrides

logger = logging.getLogger(__name__)


def _acf_state(steam_path, app_id) -> dict:
    try:
        from sff.core.storage.vdf import get_steam_libs, vdf_load
        if not steam_path or not app_id:
            return {}
        for lib in get_steam_libs(steam_path):
            acf = lib / "steamapps" / f"appmanifest_{app_id}.acf"
            if not acf.is_file():
                continue
            state = vdf_load(acf).get("AppState") or {}
            installdir = str(state.get("installdir") or "").strip()
            return {
                "installed": True,
                "buildid": str(state.get("buildid") or "").strip(),
                "name": str(state.get("name") or "").strip(),
                "installdir": installdir,
                "path": str(lib / "steamapps" / "common" / installdir) if installdir else "",
            }
    except Exception:
        pass
    return {}


def _lua_path(steam_path, app_id) -> str:
    try:
        if not steam_path or not app_id:
            return ""
        lua = Path(steam_path) / "config" / "stplug-in" / f"{app_id}.lua"
        return str(lua) if lua.is_file() else ""
    except Exception:
        return ""


def _latest_buildid(app_id) -> str:
    try:
        from sff.core.cache import get_cache
        cached = get_cache().get_stale(f"app_info_{app_id}")
        if not isinstance(cached, dict):
            return ""
        branches = (cached.get("depots") or {}).get("branches") or {}
        public = branches.get("public") if isinstance(branches, dict) else None
        if isinstance(public, dict):
            return str(public.get("buildid") or "").strip()
        return ""
    except Exception:
        return ""


def _steam_drm_notice(app_id) -> str:
    aid = str(app_id or "").strip()
    if not aid.isdigit():
        return ""
    try:
        from sff.network.steam_store import get_app_details_from_store
        details = get_app_details_from_store(aid, include_page_media=False) or {}
        notice = str(details.get("drm_notice") or "").strip()
        account = str(details.get("account_notice") or "").strip()
        return " ".join(x for x in (notice, account) if x)
    except Exception as exc:
        logger.debug("steam drm_notice %s: %s", aid, exc)
        return ""


def _pcgw_drm(app_id, game_name="", *, cache_only=False) -> dict:
    try:
        from sff.network.pcgamingwiki import lookup_drm
        return lookup_drm(app_id, game_name, cache_only=cache_only) or {}
    except Exception as exc:
        logger.debug("pcgw %s: %s", app_id, exc)
        return {}


def _pick_protection(
    override,
    catalog,
    scraped,
    classified_label="",
    *,
    fingerprint=None,
    steam_notice="",
    pcgw=None,
    ai=None,
) -> tuple[str, bool, dict]:
    from sff.network.protection_evidence import resolve_protection

    resolved = resolve_protection(
        fingerprint=fingerprint,
        steam_notice=steam_notice,
        pcgw=pcgw,
        catalog=catalog,
        scraped=scraped,
        override=override,
        ai=ai,
    )
    protection = str(resolved.get("protection") or classified_label or "").strip()
    return protection, bool(resolved.get("denuvo_removed")), resolved


def _maybe_ai_labels(*, live, conflict, steam_notice, pcgw, catalog, scraped, force: bool = False) -> dict | None:
    if not live:
        return None
    texts = []
    for chunk in (
        steam_notice,
        (pcgw or {}).get("protection"),
        (pcgw or {}).get("quote"),
        (catalog or {}).get("drm"),
        (scraped or {}).get("protection"),
    ):
        if chunk:
            texts.append(str(chunk))
    if not texts and not conflict and not force:
        return None
    try:
        from sff.network.gemini_client import enabled
        from sff.network.protection_ai import normalize_protection
        from sff.network.protection_taxonomy import labels_from_text
        if not enabled():
            return None
        mapped = labels_from_text(*texts)
        if mapped and not conflict and not force:
            return None
        rec = normalize_protection(texts)
        if rec:
            rec["conflict_context"] = bool(conflict)
        return rec
    except Exception as exc:
        logger.debug("ai labels: %s", exc)
        return None


def _crackwatch_signal(game_name, app_id, *, live: bool) -> dict:
    if not live:
        return {}
    try:
        from sff.network.crackwatch import lookup_signal
        signal = lookup_signal(game_name, app_id) or {}
    except Exception as exc:
        logger.debug("crackwatch: %s", exc)
        return {}
    ambiguous = list(signal.get("ambiguous") or [])
    if ambiguous:
        try:
            from sff.network.gemini_client import enabled
            from sff.network.protection_ai import triage_title
            if enabled():
                for item in ambiguous[:3]:
                    triaged = triage_title(item.get("title") or "", item.get("flair") or "", as_of=item.get("as_of") or "")
                    if not triaged:
                        continue
                    item["kind"] = triaged.get("kind") or item.get("kind")
                    item["ai"] = True
                    if triaged.get("kind") in ("released", "update_crack", "denuvo_removed") and not signal.get("active"):
                        if not item.get("stale"):
                            signal["kind"] = triaged["kind"]
                            signal["title"] = item.get("title") or signal.get("title")
                            signal["url"] = item.get("url") or signal.get("url")
                            signal["as_of"] = item.get("as_of") or signal.get("as_of")
                            signal["age_days"] = item.get("age_days")
                            signal["stale"] = bool(item.get("stale"))
                            signal["active"] = triaged["kind"] in ("released", "update_crack") and not item.get("stale")
        except Exception as exc:
            logger.debug("ai triage: %s", exc)
    return signal


def _maybe_watch_from_signal(app_id, game_name, signal, has_catalog_pack: bool) -> None:
    if not signal or not signal.get("active"):
        return
    if signal.get("kind") not in ("released", "update_crack"):
        return
    if has_catalog_pack:
        return
    try:
        from sff.game.watchlist import load_items, set_watch
        aid = str(app_id or "").strip()
        if any(row.get("app_id") == aid for row in load_items()):
            return
        set_watch(aid, game_name, True)
        signal["watchlisted"] = True
    except Exception as exc:
        logger.debug("watch from signal: %s", exc)


def build_crack_status(
    app_id,
    game_name="",
    steam_path="",
    *,
    live: bool = True,
    fingerprint: bool = True,
) -> dict:
    prefetch_catalog()
    prefetch_overrides()
    aid = str(app_id or "").strip()
    acf = _acf_state(steam_path, aid)
    installed_bid = acf.get("buildid") or ""
    game_dir = acf.get("path") or ""
    entry = catalog_lookup(aid, game_name)
    fix = pick_fix(entry, installed_bid) if entry else None
    fix_bid = str((fix or {}).get("buildid") or "").strip() if fix else ""
    entry_bid = str((entry or {}).get("buildid") or "").strip() if entry else ""
    # Only a fix that names a build can match Steam. Row-level buildid is often
    # "last seen on Steam", not "this pack is for that build" (Hogwarts EMPRESS).
    crack_bid = fix_bid or entry_bid
    pack_build_explicit = bool(fix_bid)
    href_this = bool(
        entry and installed_bid and has_href_for_build(entry, installed_bid)
    )
    scene_exists = bool(entry and (entry.get("fixes") or entry.get("source_crack")))
    try:
        from sff.network.crack_resolver import peek_cache
        cached_pack = peek_cache(aid, installed_bid)
    except Exception:
        cached_pack = None
    if cached_pack:
        if cached_pack.get("scene_release_exists") or cached_pack.get("candidates"):
            scene_exists = True
        best_cached = cached_pack.get("best") or {}
        if installed_bid and str(best_cached.get("buildid") or "") == installed_bid and best_cached.get("href"):
            href_this = True
            if not fix:
                fix = best_cached
            if not crack_bid:
                crack_bid = str(best_cached.get("buildid") or "")
                if crack_bid:
                    pack_build_explicit = True
                    fix_bid = crack_bid

    scraped = {}
    sources = []
    steam_notice = ""
    pcgw = {}
    if live:
        try:
            from sff.network.isitcracked import lookup_game
            scraped = lookup_game(game_name, aid) or {}
            sources.append({
                "id": "isitcracked",
                "ok": bool(scraped.get("status_key") or scraped.get("protection")),
                "error": "",
            })
        except Exception as exc:
            sources.append({"id": "isitcracked", "ok": False, "error": str(exc)})
    # PCGW + Steam DRM notice decide current protection even when the
    # catalog still lists a 2023 Denuvo pack (Hogwarts-style stale drm).
    steam_notice = _steam_drm_notice(aid)
    if steam_notice:
        sources.append({"id": "steam_api", "ok": True, "error": ""})
    pcgw = _pcgw_drm(aid, game_name, cache_only=False)
    if pcgw.get("ok"):
        sources.append({"id": "pcgamingwiki", "ok": True, "error": ""})
    elif pcgw:
        sources.append({"id": "pcgamingwiki", "ok": False, "error": "no drm row"})
    sources.append({
        "id": "crackfiles",
        "ok": bool(entry),
        "error": "" if entry else "no catalog row",
    })
    override = lookup_override(aid) or {}
    if override:
        sources.append({"id": "protection_overrides", "ok": True, "error": ""})

    fp = {}
    file_hashes = []
    if fingerprint and game_dir:
        try:
            fp = fingerprint_install(game_dir, game_name)
            sources.append({
                "id": "local_pe",
                "ok": bool(fp.get("scanned") or fp.get("anti_tamper")),
                "error": "" if (fp.get("scanned") or fp.get("anti_tamper")) else "no pe hits",
            })
        except Exception as exc:
            sources.append({"id": "local_pe", "ok": False, "error": str(exc)})
            fp = {}
        try:
            from sff.analysis.pe_hash import hash_install
            file_hashes = hash_install(game_dir, game_name)
        except Exception:
            file_hashes = []

    protection, denuvo_removed, resolved = _pick_protection(
        override,
        entry,
        scraped,
        fingerprint=fp,
        steam_notice=steam_notice,
        pcgw=pcgw,
    )
    from sff.network.protection_taxonomy import decide_file_policy
    catalog_pack = bool(fix and fix.get("href"))
    pack_vs_steam = catalog_pack and decide_file_policy(
        labels=resolved.get("labels") or [],
        denuvo_removed=denuvo_removed,
        catalog_pack=False,
        denuvo_on_disk=bool(fp.get("denuvo_present")),
    )["steam_only"]
    ai_rec = None
    if live and not fp.get("denuvo_present") and (
        resolved.get("conflict") or resolved.get("label") in ("unknown",) or pack_vs_steam
    ):
        ai_rec = _maybe_ai_labels(
            live=live,
            conflict=bool(resolved.get("conflict")),
            steam_notice=steam_notice,
            pcgw=pcgw,
            catalog=entry,
            scraped=scraped,
            force=pack_vs_steam,
        )
        if ai_rec:
            protection, denuvo_removed, resolved = _pick_protection(
                override,
                entry,
                scraped,
                fingerprint=fp,
                steam_notice=steam_notice,
                pcgw=pcgw,
                ai=ai_rec,
            )
            sources.append({"id": "ai", "ok": True, "error": ""})

    crack_signal = _crackwatch_signal(game_name, aid, live=live)
    if crack_signal:
        sources.append({
            "id": "reddit_crackwatch",
            "ok": bool(crack_signal.get("ok")),
            "error": "" if crack_signal.get("ok") else "no posts",
        })
        _maybe_watch_from_signal(aid, game_name, crack_signal, bool(fix and fix.get("href")))
    from sff.network.protection_taxonomy import human_label as _human_prot
    class_blob = protection
    if resolved.get("conflict"):
        class_blob = _human_prot(resolved.get("label") or "unknown")
    classified = classify_protection(class_blob)
    status_key = str(scraped.get("status_key") or scraped.get("status") or "").lower().replace(" ", "-")
    if denuvo_removed:
        status_key = status_key or "drm-free"
    if status_key in ("cracked", "drm-free", "drmfree"):
        scene_exists = True

    applied = refresh_stale(aid, installed_bid, game_dir) if (game_dir or aid) else get_applied(aid)
    crack_applied = bool(applied.get("applied"))
    files_written = bool(applied.get("files_written")) if "files_written" in applied else crack_applied
    hash_verified = bool(applied.get("hash_verified"))
    launch_tested = bool(applied.get("launch_tested"))
    crack_verified = bool(crack_applied and (hash_verified or files_written or applied.get("verified")))
    crack_stale = bool(applied.get("stale"))
    crack_for_build = bool(href_this)

    if cached_pack:
        sources.append({
            "id": "resolver_cache",
            "ok": True,
            "error": "",
        })

    dll_conflict = (fp.get("dll_stack") or {}).get("conflict")
    anti_tamper = classified.get("anti_tamper") or []
    if fp.get("anti_tamper"):
        anti_tamper = fp["anti_tamper"]
    anti_cheat = classified.get("anti_cheat") or []
    if fp.get("anti_cheat"):
        anti_cheat = fp["anti_cheat"]
    launchers = classified.get("launchers") or []
    if fp.get("launchers"):
        launchers = fp["launchers"]

    def _hit_id(hit) -> str:
        return str((hit or {}).get("id") if isinstance(hit, dict) else hit or "")

    extra_tamper = [hit for hit in anti_tamper if _hit_id(hit) not in ("steamstub",)]
    policy_labels = set(resolved.get("labels") or [])
    policy_labels.update(_hit_id(hit) for hit in extra_tamper)
    policy_labels.update(_hit_id(hit) for hit in launchers)
    policy = decide_file_policy(
        labels=policy_labels,
        denuvo_removed=denuvo_removed,
        drm_free=bool(classified.get("drm_free")),
        catalog_pack=catalog_pack,
        denuvo_on_disk=bool(fp.get("denuvo_present")),
    )
    needs_file = bool(policy["needs_file"])
    steam_only = bool(policy["steam_only"])
    stack = fp.get("dll_stack") or {}
    if not dll_conflict and stack.get("smokeapi") and (steam_only or denuvo_removed):
        dll_conflict = {
            "ids": ["smokeapi"],
            "message": (
                "SmokeAPI replaced steam_api64.dll. On Steam-DRM-only titles this "
                "intercepts ownership and the game can say you do not own it. "
                "Restore the original steam_api64.dll — LumaCore + Lua already unlock DLC."
            ),
        }
    if fp.get("denuvo_present"):
        denuvo_removed = False
    if resolved.get("conflict"):
        steam_only = False
    from sff.network.protection_taxonomy import is_placeholder as _prot_placeholder
    extra_labels = [
        label for label in (resolved.get("labels") or [])
        if label not in ("steam", "steamstub", "unknown", "drm_free")
    ]
    if steam_only and not extra_labels and (
        _prot_placeholder(protection)
        or str(protection).strip().lower() in ("", "unknown")
        or resolved.get("label") in ("unknown", "steam")
    ):
        protection = "Steam DRM"
        classified = classify_protection(protection)
    unknown_prot = not str(protection or "").strip()

    playable_now = False
    if acf.get("installed"):
        if crack_applied and not crack_stale and (files_written or hash_verified or crack_verified):
            playable_now = True
        elif steam_only and not needs_file and not unknown_prot:
            if fp.get("denuvo_present") and not crack_applied:
                playable_now = False
            else:
                playable_now = True

    offline = fp.get("offline_playable")
    online = fp.get("online_playable")
    if playable_now and offline is None:
        offline = True
    if anti_cheat:
        online = False if online is None else online

    badge = "unknown"
    if playable_now:
        badge = "unlocked"
    elif crack_stale:
        badge = "crack_stale"
    elif crack_for_build and acf.get("installed") and crack_bid and installed_bid and crack_bid != installed_bid:
        badge = "build_mismatch"
    elif crack_for_build:
        badge = "crack_for_build"
    elif denuvo_removed:
        badge = "denuvo_removed"
    elif classified.get("drm_free"):
        badge = "drm_free"
    elif scene_exists:
        badge = "scene_exists"
    elif needs_file:
        badge = "locked"

    luma_ver = ""
    try:
        from sff.lumacore.lumacore_setup import get_installed_lumacore_version
        luma_ver = get_installed_lumacore_version(Path(steam_path) if steam_path else None)
    except Exception:
        luma_ver = ""

    latest = _latest_buildid(aid)
    lua = _lua_path(steam_path, aid)

    source_crack = list((entry or {}).get("source_crack") or [])
    if cached_pack:
        topic_url = (cached_pack.get("topic") or {}).get("url")
        if topic_url and topic_url not in source_crack:
            source_crack.insert(0, topic_url)

    return {
        "app_id": aid,
        "name": (entry or {}).get("name") or acf.get("name") or game_name,
        "scene_release_exists": scene_exists,
        "crack_for_your_build": crack_for_build,
        "crack_applied": crack_applied,
        "crack_verified": crack_verified,
        "files_written": files_written,
        "hash_verified": hash_verified,
        "launch_tested": launch_tested,
        "crack_stale": crack_stale,
        "crack_stale_reason": applied.get("stale_reason") or "",
        "playable_now": playable_now,
        "offline_playable": offline,
        "online_playable": online,
        "badge": badge,
        "protection": protection,
        "protection_conflict": bool(resolved.get("conflict")),
        "protection_label": resolved.get("label") or "",
        "protection_votes": resolved.get("votes") or [],
        "protection_as_of": resolved.get("as_of") or "",
        "crack_signal": {
            "kind": crack_signal.get("kind") or "",
            "active": bool(crack_signal.get("active")),
            "stale": bool(crack_signal.get("stale")),
            "as_of": crack_signal.get("as_of") or "",
            "age_days": crack_signal.get("age_days"),
            "title": crack_signal.get("title") or "",
            "flair": crack_signal.get("flair") or "",
            "url": crack_signal.get("url") or "",
            "repack": bool(crack_signal.get("repack")),
            "watchlisted": bool(crack_signal.get("watchlisted")),
            "unlocks_apply": False,
        } if crack_signal else {},
        "denuvo_removed": denuvo_removed,
        "anti_tamper": anti_tamper,
        "anti_cheat": anti_cheat,
        "launchers": launchers,
        "dll_conflict": dll_conflict,
        "fingerprint": {
            "scanned": fp.get("scanned") or [],
            "denuvo_present": bool(fp.get("denuvo_present")),
            "steamstub_present": bool(fp.get("steamstub_present")),
            "extra_drm": fp.get("extra_drm") or [],
            "extra_drm_ids": fp.get("extra_drm_ids") or [],
            "own_ticket": bool(fp.get("own_ticket")),
            "own_launcher": bool(fp.get("own_launcher")),
            "file_hashes": file_hashes,
        } if (fp or file_hashes) else {},
        "status": scraped.get("status") or "",
        "status_key": status_key,
        "cracked": scene_exists,
        "url": scraped.get("url") or "",
        "days": scraped.get("days") or "",
        "scene_group": scraped.get("scene_group") or "",
        "crack_date": scraped.get("crack_date") or "",
        "catalog_found": bool(entry),
        "crack_buildid": crack_bid,
        "required_build": crack_bid,
        "pack_build_explicit": pack_build_explicit,
        "latest_buildid": latest,
        "installed_buildid": installed_bid,
        "match_latest": bool(latest and pack_build_explicit and fix_bid == str(latest)),
        "match_installed": bool(installed_bid and pack_build_explicit and fix_bid == installed_bid),
        "fix": fix,
        "can_install": bool(fix and fix.get("href")),
        "can_install_this_build": crack_for_build,
        "installed": bool(acf.get("installed") or game_dir),
        "install_path": game_dir,
        "source_crack": source_crack,
        "original_download": (entry or {}).get("original_download") or [],
        "notes": (entry or {}).get("notes") or override.get("notes") or "",
        "lua": bool(lua),
        "lua_path": lua,
        "applied": applied,
        "backup_zip": applied.get("backup_zip") or "",
        "pinned": bool(applied.get("pinned")),
        "pinned_buildid": applied.get("pinned_buildid") or applied.get("applied_buildid") or "",
        "sources": sources,
        "needs_crack_file": needs_file,
        "steam_only": bool(steam_only),
        "lumacore_installed": bool(luma_ver),
        "lumacore_version": str(luma_ver or ""),
        "plan": _plan(
            steam_only=bool(steam_only),
            needs_file=needs_file,
            crack_for_build=crack_for_build,
            dll_conflict=dll_conflict,
            denuvo_removed=denuvo_removed,
        ),
    }


def _plan(*, steam_only, needs_file, crack_for_build, dll_conflict, denuvo_removed) -> list[dict]:
    steps = [
        {"id": "lumacore", "title": "Install / update LumaCore", "required": True},
        {"id": "lua", "title": "Write Lua / license", "required": True},
    ]
    if needs_file and not denuvo_removed:
        steps.append({
            "id": "crack",
            "title": "Apply catalog crack for this build" if crack_for_build else "Need a crack pack for this build",
            "required": True,
        })
    if dll_conflict:
        steps.append({
            "id": "dll_conflict",
            "title": dll_conflict.get("message") or "Goldberg conflicts with SmokeAPI/CreamAPI",
            "required": True,
        })
    if steam_only or denuvo_removed:
        steps.append({
            "id": "no_extra_file",
            "title": "No extra crack file — LumaCore + Lua is enough",
            "required": False,
        })
    return steps


def library_overlay(games, steam_path="") -> list:
    prefetch_catalog()
    out = []
    for game in games or []:
        row = dict(game)
        aid = str(row.get("app_id") or row.get("appid") or "").strip()
        try:
            snap = build_crack_status(
                aid,
                row.get("name") or "",
                steam_path,
                live=False,
                fingerprint=False,
            )
            row["scene_release_exists"] = snap["scene_release_exists"]
            row["crack_for_your_build"] = snap["crack_for_your_build"]
            row["crack_applied"] = snap["crack_applied"]
            row["crack_verified"] = snap["crack_verified"]
            row["crack_stale"] = snap["crack_stale"]
            row["playable_now"] = snap["playable_now"]
            row["badge"] = snap["badge"]
            row["crack_buildid"] = snap["crack_buildid"]
            row["protection"] = snap["protection"] or row.get("protection") or row.get("drm")
            row["denuvo_removed"] = snap["denuvo_removed"]
            try:
                from sff.game.unlock_mode import inspect_light
                game_dir = row.get("path") or row.get("install_path") or row.get("game_dir")
                unlock = inspect_light(steam_path, aid, game_dir)
                row["unlock_mode"] = unlock.get("mode")
                row["lua_present"] = unlock.get("lua_present")
                row["smokeapi_conflict"] = unlock.get("smokeapi_conflict")
                row["lumacore_installed"] = unlock.get("lumacore_installed")
            except Exception as unlock_exc:
                logger.debug("library unlock overlay %s: %s", aid, unlock_exc)
            if snap["badge"] == "unlocked":
                row["crack_status"] = "unlocked"
            elif snap["badge"] == "drm_free":
                row["crack_status"] = "clean"
            elif snap["badge"] in ("locked", "build_mismatch", "crack_stale"):
                row["crack_status"] = "locked" if snap["badge"] == "locked" else snap["badge"]
            elif snap["scene_release_exists"]:
                row["crack_status"] = "cracked"
        except Exception as exc:
            logger.debug("library overlay %s: %s", aid, exc)
        out.append(row)
    return out
