# SteaMidra - Steam game setup and manifest tool (SFF)
# Copyright (c) 2025-2026 Midrag (https://github.com/Midrags)
#
# This file is part of SteaMidra.
#
# SteaMidra is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# SteaMidra is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with SteaMidra.  If not, see <https://www.gnu.org/licenses/>.

"""Per-game license source: Kraken (LumaCore + Lua) vs a real Steam license.

LumaCore stays installed in the Steam folder for every title. This module
only flips the Lua for one appid, and optionally SmokeAPI inside that
game folder. SmokeAPI is never the default for a Kraken-unlocked game.
"""

from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path

from sff.core.storage.settings import get_setting, set_setting
from sff.core.structs import Settings
from sff.core.utils import root_folder

logger = logging.getLogger(__name__)

MODE_KRAKEN = "kraken"
MODE_OWNED = "owned"
_VALID_MODES = {MODE_KRAKEN, MODE_OWNED}
_ADDAPPID_RE = re.compile(r"addappid\s*\(\s*(\d+)", re.IGNORECASE)


def _aid(app_id) -> str:
    return str(app_id or "").strip()


def saved_lua_path(app_id) -> Path:
    path = root_folder(outside_internal=True) / "saved_lua" / f"{_aid(app_id)}.lua"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def stplugin_lua_path(steam_path, app_id) -> Path:
    return Path(steam_path) / "config" / "stplug-in" / f"{_aid(app_id)}.lua"


def disabled_lua_path(steam_path, app_id) -> Path:
    return Path(steam_path) / "config" / "stplug-in" / f"{_aid(app_id)}.lua.disabled"


def _load_map() -> dict:
    raw = get_setting(Settings.GAME_UNLOCK_MODE_MAP)
    return dict(raw) if isinstance(raw, dict) else {}


def get_entry(app_id) -> dict:
    item = _load_map().get(_aid(app_id))
    if isinstance(item, str):
        return {"mode": item if item in _VALID_MODES else MODE_KRAKEN, "extra_dlc": False}
    if isinstance(item, dict):
        mode = str(item.get("mode") or MODE_KRAKEN)
        if mode not in _VALID_MODES:
            mode = MODE_KRAKEN
        return {"mode": mode, "extra_dlc": bool(item.get("extra_dlc"))}
    return {}


def save_entry(app_id, mode: str, extra_dlc: bool = False) -> dict:
    if mode not in _VALID_MODES:
        mode = MODE_KRAKEN
    if mode == MODE_KRAKEN:
        extra_dlc = False
    data = _load_map()
    entry = {"mode": mode, "extra_dlc": bool(extra_dlc)}
    data[_aid(app_id)] = entry
    set_setting(Settings.GAME_UNLOCK_MODE_MAP, data)
    return entry


def mark_kraken(app_id) -> None:
    """Record Kraken unlock after a Lua install, unless the user marked the title as owned."""
    if not _aid(app_id):
        return
    try:
        if get_entry(app_id).get("mode") == MODE_OWNED:
            return
        save_entry(app_id, MODE_KRAKEN, extra_dlc=False)
    except Exception:
        logger.debug("mark_kraken failed for %s", app_id, exc_info=True)


def resolve_game_dir(steam_path, app_id) -> Path | None:
    if not steam_path:
        return None
    try:
        from sff.core.storage.vdf import get_steam_libs, vdf_load
        libs = get_steam_libs(Path(steam_path)) or []
        for lib in libs:
            acf = lib / "steamapps" / f"appmanifest_{_aid(app_id)}.acf"
            if not acf.exists():
                continue
            state = (vdf_load(acf) or {}).get("AppState") or {}
            installdir = str(state.get("installdir") or "").strip()
            if not installdir:
                continue
            game_dir = lib / "steamapps" / "common" / installdir
            if game_dir.exists():
                return game_dir
    except Exception:
        logger.debug("resolve_game_dir failed for %s", app_id, exc_info=True)
    return None


def lumacore_installed(steam_path) -> bool:
    if not steam_path:
        return False
    root = Path(steam_path)
    return (root / "LumaCore.dll").exists() or (root / "xinput1_4.dll").exists()


def _lua_present(steam_path, app_id) -> bool:
    return bool(steam_path) and stplugin_lua_path(steam_path, app_id).is_file()


def _saved_lua_present(app_id, steam_path=None) -> bool:
    if saved_lua_path(app_id).is_file():
        return True
    if steam_path and disabled_lua_path(steam_path, app_id).is_file():
        return True
    return False


def _smokeapi_installed(game_dir: Path | None) -> bool:
    if not game_dir or not game_dir.exists():
        return False
    try:
        from sff.dlc_unlockers.smokeapi import SmokeAPIUnlocker
        return bool(SmokeAPIUnlocker().is_installed(game_dir))
    except Exception:
        configs = {"smokeapi.config.json", "smokeapi.json"}
        try:
            return any(p.name.lower() in configs for p in game_dir.rglob("*.json"))
        except Exception:
            return False


