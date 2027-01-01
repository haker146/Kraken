"""Download, dry-run, apply (with backup zip) and rollback a catalog crack pack."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from sff.analysis.drm_fingerprint import detect_dll_stack
from sff.core.storage.settings import get_setting
from sff.core.structs import Settings
from sff.core.utils import sff_data_dir
from sff.game.crack_state import file_sha256, save as save_state
from sff.game.online_fix import _detect_archiver, _run_extraction_with_timeout
from sff.zip import safe_extract_7z, safe_extract_rar, safe_extract_zip

logger = logging.getLogger(__name__)

DEFAULT_MAX_MB = 80
DEFAULT_PASSWORD = "cs.rin.ru"
_STEAM_API_NAMES = {"steam_api.dll", "steam_api64.dll"}


def max_archive_mb() -> int:
    raw = get_setting(Settings.CRACK_MAX_ARCHIVE_MB)
    try:
        value = int(str(raw or DEFAULT_MAX_MB).strip() or DEFAULT_MAX_MB)
    except ValueError:
        value = DEFAULT_MAX_MB
    return max(8, value)


def cracks_dir(app_id, game_name="") -> Path:
    from pathvalidate import sanitize_filename
    slug = sanitize_filename(str(game_name or "").strip())[:48].strip(" ._") or "game"
    folder = sff_data_dir() / "cracks" / f"{app_id}_{slug}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def backups_dir(app_id) -> Path:
    folder = sff_data_dir() / "crack_backups" / str(app_id)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def passwords_for(fix: dict | None, entry: dict | None = None) -> list[str]:
    found = []
    for source in (fix or {}, entry or {}):
        pwd = str(source.get("password") or "").strip()
        if pwd and pwd not in found:
            found.append(pwd)
    if DEFAULT_PASSWORD not in found:
        found.append(DEFAULT_PASSWORD)
    return found


def _guess_archive_name(href, filename="") -> str:
    import re
    name = str(filename or "").strip()
    if not name:
        path = str(href or "").split("?", 1)[0].rstrip("/")
        name = path.rsplit("/", 1)[-1] if path else ""
    if not name:
        name = "crack.bin"
    lower = name.lower()
    if not any(lower.endswith(ext) for ext in (".zip", ".rar", ".7z", ".7zip")):
        name = f"{name}.zip"
    return re.sub(r'[<>:"/\\|?*]', "_", name)


def _referer_for(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if "cs.rin.ru" in host or host.endswith("rin.ru"):
        return "https://cs.rin.ru/forum/"
    parsed = urlparse(url)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}/"
    return "https://cs.rin.ru/forum/"


def _archive_looks_ok(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size < 64:
        return False
    head = path.read_bytes()[:32].lstrip()
    if head.startswith(b"<") or head.lower().startswith(b"<!doctype"):
        return False
    return True


def _close_game_processes(game_dir) -> None:
    root = Path(game_dir) if game_dir else None
    if not root or not root.is_dir():
        return
    names = []
    try:
        for path in root.iterdir():
            if path.is_file() and path.suffix.lower() == ".exe":
                names.append(path.name)
    except OSError:
        return
    for name in names:
        try:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/F", "/IM", name],
                    capture_output=True,
                    timeout=15,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            else:
                subprocess.run(["pkill", "-x", name], capture_output=True, timeout=15)
        except Exception:
            continue


def download_crack_archive(href, filename, dest_dir, mirrors=None) -> Path | None:
    from sff.network.http_utils import download_to_path
    from sff.network.pixeldrain import _extract_pixeldrain_id, download_pixeldrain

    urls = []
    for raw in [href, *(mirrors or [])]:
        url = str(raw or "").strip()
        if url and url not in urls:
            urls.append(url)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    if not urls:
        return None

    dest = dest_dir / _guess_archive_name(urls[0], filename)
    if _archive_looks_ok(dest):
        logger.info("crack archive cache hit %s", dest.name)
        return dest

    headers_base = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
        "Accept": "*/*",
    }
    last_ok = None
    for url in urls:
        file_id = _extract_pixeldrain_id(url)
        if file_id:
            got = download_pixeldrain(file_id, dest_dir)
            if got and _archive_looks_ok(Path(got)):
                return Path(got)
            continue
        dest = dest_dir / _guess_archive_name(url, filename)
        if _archive_looks_ok(dest):
            return dest
        headers = {**headers_base, "Referer": _referer_for(url)}
        ok = download_to_path(url, dest, headers=headers, timeout=180.0)
        if ok and _archive_looks_ok(dest):
            last_ok = dest
            logger.info("crack archive from %s", urlparse(url).hostname or url)
            break
        if dest.exists():
            dest.unlink(missing_ok=True)
    return last_ok


def _strip_junk_prefix(rel: str) -> str:
    parts = Path(rel.replace("\\", "/")).parts
    skip = {"__macosx", ".ds_store"}
    parts = [p for p in parts if p.lower() not in skip]
    while len(parts) > 1 and parts[0].lower() in {"crack", "crack only", "fix", "update"}:
        parts = parts[1:]
    return str(Path(*parts)) if parts else ""


def list_archive_members(archive_path, passwords: list[str] | None = None) -> list[dict]:
    archive_path = Path(archive_path)
    suffix = archive_path.suffix.lower()
    members = []

    if suffix == ".zip":
        with zipfile.ZipFile(archive_path) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                rel = _strip_junk_prefix(info.filename)
                if not rel:
                    continue
                members.append({
                    "archive_path": info.filename,
                    "path": rel.replace("\\", "/"),
                    "size": int(info.file_size or 0),
                })
        return members

    listed = _list_compressed_members(archive_path, passwords or [])
    if listed is not None:
        return listed
    tmp = Path(tempfile.mkdtemp(prefix="sff_crack_list_"))
    try:
        extract_archive(archive_path, tmp, passwords or [])
        for path in tmp.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(tmp).as_posix()
            clean = _strip_junk_prefix(rel).replace("\\", "/")
            if not clean:
                continue
            members.append({"archive_path": rel, "path": clean, "size": path.stat().st_size})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return members


def _list_compressed_members(archive_path: Path, passwords: list[str]) -> list[dict] | None:
    suffix = archive_path.suffix.lower()
    members: list[dict] = []

    def add(name: str, size: int = 0) -> None:
        rel = str(name or "").replace("\\", "/")
        if not rel or rel.endswith("/"):
            return
        clean = _strip_junk_prefix(rel).replace("\\", "/")
        if clean:
            members.append({"archive_path": rel, "path": clean, "size": int(size or 0)})

    try:
        if suffix == ".rar":
            import rarfile
            with rarfile.RarFile(str(archive_path)) as rf:
                if passwords:
                    rf.setpassword(passwords[0])
                for info in rf.infolist():
                    name = str(info.filename or "")
                    if name.endswith("/") or name.endswith("\\"):
                        continue
                    add(name, getattr(info, "file_size", 0) or 0)
            return members
        if suffix in (".7z", ".7zip"):
            import py7zr
            with py7zr.SevenZipFile(archive_path, mode="r", password=(passwords[0] if passwords else None)) as zf:
                for info in zf.list():
                    if getattr(info, "is_directory", False):
                        continue
                    add(info.filename, getattr(info, "uncompressed", 0) or 0)
            return members
    except Exception as exc:
        logger.debug("compact archive list failed %s: %s", archive_path.name, exc)
        return None
    return None


def _extract_with_archiver(archive_path: Path, dest_dir: Path, passwords: list[str]) -> bool:
    atype, apath = _detect_archiver()
    if not atype or not apath:
        return False
    pwd = next((p for p in (passwords or []) if p), DEFAULT_PASSWORD)
    cmd = (
        [apath, "x", f"-p{pwd}", "-y", str(archive_path), str(dest_dir) + os.sep]
        if atype == "winrar"
        else [apath, "x", f"-p{pwd}", "-y", f"-o{dest_dir}", str(archive_path)]
    )
    ok, _, stderr, err = _run_extraction_with_timeout(cmd)
    if not ok:
        logger.info("archiver extract failed: %s", err or (stderr or b"").decode(errors="replace")[:200])
    return bool(ok)


def extract_archive(archive_path, dest_dir, passwords: list[str] | None = None) -> None:
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    archive_path = Path(archive_path)
    suffix = archive_path.suffix.lower()
    attempts = [None] + list(passwords or [])
    last_exc = None
    if suffix == ".zip":
        import zipfile as zfmod
        for pwd in attempts:
            try:
                with zfmod.ZipFile(archive_path) as zf:
                    raw = pwd.encode("utf-8") if isinstance(pwd, str) else pwd
                    safe_extract_zip(zf, dest_dir, pwd=raw)
                return
            except Exception as exc:
                last_exc = exc
                continue
        raise last_exc or RuntimeError("zip extract failed")
    if suffix == ".rar":
        import rarfile
        for pwd in attempts:
            try:
                with rarfile.RarFile(str(archive_path)) as rf:
                    if pwd:
                        rf.setpassword(pwd)
                    safe_extract_rar(rf, dest_dir)
                return
            except Exception as exc:
                last_exc = exc
                continue
        if _extract_with_archiver(archive_path, dest_dir, passwords or []):
            return
        raise last_exc or RuntimeError("rar extract failed")
    if suffix in (".7z", ".7zip"):
        import py7zr
        for pwd in attempts:
            try:
                with py7zr.SevenZipFile(archive_path, mode="r", password=pwd or None) as zf:
                    safe_extract_7z(zf, dest_dir)
                return
            except Exception as exc:
                last_exc = exc
                continue
        if _extract_with_archiver(archive_path, dest_dir, passwords or []):
            return
        raise last_exc or RuntimeError("7z extract failed")
    raise ValueError(f"Unsupported archive type: {suffix}")


def _conflict_if_api_replaced(game_dir, members: list[dict]) -> dict | None:
    incoming_api = any(
        Path(m.get("path") or "").name.lower() in _STEAM_API_NAMES for m in members
    )
    if not incoming_api:
        return None
    stack = detect_dll_stack(game_dir)
    kinds = []
    if stack.get("goldberg"):
        kinds.append("Goldberg")
    if stack.get("creamapi"):
        kinds.append("CreamAPI")
    if stack.get("smokeapi"):
        kinds.append("SmokeAPI")
    if not kinds:
        return None
    return {
        "ids": [k.lower() for k in kinds],
        "message": (
            f"This pack replaces steam_api64.dll, but the folder already has {', '.join(kinds)}. "
            "Applying will overwrite that unlocker. Rollback can restore the backup zip."
        ),
    }


def preview_apply(archive_path, game_dir, passwords=None) -> dict:
    members = list_archive_members(archive_path, passwords)
    root = Path(game_dir) if game_dir else None
    files = []
    for item in members:
        rel = item["path"]
        existing = bool(root and (root / rel).is_file())
        files.append({
            "path": rel,
            "size": item.get("size") or 0,
            "overwrites": existing,
        })
    return {
        "files": files,
        "overwrite_count": sum(1 for f in files if f["overwrites"]),
        "conflict": _conflict_if_api_replaced(game_dir, members) if game_dir else None,
    }


def _match_target_hashes(extracted_root: Path, target_hashes) -> dict:
    """Compare hashes of files in the pack against catalog target_hashes of the *game* exe.

    Catalog hashes describe the installed game files the pack is built for.
    We cannot hash the live exe here (caller does that). This returns pack file hashes.
    """
    pack_hashes = []
    for path in extracted_root.rglob("*"):
        if path.is_file():
            rel = _strip_junk_prefix(path.relative_to(extracted_root).as_posix()).replace("\\", "/")
            if rel:
                pack_hashes.append({"path": rel, "sha256": file_sha256(path)})
    wanted = []
    for item in target_hashes or []:
        if isinstance(item, str):
            wanted.append({"path": "", "sha256": item.lower()})
        elif isinstance(item, dict) and item.get("sha256"):
            wanted.append({
                "path": str(item.get("path") or "").replace("\\", "/"),
                "sha256": str(item["sha256"]).lower(),
            })
    return {"pack_files": pack_hashes, "catalog_targets": wanted}


def verify_against_game(game_dir, target_hashes) -> dict:
    root = Path(game_dir)
    matched = []
    missing = []
    mismatched = []
    for item in target_hashes or []:
        if isinstance(item, str):
            continue
        rel = str((item or {}).get("path") or "").replace("\\", "/")
        want = str((item or {}).get("sha256") or "").lower()
        if not rel or not want:
            continue
        target = root / rel
        if not target.is_file():
            missing.append(rel)
            continue
        have = file_sha256(target).lower()
        row = {"path": rel, "expected": want, "actual": have}
        if have == want:
            matched.append(row)
        else:
            mismatched.append(row)
    return {
        "matched": matched,
        "missing": missing,
        "mismatched": mismatched,
        "ok": bool(matched) and not mismatched and not missing,
        "build_mismatch": bool(mismatched),
    }


def apply_to_game(
    archive_path,
    game_dir,
    app_id,
    passwords=None,
    buildid="",
    target_hashes=None,
    href="",
) -> dict:
    game_dir = Path(game_dir)
    archive_path = Path(archive_path)
    pre_check = None
    if target_hashes:
        pre_check = verify_against_game(game_dir, target_hashes)
        if pre_check.get("build_mismatch"):
            return {
                "ok": False,
                "code": "hash_mismatch",
                "msg": "Installed exe hashes do not match this pack. It is for another build — downgrade first.",
                "hash_check": pre_check,
            }
    _close_game_processes(game_dir)
    tmp = Path(tempfile.mkdtemp(prefix="sff_crack_apply_"))
    try:
        extract_archive(archive_path, tmp, passwords or [])
        extracted = []
        for path in tmp.rglob("*"):
            if not path.is_file():
                continue
            rel = _strip_junk_prefix(path.relative_to(tmp).as_posix()).replace("\\", "/")
            if not rel:
                continue
            extracted.append((rel, path))
        if not extracted:
            return {"ok": False, "msg": "Archive extracted empty."}

        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_zip = backups_dir(app_id) / f"backup_{stamp}.zip"
        applied_files = []
        added_files = []
        original_hashes = []
        with zipfile.ZipFile(backup_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for rel, src in extracted:
                dest = game_dir / rel
                if dest.is_file():
                    zf.write(dest, rel)
                    try:
                        from sff.analysis.pe_hash import hash_file
                        rec = hash_file(dest)
                        rec["path"] = rel
                        original_hashes.append(rec)
                    except Exception:
                        pass
                else:
                    added_files.append(rel)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
                applied_files.append({"path": rel, "sha256": file_sha256(dest)})

        files_written = bool(applied_files)
        hash_verified = bool(pre_check and (pre_check.get("ok") or pre_check.get("matched")) and not pre_check.get("build_mismatch"))
        rec = save_state(app_id, {
            "applied": True,
            "applied_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "applied_buildid": str(buildid or ""),
            "pinned": True,
            "pinned_buildid": str(buildid or ""),
            "stale": False,
            "stale_reason": "",
            "files_written": files_written,
            "hash_verified": hash_verified,
            "launch_tested": False,
            "verified": files_written,
            "backup_zip": str(backup_zip),
            "applied_files": applied_files,
            "added_files": added_files,
            "original_hashes": original_hashes,
            "href": href,
            "archive": str(archive_path),
        })
        return {
            "ok": True,
            "msg": f"Crack applied. Backup: {backup_zip.name}",
            "backup_zip": str(backup_zip),
            "applied_files": applied_files,
            "added_files": added_files,
            "state": rec,
            "files_written": files_written,
            "hash_verified": hash_verified,
            "verified": files_written,
            "hash_check": pre_check,
        }
    except Exception as exc:
        logger.exception("apply_to_game failed for %s", app_id)
        return {"ok": False, "msg": f"Apply failed: {exc}"}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def rollback(app_id, game_dir, backup_zip="") -> dict:
    rec = {}
    try:
        from sff.game.crack_state import get as get_state, save as save_st
        rec = get_state(app_id)
    except Exception:
        rec = {}
    archive = Path(backup_zip or rec.get("backup_zip") or "")
    if not archive.is_file():
        return {"ok": False, "msg": "No backup zip to restore."}
    game_dir = Path(game_dir)
    added = [str(p).replace("\\", "/") for p in (rec.get("added_files") or []) if p]
    try:
        _close_game_processes(game_dir)
        with zipfile.ZipFile(archive) as zf:
            safe_extract_zip(zf, game_dir)
        for rel in added:
            extra = game_dir / rel
            try:
                if extra.is_file():
                    extra.unlink()
            except OSError:
                pass
        save_state(app_id, {
            "applied": False,
            "verified": False,
            "files_written": False,
            "hash_verified": False,
            "launch_tested": False,
            "stale": False,
            "stale_reason": "rolled back",
            "pinned": False,
            "added_files": [],
            "applied_files": [],
        })
        return {"ok": True, "msg": f"Restored files from {archive.name}."}
    except Exception as exc:
        return {"ok": False, "msg": f"Rollback failed: {exc}"}


def size_report(archive_path) -> dict:
    path = Path(archive_path)
    size_mb = path.stat().st_size / (1024 * 1024) if path.is_file() else 0
    limit = max_archive_mb()
    return {
        "size_mb": round(size_mb, 1),
        "limit_mb": limit,
        "oversized": size_mb >= limit,
    }
