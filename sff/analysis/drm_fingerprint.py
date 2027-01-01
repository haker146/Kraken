"""Narrow PE / folder fingerprint of an *installed* game.

This answers "what is on disk", not "does a scene crack exist".
Denuvo version is never claimed — only presence with evidence.
"""

from __future__ import annotations

import logging
import re
import struct
from pathlib import Path

logger = logging.getLogger(__name__)

_SKIP_EXE = (
    "unins", "unitycrash", "crashpad", "vcredist", "dxsetup", "redist",
    "dotnet", "install", "setup", "unrealcek", "notification_helper",
)
_SKIP_DIR = (
    "_commonredist", "directx", "easyanticheat", "battleye", "engine",
    "__overlay", "support",
)
_ANTI_TAMPER = {
    ".bind": ("steamstub", 92, "PE section .bind"),
    ".vmp0": ("vmprotect", 90, "PE section .vmp0"),
    ".vmp1": ("vmprotect", 90, "PE section .vmp1"),
    ".themida": ("themida", 88, "PE section .themida"),
    ".winlice": ("themida", 80, "PE section .winlice"),
    ".enigma": ("enigma", 85, "PE section .enigma"),
    ".obsidium": ("obsidium", 85, "PE section .obsidium"),
}
_STRING_HINTS = (
    (b"Denuvo", "denuvo", 55, "string Denuvo"),
    (b".denuvo", "denuvo", 70, "string .denuvo"),
    (b"SteamStub", "steamstub", 80, "string SteamStub"),
    (b"VMProtect", "vmprotect", 75, "string VMProtect"),
    (b"Themida", "themida", 70, "string Themida"),
    (b"WinLicense", "themida", 70, "string WinLicense"),
    (b"Arxan", "arxan", 60, "string Arxan"),
    (b"digital.ai", "arxan", 55, "string digital.ai"),
    (b"EasyAntiCheat", "eac", 88, "string EasyAntiCheat"),
    (b"BattlEye", "battleye", 88, "string BattlEye"),
    (b"EncryptedAppTicket", "encrypted_ticket", 88, "string EncryptedAppTicket"),
    (b"GetEncryptedAppTicket", "encrypted_ticket", 90, "string GetEncryptedAppTicket"),
    (b"RequestEncryptedAppTicket", "encrypted_ticket", 90, "string RequestEncryptedAppTicket"),
    (b"Glacier", "glacier", 62, "string Glacier"),
    (b"IOI.Game", "glacier", 70, "string IOI.Game"),
    (b"HitmanAbsolution", "glacier", 65, "string HitmanAbsolution"),
)
_LAUNCHER_FILES = (
    ("uplay_r1_loader64.dll", "ubisoft", 90),
    ("uplay_r1_loader.dll", "ubisoft", 90),
    ("UbisoftConnect.dll", "ubisoft", 85),
    ("upc_r2_loader64.dll", "ubisoft", 88),
    ("EOSSDK-Win64-Shipping.dll", "epic", 92),
    ("EOSSDK-Win32-Shipping.dll", "epic", 90),
    ("Galaxy64.dll", "gog", 85),
    ("Galaxy.dll", "gog", 80),
    ("socialclub.dll", "rockstar", 88),
    ("Launcher.exe", "own_launcher", 70),
    ("GameLauncher.exe", "own_launcher", 75),
)
_AC_FILES = (
    ("EasyAntiCheat_EOS.dll", "eac", 95),
    ("EasyAntiCheat.dll", "eac", 95),
    ("BEClient_x64.dll", "battleye", 95),
    ("BEClient.dll", "battleye", 90),
    ("BEService_x64.exe", "battleye", 90),
)
_GOLDBERG_MARKERS = (b"goldberg", b"gbe_fork", b"offline")
_CREAM_MARKERS = (b"cream_api", b"CreamAPI")
_SMOKE_MARKERS = (b"SmokeAPI", b"smokeapi")


