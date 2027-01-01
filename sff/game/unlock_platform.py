"""One unlock state per game: what it is, one action to make it playable.

Also backs up saves (local always, Google Drive when signed in) before a pack apply.
"""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def _hit_ids(items) -> set[str]:
    out = set()
    for hit in items or []:
        if isinstance(hit, dict):
            out.add(str(hit.get("id") or hit.get("human") or "").lower())
        else:
            out.add(str(hit or "").lower())
    return {x for x in out if x}


def classify(ev: dict, unlock: dict | None = None) -> dict:
    """Single card for Game Hub / library / assistant."""
    unlock = unlock or {}
    luma = bool(ev.get("lumacore_installed") or unlock.get("lumacore_installed"))
    lua = bool(ev.get("lua") or unlock.get("lua_present"))
    owned = str(unlock.get("mode") or "") == "owned"
    smoke = bool(unlock.get("smokeapi_conflict"))
    stale = bool(ev.get("crack_stale"))
    playable = bool(ev.get("playable_now"))
    steam_only = bool(ev.get("steam_only"))
    denuvo_removed = bool(ev.get("denuvo_removed"))
    needs_file = bool(ev.get("needs_crack_file"))
    can_install = bool(ev.get("can_install"))
    installed = bool(ev.get("installed"))
    denuvo_disk = bool((ev.get("fingerprint") or {}).get("denuvo_present"))
    protection = str(ev.get("protection") or ev.get("drm") or "")
    ids = _hit_ids(ev.get("launchers")) | _hit_ids(ev.get("anti_tamper"))
    blob = f"{protection} {ev.get('notes') or ''}".lower()
    launcher = bool(
        ids & {"rockstar", "ubisoft", "ea", "epic", "battlenet"}
        or "rockstar" in blob
        or "ubisoft" in blob
        or "social club" in blob
    )
    has_denuvo = denuvo_disk or (
        "denuvo" in protection.lower()
        and "removed" not in protection.lower()
        and not denuvo_removed
    )
    filename = str((ev.get("fix") or {}).get("filename") or "")

    if not luma:
        return {
            "id": "luma_missing",
            "kind": "bad",
            "title": "Zainstaluj LumaCore",
            "detail": "Bez LumaCore Steam nie pokaże odblokowanych gier jako posiadanych.",
            "action": "setup_luma",
            "action_label": "Setup LumaCore",
        }
    if smoke and not owned:
        return {
            "id": "smoke_conflict",
            "kind": "bad",
            "title": "SmokeAPI psuje ownership",
            "detail": "Na tytule Krakena SmokeAPI przechwytuje steam_api — gra może powiedzieć, że jej nie masz. Przywróć oryginalny DLL.",
            "action": "fix_smoke",
            "action_label": "Przywróć steam_api",
        }
    if owned:
        return {
            "id": "owned",
            "kind": "ok",
            "title": "Twoja kopia Steam",
            "detail": "Lua tej gry jest wyłączona. Steam używa prawdziwej licencji.",
            "action": "play",
            "action_label": "Uruchom",
        }
    if stale:
        return {
            "id": "stale",
            "kind": "warn",
            "title": "Pack nadpisany po updacie Steam",
            "detail": str(ev.get("crack_stale_reason") or "Steam nadpisał pliki packa. Przywróć z backupu albo Apply ponownie."),
            "action": "reapply",
            "action_label": "Przywróć pack",
        }
    if playable and (steam_only or denuvo_removed or not needs_file):
        return {
            "id": "playable",
            "kind": "ok",
            "title": "Grywalna — LumaCore + Lua",
            "detail": "Extra plik crack nie jest potrzebny.",
            "action": "play",
            "action_label": "Uruchom",
        }
    if playable:
        return {
            "id": "playable",
            "kind": "ok",
            "title": "Grywalna",
            "detail": "Pack jest w folderze gry.",
            "action": "play",
            "action_label": "Uruchom",
        }
    if not lua:
        return {
            "id": "need_lua",
            "kind": "warn",
            "title": "Brak Lua / licencji",
            "detail": "Pobierz grę przez Store, żeby powstał plik stplug-in.",
            "action": "download",
            "action_label": "Otwórz Store",
        }
    if has_denuvo and not can_install:
        return {
            "id": "denuvo_locked",
            "kind": "bad",
            "title": "Denuvo — brak packa w katalogu",
            "detail": "LumaCore nie zdejmuje Denuvo. Bez pliku z katalogu gra nie wstanie.",
            "action": "open_crack",
            "action_label": "Zakładka Crack",
        }
    if launcher and needs_file:
        pack = f" Katalog: {filename}." if filename else ""
        return {
            "id": "launcher_drm",
            "kind": "warn",
            "title": "Potrzebny crack launchera",
            "detail": (
                f"To nie Denuvo — {protection or 'launcher + extra DRM'}. "
                f"LumaCore nie wystarczy.{pack} Przed Apply zrobię backup zapisów."
            ),
            "action": "make_playable" if (can_install and installed) else "open_crack",
            "action_label": "Uczyń grywalnym" if (can_install and installed) else "Szukaj packa",
        }
    if needs_file and can_install and installed:
        return {
            "id": "needs_pack",
            "kind": "warn",
            "title": "Potrzebny pack z katalogu",
            "detail": (f"Plik: {filename}. " if filename else "") + "Backup zapisów, potem Apply do folderu gry.",
            "action": "make_playable",
            "action_label": "Uczyń grywalnym",
        }
    if needs_file:
        return {
            "id": "needs_pack",
            "kind": "warn",
            "title": "Brak packa na ten build",
            "detail": "W katalogu nie ma pliku do Apply. Otwórz zakładkę Crack albo cs.rin.ru.",
            "action": "open_crack",
            "action_label": "Zakładka Crack",
        }
    if steam_only or denuvo_removed:
        return {
            "id": "luma_only",
            "kind": "ok",
            "title": "Wystarczy LumaCore + Lua",
            "detail": "Zrestartuj Steam, jeśli gra nie pokazuje się jako posiadana.",
            "action": "restart_steam",
            "action_label": "Restart Steam",
        }
    return {
        "id": "unknown",
        "kind": "warn",
        "title": "Stan odblokowania niejasny",
        "detail": protection or "Sprawdź Unlock recipe i zakładkę Crack.",
        "action": "open_crack",
        "action_label": "Zakładka Crack",
    }


