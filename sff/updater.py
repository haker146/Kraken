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

import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import httpx

from sff.core.strings import VERSION

logger = logging.getLogger(__name__)

# Hardcoded to ensure updates always fetch from https://github.com/haker146/Kraken/releases


def _parse_version(tag):
    # Strip leading 'v' if present (e.g. v4.5.0)
    s = str(tag or "").strip().lstrip("vV")
    parts = re.split(r"[.\-]", s)
    out = []
    for p in parts:
        try:
            out.append(int(p))
        except ValueError:
            break
    return tuple(out)


def is_newer_version(remote_tag, current):
    r = _parse_version(remote_tag)
    c = _parse_version(current)
    if not r:
        return False
    # Pad with zeros so (4, 5) compares equal to (4, 5, 0)
    n = max(len(r), len(c))
    r = r + (0,) * (n - len(r))
    c = c + (0,) * (n - len(c))
    return r > c


def _is_nsis_install(app_dir: Path) -> bool:
    return (app_dir / "Uninstall.exe").is_file()


def select_windows_asset(release, prefer_installer=True):
    """Select the best Windows release asset.

    Returns (asset_name, download_url, size_bytes, is_installer).
    """
    assets = (release or {}).get("assets") or []
    installer = None
    win_zip = None
    any_zip = None

    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        size = int(asset.get("size") or 0)
        if not name or not url:
            continue
        low = name.lower()
        if low.endswith(".exe") and ("setup" in low or "installer" in low):
            if installer is None:
                installer = (name, url, size, True)
        elif low.endswith(".zip"):
            if "windows" in low or "win" in low or "portable" in low:
                if win_zip is None:
                    win_zip = (name, url, size, False)
            elif any_zip is None:
                any_zip = (name, url, size, False)

    if prefer_installer:
        if installer is not None:
            return installer
        if win_zip is not None:
            return win_zip
        if any_zip is not None:
            return any_zip
    else:
        if win_zip is not None:
            return win_zip
        if any_zip is not None:
            return any_zip
        if installer is not None:
            return installer

    return None, None, 0, False


def _default_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _validate_package(path: Path, is_installer: bool, expected_size: int = 0) -> None:
    if not path.is_file():
        raise RuntimeError("Downloaded update package is missing.")
    actual_size = path.stat().st_size
    if actual_size <= 0:
        raise RuntimeError("Downloaded update package is empty.")
    if expected_size > 0 and actual_size != expected_size:
        raise RuntimeError(
            f"Incomplete update download ({actual_size} / {expected_size} bytes)."
        )
    if is_installer:
        with path.open("rb") as fh:
            magic = fh.read(2)
        if magic != b"MZ":
            raise RuntimeError("Downloaded installer is not a valid Windows executable.")
    else:
        if not zipfile.is_zipfile(path):
            raise RuntimeError("Downloaded archive is corrupted or not a valid ZIP file.")


def download_update_package(download_url: str, asset_name: str, expected_size: int = 0, progress_cb=None) -> Path:
    """Download an update package to %TEMP%/kraken_update with progress reporting."""
    safe_name = os.path.basename(str(asset_name or "kraken-update.bin")).strip()
    if not safe_name:
        safe_name = "kraken-update.bin"
    update_dir = Path(tempfile.gettempdir()) / "kraken_update"
    update_dir.mkdir(parents=True, exist_ok=True)
    target = update_dir / safe_name
    part = update_dir / (safe_name + ".part")

    is_installer = safe_name.lower().endswith(".exe")
    headers = {"User-Agent": "Kraken-Updater"}
    last_emit = 0.0

    try:
        with httpx.stream(
            "GET",
            download_url,
            headers=headers,
            follow_redirects=True,
            timeout=httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=15.0),
        ) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length") or expected_size or 0)
            downloaded = 0
            with part.open("wb") as fh:
                for chunk in resp.iter_bytes(chunk_size=128 * 1024):
                    if not chunk:
                        continue
                    fh.write(chunk)
                    downloaded += len(chunk)
                    if progress_cb is not None:
                        now = time.monotonic()
                        if now - last_emit >= 0.12 or (total > 0 and downloaded >= total):
                            pct = int(min(100, (downloaded * 100) / total)) if total > 0 else -1
                            progress_cb(downloaded, total, pct)
                            last_emit = now
        if progress_cb is not None:
            final_size = part.stat().st_size if part.exists() else 0
            progress_cb(final_size, total or final_size, 100)
        _validate_package(part, is_installer=is_installer, expected_size=expected_size)
        if target.exists():
            try:
                target.unlink()
            except OSError:
                pass
        part.replace(target)
        return target
    except Exception:
        try:
            if part.exists():
                part.unlink()
        except OSError:
            pass
        raise