def _read_pe_meta(path: Path) -> dict:
    meta = {"sections": [], "overlay": False, "machine": 0}
    try:
        size = path.stat().st_size
        with path.open("rb") as fh:
            if fh.read(2) != b"MZ":
                return meta
            fh.seek(0x3C)
            pe_off = struct.unpack("<I", fh.read(4))[0]
            fh.seek(pe_off)
            if fh.read(4) != b"PE\x00\x00":
                return meta
            coff = fh.read(20)
            if len(coff) < 20:
                return meta
            machine, num_sections, _, _, _, size_opt, _ = struct.unpack("<HHIIIHH", coff)
            meta["machine"] = machine
            fh.seek(pe_off + 24 + size_opt)
            last_end = 0
            for _ in range(min(num_sections, 96)):
                raw = fh.read(40)
                if len(raw) < 40:
                    break
                name = raw[:8].split(b"\x00", 1)[0].decode("ascii", "ignore").lower()
                raw_size = struct.unpack_from("<I", raw, 16)[0]
                raw_ptr = struct.unpack_from("<I", raw, 20)[0]
                meta["sections"].append(name)
                last_end = max(last_end, raw_ptr + raw_size)
            meta["overlay"] = bool(last_end and size > last_end + 512)
    except Exception as exc:
        logger.debug("PE meta failed for %s: %s", path, exc)
    return meta


def _ascii_blob(path: Path, limit: int = 2_000_000) -> bytes:
    try:
        with path.open("rb") as fh:
            head = fh.read(limit)
            size = path.stat().st_size
            if size > limit + 64_000:
                fh.seek(max(0, size - 262_144))
                head += b"\0" + fh.read(262_144)
            return head
    except Exception:
        return b""


def _add_hit(bucket: dict[str, dict], ident: str, confidence: int, evidence: str, path: Path):
    prev = bucket.get(ident)
    hit = {
        "id": ident,
        "confidence": int(confidence),
        "evidence": evidence,
        "file": path.name,
    }
    if prev is None or confidence > prev["confidence"]:
        bucket[ident] = hit


def find_scan_targets(game_dir) -> list[Path]:
    root = Path(game_dir)
    if not root.is_dir():
        return []
    exes: list[Path] = []
    extras: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel_parts = {p.lower() for p in path.relative_to(root).parts[:-1]}
        name = path.name.lower()
        if name.endswith(".exe"):
            if any(skip in name for skip in _SKIP_EXE):
                continue
            if rel_parts & set(_SKIP_DIR):
                continue
            exes.append(path)
            continue
        if name in {n.lower() for n, _, _ in _LAUNCHER_FILES + _AC_FILES} or name in (
            "steam_api64.dll", "steam_api.dll",
        ):
            extras.append(path)
    exes.sort(key=lambda p: (len(p.relative_to(root).parts), -p.stat().st_size if p.exists() else 0))
    return (exes[:6] + extras)[:12]


def detect_dll_stack(game_dir) -> dict:
    """Goldberg / CreamAPI / SmokeAPI all replace steam_api*.dll."""
    root = Path(game_dir)
    found = {
        "goldberg": False,
        "creamapi": False,
        "smokeapi": False,
        "steam_api64": False,
        "files": [],
        "conflict": None,
    }
    if not root.is_dir():
        return found
    markers = []
    for path in root.rglob("steam_api*.dll"):
        if path.name.lower().endswith(".bak"):
            continue
        found["files"].append(str(path.relative_to(root)).replace("\\", "/"))
        if path.name.lower() == "steam_api64.dll":
            found["steam_api64"] = True
        blob = _ascii_blob(path, 400_000).lower()
        if any(m in blob for m in _GOLDBERG_MARKERS):
            found["goldberg"] = True
            markers.append("goldberg")
        if any(m.lower() in blob for m in _CREAM_MARKERS):
            found["creamapi"] = True
            markers.append("creamapi")
        if any(m.lower() in blob for m in _SMOKE_MARKERS):
            found["smokeapi"] = True
            markers.append("smokeapi")
    if (root / "steam_settings").is_dir() or (root / "steam_settings" / "steam_appid.txt").is_file():
        found["goldberg"] = True
        markers.append("goldberg")
    if (root / "cream_api.ini").is_file() or (root / "creamapi.ini").is_file():
        found["creamapi"] = True
        markers.append("creamapi")
    smoke_configs = {"smokeapi.config.json", "smokeapi.json"}
    if any(p.name.lower() in smoke_configs for p in root.rglob("*.json")):
        found["smokeapi"] = True
        markers.append("smokeapi")
    kinds = []
    if found["goldberg"]:
        kinds.append("Goldberg")
    if found["creamapi"]:
        kinds.append("CreamAPI")
    if found["smokeapi"]:
        kinds.append("SmokeAPI")
    if len(kinds) > 1:
        found["conflict"] = {
            "ids": [k.lower() for k in kinds],
            "message": (
                f"{' + '.join(kinds)} all replace steam_api64.dll. "
                "Keep one: Goldberg for Steam emu, Smoke/Cream for DLC on a real Steam API."
            ),
        }
    return found


