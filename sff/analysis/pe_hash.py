"""SHA-256 / CRC32 of the installed main exe and Steam API DLLs."""

from __future__ import annotations

import hashlib
import logging
import zlib
from pathlib import Path

logger = logging.getLogger(__name__)

_API_NAMES = {"steam_api.dll", "steam_api64.dll"}


def hash_file(path) -> dict:
    path = Path(path)
    sha = hashlib.sha256()
    crc = 0
    size = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            sha.update(chunk)
            crc = zlib.crc32(chunk, crc)
            size += len(chunk)
    return {
        "path": path.name,
        "sha256": sha.hexdigest(),
        "crc32": f"{crc & 0xFFFFFFFF:08x}",
        "size": size,
    }


def hash_install(game_dir, game_name: str = "") -> list[dict]:
    """Hash the main exe + steam_api*.dll. Relative paths from the game root."""
    root = Path(game_dir) if game_dir else Path()
    if not root.is_dir():
        return []
    targets: list[Path] = []
    try:
        from sff.analysis.drm_fingerprint import find_scan_targets
        for path in find_scan_targets(root):
            name = path.name.lower()
            if name.endswith(".exe") or name in _API_NAMES:
                targets.append(path)
    except Exception as exc:
        logger.debug("hash_install scan fallback: %s", exc)
        targets = [
            p for p in list(root.glob("*.exe"))[:4]
            if p.is_file()
        ]
        for name in _API_NAMES:
            hit = root / name
            if hit.is_file():
                targets.append(hit)

    seen: set[str] = set()
    out: list[dict] = []
    for path in targets:
        try:
            rel = path.relative_to(root).as_posix()
        except ValueError:
            rel = path.name
        if rel in seen:
            continue
        seen.add(rel)
        try:
            rec = hash_file(path)
            rec["path"] = rel
            out.append(rec)
        except Exception as exc:
            logger.debug("hash failed for %s: %s", path, exc)
    return out