def _build_windows_updater_script() -> str:
    return (
        "param(\r\n"
        "    [int]$TargetPid,\r\n"
        "    [string]$PackagePath,\r\n"
        "    [string]$AppDir,\r\n"
        "    [string]$ExeName,\r\n"
        "    [string]$LogPath,\r\n"
        "    [string]$Mode\r\n"
        ")\r\n"
        "$ErrorActionPreference = 'Stop'\r\n"
        "$scriptPath = $MyInvocation.MyCommand.Path\r\n"
        "$tmpExtract = $null\r\n"
        "try {\r\n"
        "    if ($TargetPid -gt 0) {\r\n"
        "        $proc = Get-Process -Id $TargetPid -ErrorAction SilentlyContinue\r\n"
        "        if ($proc) {\r\n"
        "            if (-not $proc.WaitForExit(15000)) {\r\n"
        "                Stop-Process -Id $TargetPid -Force -ErrorAction SilentlyContinue\r\n"
        "                Start-Sleep -Milliseconds 800\r\n"
        "            } else {\r\n"
        "                Start-Sleep -Milliseconds 400\r\n"
        "            }\r\n"
        "        }\r\n"
        "    }\r\n"
        "    # Wait briefly if exe is still locked by antivirus/cleanup\r\n"
        "    $exeBase = [System.IO.Path]::GetFileNameWithoutExtension($ExeName)\r\n"
        "    $deadline = (Get-Date).AddSeconds(10)\r\n"
        "    while ((Get-Date) -lt $deadline) {\r\n"
        "        $running = Get-Process -Name $exeBase -ErrorAction SilentlyContinue\r\n"
        "        if (-not $running) { break }\r\n"
        "        Start-Sleep -Milliseconds 300\r\n"
        "    }\r\n"
        "    if ($Mode -eq 'installer') {\r\n"
        "        $argList = '/S /D=' + $AppDir\r\n"
        "        $inst = Start-Process -FilePath $PackagePath -ArgumentList $argList -Wait -PassThru -WindowStyle Hidden\r\n"
        "        if ($inst.ExitCode -ne 0) {\r\n"
        "            \"FAIL: Installer exited with code $($inst.ExitCode)\" | Set-Content -LiteralPath $LogPath -Encoding UTF8\r\n"
        "        } else {\r\n"
        "            \"OK: Installed silently from $PackagePath\" | Set-Content -LiteralPath $LogPath -Encoding UTF8\r\n"
        "        }\r\n"
        "    } else {\r\n"
        "        $tmpExtract = Join-Path ([System.IO.Path]::GetDirectoryName($PackagePath)) ('extract_' + [Guid]::NewGuid().ToString('N'))\r\n"
        "        New-Item -ItemType Directory -Path $tmpExtract -Force | Out-Null\r\n"
        "        Expand-Archive -LiteralPath $PackagePath -DestinationPath $tmpExtract -Force\r\n"
        "        $entries = @(Get-ChildItem -LiteralPath $tmpExtract -Force)\r\n"
        "        $srcDir = $tmpExtract\r\n"
        "        if ($entries.Count -eq 1 -and $entries[0].PSIsContainer) {\r\n"
        "            $srcDir = $entries[0].FullName\r\n"
        "        }\r\n"
        "        $internalDir = Join-Path $AppDir '_internal'\r\n"
        "        if (Test-Path -LiteralPath $internalDir) {\r\n"
        "            Remove-Item -LiteralPath $internalDir -Recurse -Force -ErrorAction SilentlyContinue\r\n"
        "        }\r\n"
        "        Copy-Item -Path (Join-Path $srcDir '*') -Destination $AppDir -Recurse -Force\r\n"
        "        \"OK: Portable update applied from $PackagePath\" | Set-Content -LiteralPath $LogPath -Encoding UTF8\r\n"
        "    }\r\n"
        "} catch {\r\n"
        "    \"FAIL: $($_.Exception.Message)\" | Set-Content -LiteralPath $LogPath -Encoding UTF8\r\n"
        "} finally {\r\n"
        "    if ($tmpExtract -and (Test-Path -LiteralPath $tmpExtract)) {\r\n"
        "        Remove-Item -LiteralPath $tmpExtract -Recurse -Force -ErrorAction SilentlyContinue\r\n"
        "    }\r\n"
        "    if ($PackagePath -and (Test-Path -LiteralPath $PackagePath)) {\r\n"
        "        Remove-Item -LiteralPath $PackagePath -Force -ErrorAction SilentlyContinue\r\n"
        "    }\r\n"
        "    $exePath = Join-Path $AppDir $ExeName\r\n"
        "    if (Test-Path -LiteralPath $exePath) {\r\n"
        "        Start-Process -FilePath $exePath -WorkingDirectory $AppDir\r\n"
        "    }\r\n"
        "    if ($scriptPath -and (Test-Path -LiteralPath $scriptPath)) {\r\n"
        "        Remove-Item -LiteralPath $scriptPath -Force -ErrorAction SilentlyContinue\r\n"
        "    }\r\n"
        "}\r\n"
    )


