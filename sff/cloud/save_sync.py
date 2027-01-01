"""Per-game Google Drive save sync.

Opt-in list of games. On Kraken start, enabled titles are uploaded.
If a game is installed but local saves are empty and Drive has a copy,
the UI can offer a restore. Paths come from Steam userdata, emulator
folders, Ludusavi (when the manifest is present), name heuristics, and
a user-picked folder.
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

from sff.core.utils import sff_data_dir

logger = logging.getLogger(__name__)

_USERDATA_APP = re.compile(r"[\\/]userdata[\\/]\d+[\\/](\d+)(?:[\\/]remote)?$", re.I)


def _settings():
    from sff.core.storage.settings import get_setting, set_setting
    from sff.core.structs import Settings
    return get_setting, set_setting, Settings


def _json_setting(item, default):
    get_setting, _, _ = _settings()
    raw = get_setting(item) or ""
    if not raw:
        return default
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, type(default)) else default
    except Exception:
        return default


def _write_json(item, value):
    _, set_setting, _ = _settings()
    set_setting(item, json.dumps(value))


def sync_map() -> dict[str, bool]:
    _, _, Settings = _settings()
    raw = _json_setting(Settings.CLOUD_SYNC_GAMES, {})
    out = {}
    for key, val in raw.items():
        aid = str(key).strip()
        if aid.isdigit() and val:
            out[aid] = True
    return out


def is_sync_enabled(app_id) -> bool:
    return str(app_id or "").strip() in sync_map()


def set_sync_enabled(app_id, enabled: bool) -> dict[str, bool]:
    _, _, Settings = _settings()
    aid = str(app_id or "").strip()
    mapping = _json_setting(Settings.CLOUD_SYNC_GAMES, {})
    if not isinstance(mapping, dict):
        mapping = {}
    if enabled:
        mapping[aid] = True
    else:
        mapping.pop(aid, None)
    _write_json(Settings.CLOUD_SYNC_GAMES, mapping)
    return sync_map()


def custom_paths() -> dict[str, str]:
    _, _, Settings = _settings()
    raw = _json_setting(Settings.CLOUD_CUSTOM_SAVE_PATHS, {})
    return {str(k): str(v) for k, v in raw.items() if str(v).strip()}


def dismissed_map() -> dict[str, str]:
    _, _, Settings = _settings()
    return {str(k): str(v) for k, v in _json_setting(Settings.CLOUD_RESTORE_DISMISSED, {}).items()}


def dismiss_restore(app_id, backed_up_at="") -> None:
    _, _, Settings = _settings()
    aid = str(app_id or "").strip()
    mapping = dismissed_map()
    mapping[aid] = str(backed_up_at or "1")
    _write_json(Settings.CLOUD_RESTORE_DISMISSED, mapping)


def steam32_id(steam_path="") -> str:
    get_setting, _, Settings = _settings()
    saved = str(get_setting(Settings.STEAM32_ID) or "").strip()
    if saved.isdigit() and saved != "0":
        return saved
    try:
        from sff.game.unlock_platform import guess_steam32
        return guess_steam32(steam_path)
    except Exception:
        return ""


def _count_files(path: Path) -> tuple[int, int]:
    n = 0
    size = 0
    try:
        if path.is_file():
            return 1, path.stat().st_size
        if not path.is_dir():
            return 0, 0
        for f in path.rglob("*"):
            if f.is_file():
                n += 1
                try:
                    size += f.stat().st_size
                except OSError:
                    pass
    except OSError:
        return 0, 0
    return n, size


def _loc(kind, path, label=""):
    p = Path(path)
    files, size = _count_files(p) if p.exists() else (0, 0)
    return {
        "kind": kind,
        "path": str(p),
        "label": label or p.name or kind,
        "exists": p.exists(),
        "file_count": files,
        "bytes": size,
    }


def _already(paths, candidate) -> bool:
    norm = os.path.normcase(os.path.normpath(str(candidate)))
    return any(os.path.normcase(os.path.normpath(p)) == norm for p in paths)


def detect_locations(app_id, game_name="", steam_path="", steam32="", install_dir=""):
    """All known save folders for one title (existing and user-picked)."""
    aid = str(app_id or "").strip()
    name = str(game_name or "").strip()
    steam32 = str(steam32 or steam32_id(steam_path) or "").strip()
    found = []
    seen = []

    def add(kind, path, label=""):
        if not path or _already(seen, path):
            return
        seen.append(str(path))
        found.append(_loc(kind, path, label))

    if steam_path and steam32 and aid.isdigit():
        remote = Path(steam_path) / "userdata" / steam32 / aid / "remote"
        add("steam", remote, "Steam userdata / remote")

    try:
        from sff.cloud.cloud_saves import _find_game_install_dir, EMU_SAVE_LOCATIONS, CloudSaves
    except Exception:
        _find_game_install_dir = None
        EMU_SAVE_LOCATIONS = {}
        CloudSaves = None

    base = str(install_dir or "").strip()
    if not base and steam_path and aid.isdigit() and _find_game_install_dir:
        try:
            base = _find_game_install_dir(steam_path, int(aid)) or ""
        except Exception:
            base = ""

    if aid.isdigit() and base:
        try:
            from sff.cloud.cloud_save_paths import get_save_paths
            for sp in get_save_paths(int(aid), base) or []:
                add("ludusavi", sp, "Ludusavi")
        except Exception:
            logger.debug("ludusavi paths %s", aid, exc_info=True)

    custom = custom_paths().get(aid, "").strip()
    if custom:
        add("custom", custom, "Wskazany folder")

    if aid.isdigit() and EMU_SAVE_LOCATIONS:
        for loc_name, root in EMU_SAVE_LOCATIONS.items():
            try:
                cand = Path(root) / aid
                if cand.is_dir():
                    add("emu", cand, loc_name)
            except Exception:
                continue

    if CloudSaves and (aid.isdigit() or name):
        try:
            hints = CloudSaves().detect_saves(int(aid) if aid.isdigit() else 0, name)
            for info in hints or []:
                add("heuristic", info.save_path, Path(info.save_path).name)
        except Exception:
            logger.debug("heuristic save scan %s", aid, exc_info=True)

    return found


def _safe_label(app_id, game_name) -> str:
    name = "".join(c if c not in r'\/:*?"<>|' else "_" for c in (game_name or f"App {app_id}"))
    return f"{app_id} - {name}".strip(" ._")


def build_entry(app_id, game_name, locations):
    sources = []
    used = set()
    from sff.cloud.cloud_saves import _safe_source_key, _source_kind
    for loc in locations or []:
        path = str(loc.get("path") or "")
        if not path or not Path(path).exists() or int(loc.get("file_count") or 0) <= 0:
            continue
        kind = loc.get("kind") or "custom"
        location = {
            "steam": "Steam Userdata",
            "ludusavi": "Ludusavi Manifest",
            "custom": "Custom Path",
            "emu": loc.get("label") or "Emulator",
            "heuristic": "Detected Path",
        }.get(kind, loc.get("label") or "Save")
        sources.append({
            "source_path": path,
            "kind": _source_kind(location),
            "location": location,
            "folder_name": Path(path).name,
            "file_count": int(loc.get("file_count") or 0),
            "storage_path": _safe_source_key(path, location, len(sources), used),
        })
    if not sources:
        return None
    return {
        "app_id": int(app_id) if str(app_id).isdigit() else None,
        "game_name": game_name or f"App {app_id}",
        "label": _safe_label(app_id, game_name),
        "location": "Games",
        "source_path": sources[0]["source_path"],
        "folder_name": Path(sources[0]["source_path"]).name,
        "file_count": sum(s["file_count"] for s in sources),
        "sources": sources,
    }


def gdrive_status() -> dict:
    try:
        from sff.cloud.google_drive import is_available, is_authenticated, get_service, get_user_email
    except Exception:
        return {"available": False, "connected": False, "email": ""}
    if not is_available():
        return {"available": False, "connected": False, "email": ""}
    if not is_authenticated():
        return {"available": True, "connected": False, "email": ""}
    svc = get_service()
    email = get_user_email(svc) if svc else ""
    return {"available": True, "connected": bool(svc), "email": email}


def state(steam_path="") -> dict:
    gd = gdrive_status()
    return {
        "gdrive": gd,
        "enabled": sync_map(),
        "custom_paths": custom_paths(),
        "steam32": steam32_id(steam_path),
        "local_backup": str(sff_data_dir() / "save_backups"),
    }


def backup_game(app_id, game_name="", steam_path="", steam32="", install_dir="", progress=None):
    """Local snapshot + Drive upload when connected."""
    def _note(msg):
        if callable(progress):
            try:
                progress(msg)
            except Exception:
                pass

    aid = str(app_id or "").strip()
    locations = detect_locations(aid, game_name, steam_path, steam32, install_dir)
    entry = build_entry(aid, game_name, locations)
    out = {"ok": False, "app_id": aid, "local": "", "gdrive": False, "skipped": False, "log": []}
    if not entry:
        out["skipped"] = True
        out["ok"] = True
        out["log"].append("Brak plików zapisu do skopiowania.")
        return out

    try:
        from sff.cloud.cloud_saves import backup_save_location_local, _get_backup_dir
        dest = str(_get_backup_dir())
        _note(f"Lokalny backup: {entry['label']}")
        local = backup_save_location_local(entry, dest, log_func=out["log"].append)
        if local:
            out["local"] = str(local)
    except Exception as exc:
        out["log"].append(f"Lokalny backup: {exc}")

    gd = gdrive_status()
    if not gd.get("connected"):
        out["ok"] = bool(out["local"])
        out["log"].append("Google Drive niepołączony — tylko lokalna kopia.")
        return out

    try:
        from sff.cloud.google_drive import get_service, get_backup_root
        from sff.cloud.cloud_saves import backup_save_location_gdrive
        _note(f"Drive: {entry['label']}")
        svc = get_service()
        root = get_backup_root(svc) if svc else None
        if svc and root and backup_save_location_gdrive(entry, svc, root, log_func=out["log"].append):
            out["gdrive"] = True
    except Exception as exc:
        out["log"].append(f"Drive: {exc}")

    out["ok"] = bool(out["local"] or out["gdrive"])
    return out


def sync_enabled(steam_path="", games=None, progress=None) -> dict:
    """Upload every opted-in game. `games` is [{app_id, name, path}]."""
    enabled = sync_map()
    gd = gdrive_status()
    summary = {
        "ok": True,
        "connected": bool(gd.get("connected")),
        "synced": 0,
        "skipped": 0,
        "failed": 0,
        "log": [],
        "games": [],
    }
    if not enabled:
        summary["log"].append("Żadna gra nie ma włączonego syncu zapisów.")
        return summary
    if not gd.get("connected"):
        summary["ok"] = False
        summary["log"].append("Połącz Google Drive w Cloud Saves.")
        return summary

    names = {}
    installs = {}
    for row in games or []:
        aid = str(row.get("app_id") or row.get("appid") or "").strip()
        if aid:
            names[aid] = row.get("name") or names.get(aid) or ""
            installs[aid] = row.get("path") or row.get("install_path") or ""

    steam32 = steam32_id(steam_path)
    for aid in enabled:
        name = names.get(aid) or f"App {aid}"
        if callable(progress):
            try:
                progress(f"Sync zapisów: {name}")
            except Exception:
                pass
        result = backup_game(
            aid, name, steam_path, steam32, installs.get(aid, ""),
            progress=progress,
        )
        summary["games"].append({"app_id": aid, "name": name, **{k: result.get(k) for k in ("ok", "gdrive", "skipped")}})
        summary["log"].extend(result.get("log") or [])
        if result.get("skipped"):
            summary["skipped"] += 1
        elif result.get("ok"):
            summary["synced"] += 1
        else:
            summary["failed"] += 1
    summary["ok"] = summary["failed"] == 0
    if summary["synced"]:
        summary["msg"] = f"Zsynchronizowano zapisy {summary['synced']} gier na Google Drive."
    elif summary["skipped"] and not summary["failed"]:
        summary["msg"] = "Brak nowych plików zapisu do wrzucenia."
    else:
        summary["msg"] = "Sync zapisów nie wyszedł."
    return summary


def _installed_ids(steam_path) -> set[str]:
    ids = set()
    if not steam_path:
        return ids
    try:
        from sff.core.storage.vdf import get_steam_libs
        libs = get_steam_libs(Path(steam_path))
        root = Path(steam_path)
        if root not in libs:
            libs = [root] + list(libs)
        for lib in libs:
            try:
                for acf in (lib / "steamapps").glob("appmanifest_*.acf"):
                    part = acf.stem.split("_", 1)[-1]
                    if part.isdigit() and part != "0":
                        ids.add(part)
            except OSError:
                continue
    except Exception:
        pass
    return ids


def _drive_games():
    from sff.cloud.google_drive import get_service, list_backup_locations, is_authenticated
    if not is_authenticated():
        return []
    svc = get_service()
    if not svc:
        return []
    tree = list_backup_locations(svc) or {}
    games = []
    for bucket in tree.values():
        games.extend(bucket.get("games") or [])
    return games


def remap_entry(entry, steam_path, steam32, app_id):
    """Rewrite Drive source paths onto this PC (new Steam32 / install)."""
    patched = dict(entry or {})
    sources = []
    for src in patched.get("sources") or []:
        row = dict(src)
        path = str(row.get("source_path") or "")
        m = _USERDATA_APP.search(path.replace("/", os.sep))
        if m and steam_path and steam32:
            folder = Path(steam_path) / "userdata" / str(steam32) / str(app_id)
            row["source_path"] = str(folder / "remote" if Path(path).name.lower() == "remote" else folder)
        sources.append(row)
    if sources:
        patched["sources"] = sources
        patched["source_path"] = sources[0].get("source_path") or patched.get("source_path")
    return patched


def restore_offers(steam_path="", games=None) -> list[dict]:
    """Installed games with a Drive copy and empty local saves."""
    gd = gdrive_status()
    if not gd.get("connected"):
        return []
    installed = _installed_ids(steam_path)
    for row in games or []:
        if row.get("installed") or row.get("path"):
            aid = str(row.get("app_id") or row.get("appid") or "").strip()
            if aid:
                installed.add(aid)
    names = {
        str(row.get("app_id") or row.get("appid") or ""): row.get("name") or ""
        for row in (games or [])
    }
    dismissed = dismissed_map()
    steam32 = steam32_id(steam_path)
    offers = []
    try:
        remote = _drive_games()
    except Exception as exc:
        logger.debug("list drive saves: %s", exc)
        return []

    for game in remote:
        aid = str(game.get("app_id") or "").strip()
        if not aid:
            name = str(game.get("folder_name") or "")
            head = name.split(" - ", 1)[0].strip()
            if head.isdigit():
                aid = head
        if not aid or aid not in installed:
            continue
        stamp = str(game.get("backed_up_at") or "")
        if dismissed.get(aid) == stamp or (dismissed.get(aid) and not stamp):
            continue
        locs = detect_locations(aid, names.get(aid) or game.get("game_name") or "", steam_path, steam32)
        local_files = sum(int(x.get("file_count") or 0) for x in locs)
        if local_files > 0:
            continue
        offers.append({
            "app_id": aid,
            "name": names.get(aid) or game.get("game_name") or f"App {aid}",
            "backed_up_at": stamp,
            "folder_id": game.get("folder_id") or "",
            "folder_name": game.get("folder_name") or "",
            "entry": game,
        })
    return offers


def restore_game(app_id, game_name="", steam_path="", steam32="", entry=None, progress=None):
    aid = str(app_id or "").strip()
    steam32 = str(steam32 or steam32_id(steam_path) or "").strip()
    if not entry:
        for offer in restore_offers(steam_path, [{"app_id": aid, "name": game_name, "installed": True}]):
            if offer["app_id"] == aid:
                entry = offer.get("entry")
                break
        if not entry:
            try:
                for game in _drive_games():
                    if str(game.get("app_id") or "") == aid:
                        entry = game
                        break
            except Exception:
                entry = None
    if not entry:
        return {"ok": False, "msg": "Na Drive nie ma zapisu tej gry."}

    patched = remap_entry(entry, steam_path, steam32, aid)
    logs = []
    if callable(progress):
        try:
            progress(f"Przywracam zapis: {game_name or aid}")
        except Exception:
            pass
    from sff.cloud.cloud_saves import restore_save_entry
    result = restore_save_entry(patched, log_func=logs.append)
    ok = bool(result.get("ok"))
    if ok:
        dismiss_restore(aid, str(entry.get("backed_up_at") or "1"))
    return {
        "ok": ok,
        "msg": result.get("message") or ("Przywrócono zapis." if ok else "Restore nie wyszedł."),
        "log": logs,
        "results": result.get("results") or [],
    }