def _infer_mode(steam_path, app_id) -> str:
    if _lua_present(steam_path, app_id):
        return MODE_KRAKEN
    if _saved_lua_present(app_id, steam_path):
        return MODE_OWNED
    return MODE_KRAKEN


def lua_addappids(steam_path, app_id) -> list[int]:
    """AppIDs already claimed in stplug-in/{appid}.lua (parent + DLC)."""
    path = stplugin_lua_path(steam_path, app_id)
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = []
    seen = set()
    for match in _ADDAPPID_RE.finditer(text):
        try:
            value = int(match.group(1))
        except (TypeError, ValueError):
            continue
        if value in seen:
            continue
        seen.add(value)
        out.append(value)
    return out


def inspect_light(steam_path, app_id, game_dir=None) -> dict:
    """Cheap library-card snapshot: Lua + saved mode, no SmokeAPI folder walk."""
    aid = _aid(app_id)
    lua_on = _lua_present(steam_path, aid)
    saved = get_entry(aid)
    mode = saved.get("mode") or _infer_mode(steam_path, aid)
    root = Path(game_dir) if game_dir else None
    smoke = False
    if root and root.is_dir():
        smoke = any(
            (root / name).is_file()
            for name in ("smokeapi.config.json", "SmokeAPI.config.json", "smokeapi.json")
        )
    conflict = bool(smoke and mode == MODE_KRAKEN)
    return {
        "app_id": aid,
        "mode": mode,
        "lua_present": lua_on,
        "smokeapi_present": smoke,
        "smokeapi_conflict": conflict,
        "lumacore_installed": lumacore_installed(steam_path),
    }


def inspect(steam_path, app_id, game_dir: Path | None = None) -> dict:
    aid = _aid(app_id)
    game_dir = game_dir or resolve_game_dir(steam_path, aid)
    lua_on = _lua_present(steam_path, aid)
    smoke = _smokeapi_installed(game_dir)
    saved = get_entry(aid)
    mode = saved.get("mode") or _infer_mode(steam_path, aid)
    extra_dlc = bool(saved.get("extra_dlc")) if saved else (mode == MODE_OWNED and smoke)
    conflict = bool(smoke and mode == MODE_KRAKEN)
    luma = lumacore_installed(steam_path)
    return {
        "app_id": aid,
        "mode": mode,
        "extra_dlc": extra_dlc and mode == MODE_OWNED,
        "lua_present": lua_on,
        "lua_restore_available": _saved_lua_present(aid, steam_path) or lua_on,
        "smokeapi_present": smoke,
        "smokeapi_conflict": conflict,
        "lumacore_installed": luma,
        "lumacore_global": True,
        "game_dir": str(game_dir) if game_dir else "",
        "restart_steam": False,
        "message": _status_message(mode, luma, conflict, extra_dlc and mode == MODE_OWNED),
    }


def _status_message(mode, luma, conflict, extra_dlc) -> str:
    if conflict:
        return (
            "SmokeAPI replaced steam_api in this folder. On a Kraken-unlocked "
            "title that fights LumaCore and can make the game say you do not own it."
        )
    if mode == MODE_OWNED:
        if extra_dlc:
            return (
                "Using your real Steam license. Extra DLC is unlocked with SmokeAPI "
                "in this game folder. LumaCore stays installed for other titles."
            )
        return (
            "Using your real Steam license. Lua for this app is off. "
            "LumaCore stays installed for other titles."
        )
    if not luma:
        return "Kraken unlock uses LumaCore + Lua. LumaCore is not installed in Steam yet."
    return "Kraken unlock: LumaCore + Lua. Do not replace steam_api.dll in this game."


def _backup_lua(steam_path, app_id) -> Path | None:
    src = stplugin_lua_path(steam_path, app_id)
    if not src.is_file():
        saved = saved_lua_path(app_id)
        return saved if saved.is_file() else None
    dest = saved_lua_path(app_id)
    try:
        shutil.copy2(src, dest)
    except OSError as exc:
        logger.warning("Could not copy Lua to saved_lua: %s", exc)
    disabled = disabled_lua_path(steam_path, app_id)
    try:
        shutil.copy2(src, disabled)
    except OSError as exc:
        logger.warning("Could not write disabled Lua: %s", exc)
    return dest if dest.is_file() else None


def _restore_lua(steam_path, app_id) -> bool:
    from sff.steam_tools_compat import install_lua_to_steam

    candidates = [
        saved_lua_path(app_id),
        disabled_lua_path(steam_path, app_id),
        Path.cwd() / "saved_lua" / f"{_aid(app_id)}.lua",
    ]
    for src in candidates:
        if src.is_file():
            return bool(install_lua_to_steam(Path(steam_path), _aid(app_id), src))
    return _lua_present(steam_path, app_id)