def guess_steam32(steam_path) -> str:
    from sff.core.storage.settings import get_setting
    from sff.core.structs import Settings
    saved = str(get_setting(Settings.STEAM32_ID) or "").strip()
    if saved.isdigit() and saved != "0":
        return saved
    root = Path(steam_path or "") / "userdata"
    if not root.is_dir():
        return ""
    best = ""
    best_n = -1
    try:
        for item in root.iterdir():
            if not item.is_dir() or not item.name.isdigit() or item.name == "0":
                continue
            n = sum(1 for _ in item.iterdir())
            if n > best_n:
                best_n = n
                best = item.name
    except Exception:
        return ""
    return best


def backup_saves_for_unlock(app_id, game_name, steam_path) -> dict:
    """Best-effort save backup. Never blocks unlock if there are no saves."""
    aid = str(app_id or "").strip()
    name = str(game_name or f"App {aid}").strip() or f"App {aid}"
    steam32 = guess_steam32(steam_path)
    out = {"ok": True, "skipped": True, "local": "", "gdrive": False, "log": []}
    if not aid or not steam_path or not steam32:
        out["log"].append("Brak Steam32 ID / ścieżki Steam — pomijam backup zapisów.")
        return out
    try:
        from sff.core.utils import sff_data_dir
        from sff.cloud.cloud_saves import CloudSaves
        dest = str(sff_data_dir() / "save_backups")
        logs = []
        local = CloudSaves().backup_steam_save(
            str(steam_path), steam32, int(aid), name, dest, log_func=logs.append,
        )
        out["log"].extend(logs)
        if local:
            out["skipped"] = False
            out["local"] = str(local)
        else:
            out["log"].append("Brak folderu remote/ — nic do zbackupowania.")
    except Exception as exc:
        logger.debug("save backup %s: %s", aid, exc)
        out["log"].append(str(exc))
        return out

    if not out["local"]:
        return out
    try:
        from sff.cloud.google_drive import (
            is_authenticated, get_service, get_backup_root, get_or_create_folder, upload_folder,
        )
        if not is_authenticated():
            out["log"].append("Google Drive niepołączony — backup tylko lokalny.")
            return out
        svc = get_service()
        root = get_backup_root(svc) if svc else None
        if not svc or not root:
            out["log"].append("Google Drive niedostępny.")
            return out
        label = f"{name} [{aid}]"
        folder = get_or_create_folder(svc, label, root)
        if folder:
            upload_folder(svc, Path(out["local"]), folder)
            out["gdrive"] = True
            out["log"].append(f"Zapisany też na Google Drive: {label}")
    except Exception as exc:
        logger.debug("gdrive save backup %s: %s", aid, exc)
        out["log"].append(f"Drive: {exc}")
    return out


def list_stale(games, steam_path="") -> list[dict]:
    from sff.network.crack_status import library_overlay
    rows = []
    for row in library_overlay(games or [], steam_path):
        if not row.get("crack_stale"):
            continue
        rows.append({
            "app_id": str(row.get("app_id") or row.get("appid") or ""),
            "name": row.get("name") or "",
            "reason": row.get("crack_stale_reason") or "Steam nadpisał pack.",
            "cover_url": row.get("cover_url") or "",
        })
    return [r for r in rows if r["app_id"]]