def launch_silent_update(package_path: Path, app_dir: Path | None = None, exe_name: str | None = None) -> None:
    """Spawn a detached headless updater that applies the update and restarts Kraken."""
    if sys.platform != "win32":
        raise RuntimeError("Automatic silent self-update is currently supported on Windows only.")
    if not getattr(sys, "frozen", False):
        raise RuntimeError("Automatic self-update requires a packaged Kraken executable.")

    pkg = Path(package_path).resolve()
    if not pkg.is_file():
        raise RuntimeError("Update package not found.")

    resolved_app_dir = (app_dir or _default_app_dir()).resolve()
    resolved_app_dir_str = str(resolved_app_dir).rstrip("\\/")
    resolved_exe = exe_name or Path(sys.executable).name
    mode = "installer" if pkg.suffix.lower() == ".exe" else "zip"
    log_path = str(resolved_app_dir / "tmp_updater.log")

    script_path = pkg.parent / "apply_update.ps1"
    script_path.write_text(_build_windows_updater_script(), encoding="utf-8-sig")

    cmd = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-WindowStyle",
        "Hidden",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script_path),
        "-TargetPid",
        str(os.getpid()),
        "-PackagePath",
        str(pkg),
        "-AppDir",
        resolved_app_dir_str,
        "-ExeName",
        resolved_exe,
        "-LogPath",
        log_path,
        "-Mode",
        mode,
    ]

    _DETACHED_PROCESS = 0x00000008
    _CREATE_NEW_PROCESS_GROUP = 0x00000200
    _CREATE_NO_WINDOW = 0x08000000
    _CREATE_BREAKAWAY_FROM_JOB = 0x01000000

    base_flags = _DETACHED_PROCESS | _CREATE_NEW_PROCESS_GROUP | _CREATE_NO_WINDOW
    try:
        subprocess.Popen(
            cmd,
            cwd=str(pkg.parent),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=base_flags | _CREATE_BREAKAWAY_FROM_JOB,
        )
    except OSError:
        # Some job objects disallow breakaway; retry without it
        subprocess.Popen(
            cmd,
            cwd=str(pkg.parent),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=base_flags,
        )


def schedule_app_exit(delay_ms: int = 350) -> None:
    """Exit the running GUI process cleanly so the detached updater can replace files."""
    def _exit_now():
        try:
            from PyQt6.QtWidgets import QApplication
            app = QApplication.instance()
            if app is not None:
                app.quit()
        except Exception:
            pass
        # Ensure exit even if a modal or background thread keeps Qt alive
        import threading
        def _hard_exit():
            time.sleep(2.5)
            os._exit(0)
        threading.Thread(target=_hard_exit, daemon=True).start()

    try:
        from PyQt6.QtCore import QTimer
        from PyQt6.QtWidgets import QApplication
        if QApplication.instance() is not None:
            QTimer.singleShot(delay_ms, _exit_now)
            return
    except Exception:
        pass
    time.sleep(max(0, delay_ms) / 1000.0)
    os._exit(0)