def _remove_lua(steam_path, app_id) -> bool:
    from sff.steam_tools_compat import remove_lua_from_steam
    return bool(remove_lua_from_steam(Path(steam_path), _aid(app_id)))


def _dlc_ids_from_lua(steam_path, app_id) -> list[int]:
    parent = _aid(app_id)
    for path in (stplugin_lua_path(steam_path, app_id), saved_lua_path(app_id), disabled_lua_path(steam_path, app_id)):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        ids = []
        for match in _ADDAPPID_RE.finditer(text):
            value = match.group(1)
            if value != parent:
                try:
                    ids.append(int(value))
                except ValueError:
                    continue
        if ids:
            return ids
    return []


def _uninstall_smokeapi(game_dir: Path | None) -> bool:
    if not game_dir or not game_dir.exists():
        return True
    try:
        from sff.dlc_unlockers.smokeapi import SmokeAPIUnlocker
        unlocker = SmokeAPIUnlocker()
        if not unlocker.is_installed(game_dir):
            return True
        return bool(unlocker.uninstall(game_dir))
    except Exception:
        logger.warning("SmokeAPI uninstall failed in %s", game_dir, exc_info=True)
        return False


def _install_smokeapi(game_dir: Path, app_id, dlc_ids: list[int]) -> tuple[bool, str]:
    from sff.dlc_unlockers.base import UnlockerType
    from sff.dlc_unlockers.downloader import GitHubReleaseDownloader
    from sff.dlc_unlockers.smokeapi import SmokeAPIUnlocker

    cache_val = get_setting(Settings.DLC_UNLOCKER_CACHE_DIR)
    cache_dir = (
        Path(cache_val)
        if cache_val and str(cache_val) not in ("", "(unset)")
        else root_folder(outside_internal=True) / "dlc_unlocker_cache"
    )
    downloader = GitHubReleaseDownloader(cache_dir)
    smoke_dir = downloader.get_cached_dll(UnlockerType.SMOKEAPI) or downloader._get_local_resource(UnlockerType.SMOKEAPI)
    if not smoke_dir:
        try:
            import asyncio
            smoke_dir = asyncio.run(downloader.download_latest(UnlockerType.SMOKEAPI))
        except Exception as exc:
            logger.warning("SmokeAPI download failed: %s", exc)
            smoke_dir = None
    if not smoke_dir:
        return False, "Could not download SmokeAPI. Extra DLC on an owned game can still use the DLC Manager (Lua) without replacing steam_api."
    unlocker = SmokeAPIUnlocker()
    ok = bool(unlocker.install(game_dir, dlc_ids or [], _aid(app_id), smokeapi_dir=Path(smoke_dir)))
    if not ok:
        return False, "SmokeAPI install failed. Original steam_api was left as-is."
    return True, "SmokeAPI installed for extra DLC on this owned title."


def apply(steam_path, app_id, mode: str, extra_dlc: bool = False, game_dir: Path | None = None) -> dict:
    aid = _aid(app_id)
    if not steam_path:
        raise ValueError("Steam path is not set.")
    if mode not in _VALID_MODES:
        raise ValueError(f"Unknown unlock mode: {mode}")
    extra_dlc = bool(extra_dlc) and mode == MODE_OWNED
    game_dir = game_dir or resolve_game_dir(steam_path, aid)
    notes = []
    restart = False

    if mode == MODE_KRAKEN:
        extra_dlc = False
        restored = _restore_lua(steam_path, aid)
        if not restored and not _lua_present(steam_path, aid):
            notes.append("No saved Lua to restore. Download or import this game through Kraken first.")
        else:
            restart = True
        if not _uninstall_smokeapi(game_dir):
            notes.append("Could not restore original steam_api.dll. Close the game and try again.")
        else:
            notes.append("Kraken unlock is on. LumaCore + Lua handle ownership. steam_api is original.")
    else:
        _backup_lua(steam_path, aid)
        if _lua_present(steam_path, aid):
            _remove_lua(steam_path, aid)
            restart = True
        if extra_dlc:
            if not game_dir:
                extra_dlc = False
                _uninstall_smokeapi(game_dir)
                notes.append("Game folder not found, so SmokeAPI was not installed. License is still your real Steam one.")
            else:
                ok, msg = _install_smokeapi(game_dir, aid, _dlc_ids_from_lua(steam_path, aid))
                notes.append(msg)
                if not ok:
                    extra_dlc = False
                    _uninstall_smokeapi(game_dir)
        else:
            if not _uninstall_smokeapi(game_dir):
                notes.append("Could not restore original steam_api.dll. Close the game and try again.")
            else:
                notes.append("This title uses your real Steam license. LumaCore stays on for other games.")

    save_entry(aid, mode, extra_dlc)
    state = inspect(steam_path, aid, game_dir=game_dir)
    state["restart_steam"] = restart
    state["ok"] = not state.get("smokeapi_conflict")
    state["message"] = " ".join(notes) if notes else state.get("message") or ""
    return state