def make_playable(app_id, game_name, steam_path, *, resolve_pack, progress=None) -> dict:
    def _note(msg):
        if callable(progress):
            try:
                progress(msg)
            except Exception:
                pass

    aid = str(app_id or "").strip()
    from sff.network.crack_status import build_crack_status
    from sff.game.unlock_mode import inspect, MODE_KRAKEN, apply as apply_unlock

    _note("Sprawdzam DRM i katalog…")
    ev = build_crack_status(aid, game_name or "", steam_path, live=False, fingerprint=True)
    game_dir = ev.get("install_path") or ""
    unlock = inspect(steam_path, aid, Path(game_dir) if game_dir else None)
    state = classify(ev, unlock)

    if state["action"] == "setup_luma":
        return {"ok": False, "code": "need_luma", "msg": state["detail"], "state": state}
    if state["action"] == "fix_smoke":
        _note("Przywracam oryginalny steam_api…")
        try:
            apply_unlock(steam_path, aid, MODE_KRAKEN, extra_dlc=False)
        except Exception as exc:
            return {"ok": False, "code": "smoke", "msg": str(exc), "state": state}
        return {"ok": True, "code": "smoke_fixed", "msg": "Przywrócono steam_api. Zrestartuj Steam.", "state": classify(
            ev, inspect(steam_path, aid, Path(game_dir) if game_dir else None)
        ), "restart_steam": True}
    if state["action"] in ("play", "restart_steam", "download"):
        return {"ok": True, "code": state["action"], "msg": state["detail"], "state": state}
    if state["action"] == "open_crack" and not ev.get("can_install"):
        return {"ok": False, "code": "need_pack", "msg": state["detail"], "state": state}

    _note("Backup zapisów…")
    saves = backup_saves_for_unlock(aid, ev.get("name") or game_name, steam_path)

    if not game_dir:
        return {
            "ok": False,
            "code": "not_installed",
            "msg": "Gra nie jest zainstalowana — nie mogę wgrać packa.",
            "state": state,
            "saves": saves,
        }

    from sff.game.crack_state import get as get_applied
    rec = get_applied(aid) or {}
    archive = Path(str(rec.get("archive") or ""))
    reapply = state["action"] == "reapply" and archive.is_file()

    _note("Pobieram / stosuję pack…")
    if reapply:
        from sff.game.crack_apply import apply_to_game, passwords_for
        applied = apply_to_game(
            archive,
            game_dir,
            aid,
            passwords=passwords_for({}, {}),
            buildid=str(ev.get("installed_buildid") or rec.get("applied_buildid") or ""),
            href=str(rec.get("href") or ""),
        )
    else:
        pack = resolve_pack(aid, ev.get("name") or game_name or "", "")
        if not pack.get("ok"):
            return {
                "ok": False,
                "code": pack.get("code") or "pack",
                "msg": pack.get("msg") or "Brak packa w katalogu.",
                "state": state,
                "saves": saves,
            }
        if pack.get("hash_check", {}).get("build_mismatch"):
            return {
                "ok": False,
                "code": "hash_mismatch",
                "msg": "Pack jest na inny build — najpierw Downgrade w Game Hub.",
                "state": state,
                "saves": saves,
                "crack_buildid": pack.get("crack_bid") or "",
            }
        from sff.game.crack_apply import apply_to_game
        applied = apply_to_game(
            pack["archive"],
            pack.get("game_dir") or game_dir,
            aid,
            passwords=pack.get("passwords"),
            buildid=pack.get("installed_bid") or pack.get("crack_bid") or "",
            target_hashes=(pack.get("fix") or {}).get("target_hashes"),
            href=(pack.get("fix") or {}).get("href") or "",
        )
        applied["path"] = str(pack.get("dest_dir") or "")
        applied["file"] = str(pack.get("archive") or "")

    if not applied.get("ok"):
        return {
            "ok": False,
            "code": applied.get("code") or "apply",
            "msg": applied.get("msg") or "Apply nie wyszedł.",
            "state": state,
            "saves": saves,
            "crack_buildid": str(ev.get("crack_buildid") or ""),
            **{k: applied.get(k) for k in ("hash_check", "backup_zip") if applied.get(k)},
        }

    fresh = build_crack_status(aid, ev.get("name") or game_name or "", steam_path, live=False, fingerprint=True)
    return {
        "ok": True,
        "code": "applied",
        "msg": applied.get("msg") or "Pack wgrany. Backup zapisów zrobiony.",
        "state": classify(fresh, inspect(steam_path, aid, Path(game_dir))),
        "saves": saves,
        "backup_zip": applied.get("backup_zip") or "",
        "restart_steam": True,
    }