def fingerprint_install(game_dir, game_name: str = "") -> dict:
    root = Path(game_dir) if game_dir else Path()
    anti_tamper: dict[str, dict] = {}
    launchers: dict[str, dict] = {}
    anti_cheat: dict[str, dict] = {}
    scanned = []
    if root.is_dir():
        for path in find_scan_targets(root):
            scanned.append(path.name)
            meta = _read_pe_meta(path)
            for section in meta.get("sections") or []:
                hint = _ANTI_TAMPER.get(section)
                if hint:
                    ident, conf, evidence = hint
                    _add_hit(anti_tamper, ident, conf, f"{evidence} in {path.name}", path)
            blob = _ascii_blob(path)
            for needle, ident, conf, evidence in _STRING_HINTS:
                if needle in blob or needle.lower() in blob.lower():
                    bucket = anti_cheat if ident in ("eac", "battleye") else anti_tamper
                    _add_hit(bucket, ident, conf, f"{evidence} in {path.name}", path)
            lower = path.name.lower()
            for fname, ident, conf in _LAUNCHER_FILES:
                if lower == fname.lower():
                    _add_hit(launchers, ident, conf, f"file {path.name}", path)
            for fname, ident, conf in _AC_FILES:
                if lower == fname.lower():
                    _add_hit(anti_cheat, ident, conf, f"file {path.name}", path)
        for child in root.iterdir() if root.is_dir() else []:
            name = child.name.lower()
            if child.is_dir() and name in ("easyanticheat", "easy anti-cheat"):
                _add_hit(anti_cheat, "eac", 90, "folder EasyAntiCheat", child)
            if child.is_dir() and name in ("battleye",):
                _add_hit(anti_cheat, "battleye", 90, "folder BattlEye", child)

    dll = detect_dll_stack(root) if root.is_dir() else detect_dll_stack("")
    at_list = sorted(anti_tamper.values(), key=lambda x: -x["confidence"])
    ac_list = sorted(anti_cheat.values(), key=lambda x: -x["confidence"])
    ln_list = sorted(launchers.values(), key=lambda x: -x["confidence"])

    denuvo = any(x["id"] == "denuvo" for x in at_list)
    steamstub = any(x["id"] == "steamstub" for x in at_list)
    extra_drm = [
        hit for hit in at_list
        if hit["id"] in ("encrypted_ticket", "glacier")
    ]
    extra_drm.extend(hit for hit in ln_list if hit["id"] == "own_launcher")
    extra_drm_ids = {hit["id"] for hit in extra_drm}
    offline = None
    online = None
    if ac_list and not denuvo:
        offline = True
        online = False
    if denuvo:
        offline = False
        online = False
    if not at_list and not ln_list and not ac_list:
        offline = True
        online = None

    return {
        "game_dir": str(root) if root else "",
        "game_name": game_name,
        "scanned": scanned,
        "anti_tamper": at_list,
        "anti_cheat": ac_list,
        "launchers": ln_list,
        "dll_stack": dll,
        "offline_playable": offline,
        "online_playable": online,
        "denuvo_present": denuvo,
        "steamstub_present": steamstub,
        "extra_drm": extra_drm,
        "extra_drm_ids": sorted(extra_drm_ids),
        "own_ticket": "encrypted_ticket" in extra_drm_ids,
        "own_launcher": "own_launcher" in extra_drm_ids or bool(ln_list),
    }