class Updater:

    _LATEST_URL = "https://api.github.com/repos/haker146/Kraken/releases/latest"
    _RELEASES_URL = "https://api.github.com/repos/haker146/Kraken/releases"
    _HEADERS = {"Accept": "application/vnd.github.v3+json", "User-Agent": "Kraken-Updater"}

    @staticmethod
    def get_latest_stable():
        try:
            resp = httpx.get(
                Updater._LATEST_URL,
                headers=Updater._HEADERS,
                follow_redirects=True,
                timeout=10.0,
            )
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, dict) and not data.get("draft"):
                    return data
        except Exception as exc:
            logger.debug("Updater.get_latest_stable /latest failed: %s", exc)

        # Fallback: /releases/latest can 404 if latest is draft/prerelease
        try:
            list_resp = httpx.get(
                Updater._RELEASES_URL,
                headers=Updater._HEADERS,
                follow_redirects=True,
                timeout=10.0,
            )
            if list_resp.status_code != 200:
                return None
            releases = list_resp.json()
            if not isinstance(releases, list):
                return None
            for release in releases:
                if not isinstance(release, dict):
                    continue
                if release.get("draft") is True or release.get("prerelease") is True:
                    continue
                return release
        except Exception as exc:
            logger.debug("Updater.get_latest_stable /releases fallback failed: %s", exc)
        return None

    @staticmethod
    def get_latest_prerelease():
        url = Updater._RELEASES_URL
        while True:
            resp = httpx.get(url, headers=Updater._HEADERS, follow_redirects=True, timeout=30.0)
            releases = json.loads(resp.text)
            for release in releases:
                tag = release.get("tag_name")
                if tag and is_newer_version(tag, VERSION) and release.get("prerelease") is True:
                    return release
            if "next" in resp.links:
                url = resp.links["next"]["url"]
            else:
                break
        return None

    @staticmethod
    def update_available():
        release = Updater.get_latest_stable()
        if not release:
            return False, None
        remote_tag = release.get("tag_name") or ""
        if not is_newer_version(remote_tag, VERSION):
            return False, release
        return True, release

    @staticmethod
    def get_update_info():
        is_newer, release = Updater.update_available()
        if not release:
            return {
                "ok": False,
                "update_available": False,
                "current": VERSION,
                "latest": "",
                "release_url": "",
                "notes": "",
                "asset_name": "",
                "download_url": "",
                "asset_size": 0,
                "is_installer": False,
                "can_auto_install": False,
            }
        latest = str(release.get("tag_name") or "").strip()
        notes = str(release.get("body") or "").strip()
        if not notes and latest:
            notes = Updater.fetch_release_notes(latest)
        app_dir = _default_app_dir()
        prefer_installer = _is_nsis_install(app_dir)
        asset_name, download_url, asset_size, is_installer = select_windows_asset(
            release,
            prefer_installer=prefer_installer,
        )
        can_auto = bool(
            sys.platform == "win32"
            and getattr(sys, "frozen", False)
            and download_url
            and asset_name
        )
        return {
            "ok": True,
            "update_available": bool(is_newer),
            "current": VERSION,
            "latest": latest,
            "release_url": str(release.get("html_url") or ""),
            "notes": notes,
            "asset_name": asset_name or "",
            "download_url": download_url or "",
            "asset_size": int(asset_size or 0),
            "is_installer": bool(is_installer),
            "can_auto_install": can_auto,
        }

    @staticmethod
    def fetch_release_notes(version):
        if not version:
            return ""
        url = f"https://api.github.com/repos/haker146/Kraken/releases/tags/{version}"
        try:
            resp = httpx.get(
                url,
                headers=Updater._HEADERS,
                follow_redirects=True,
                timeout=10.0,
            )
            if resp.status_code != 200:
                return ""
            data = resp.json()
            if not isinstance(data, dict):
                return ""
            body = data.get("body")
            return body if isinstance(body, str) else ""
        except Exception:
            return ""


# Module-level convenience for the A9 startup hook.
def fetch_release_notes(version):
    return Updater.fetch_release_notes(version)
