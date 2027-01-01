"""Save / load / import the user's own cs.rin.ru phpBB session cookie.

No in-app login. The user signs in with their own browser; Kraken either
pastes the Cookie header or copies cs.rin.ru cookies from Chrome/Edge/Brave/Firefox.
"""

from __future__ import annotations

import base64
import ctypes
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger("CSRinSession")

COOKIE_FILE = "cs_rin_cookie.txt"
_HOST_NEEDLE = "cs.rin.ru"
_USER_RE = re.compile(r"(?:^|;\s*)(?:csrinru_)?phpbb3_(?:[0-9a-f]+_)?u=(\d+)", re.I)


def cookie_path() -> Path:
    from sff.core.utils import root_folder, sff_data_dir

    for candidate in (
        Path(COOKIE_FILE),
        sff_data_dir() / COOKIE_FILE,
        root_folder(outside_internal=True) / COOKIE_FILE,
    ):
        if candidate.is_file():
            return candidate.resolve()
    return (root_folder(outside_internal=True) / COOKIE_FILE).resolve()


def load_cookie() -> str:
    path = cookie_path()
    if path.is_file():
        try:
            val = path.read_text(encoding="utf-8").strip()
            if val.lower().startswith("cookie:"):
                val = val.split(":", 1)[1].strip()
            if val:
                return val
        except Exception:
            pass
    return os.environ.get("CSRIN_COOKIE", "") or ""


def save_cookie(raw: str) -> Path:
    text = str(raw or "").strip()
    if text.lower().startswith("cookie:"):
        text = text.split(":", 1)[1].strip()
    parts = []
    skip = {"securitytoken", "securitytoken_expiration"}
    for part in text.split(";"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        key, value = key.strip(), value.strip()
        if not key or not value or key.lower() in skip:
            continue
        parts.append(f"{key}={value}")
    text = "; ".join(parts)
    path = cookie_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + ("\n" if text else ""), encoding="utf-8")
    return path


def clear_cookie() -> None:
    path = cookie_path()
    try:
        if path.is_file():
            path.unlink()
    except Exception as exc:
        logger.debug("clear_cookie: %s", exc)


def session_user_id(cookie: str = "") -> str:
    match = _USER_RE.search(cookie or "")
    if not match:
        return ""
    uid = match.group(1)
    if uid in ("1", "0"):
        return ""
    return uid


def _cookie_pairs(cookie: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for part in str(cookie or "").split(";"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        key, value = key.strip(), value.strip()
        if key and value:
            out[key] = value
    return out


def cookie_has_autologin(cookie: str = "") -> bool:
    return any(key.lower().endswith("_k") and value for key, value in _cookie_pairs(cookie).items())


def cookie_has_sid(cookie: str = "") -> bool:
    return any(key.lower().endswith("_sid") and value for key, value in _cookie_pairs(cookie).items())


def local_session_status() -> Dict[str, object]:
    cookie = load_cookie()
    user_id = session_user_id(cookie)
    has_k = cookie_has_autologin(cookie)
    has_sid = cookie_has_sid(cookie)
    if user_id and not has_k:
        return {
            "ok": False,
            "logged_in": False,
            "user_id": user_id,
            "has_cookie": True,
            "code": "no_autologin",
            "msg": (
                f"Zapisany jest user {user_id}, ale bez ciasteczka „remember me” (k), "
                "więc forum widzi Cię jako gościa. Na cs.rin.ru przy logowaniu zaznacz "
                "Log me on automatically, potem pobierz ciasteczka ponownie."
            ),
        }
    if user_id and has_sid:
        return {
            "ok": False,
            "logged_in": False,
            "user_id": user_id,
            "has_cookie": True,
            "code": "unverified",
            "msg": (
                f"Ciasteczko user {user_id} jest na dysku, ale nie sprawdzone na forum. "
                "Kliknij Sprawdź sesję."
            ),
        }
    if cookie:
        return {
            "ok": False,
            "logged_in": False,
            "user_id": "",
            "has_cookie": True,
            "code": "guest",
            "msg": "Plik ciasteczka jest, ale wygląda na gościa. Zaloguj się i pobierz ponownie.",
        }
    return {
        "ok": False,
        "logged_in": False,
        "user_id": "",
        "has_cookie": False,
        "code": "empty",
        "msg": "Brak ciasteczka cs.rin.ru. Zaloguj się w Chrome z „Log me on automatically”, potem pobierz sesję — albo wklej nagłówek Cookie z F12.",
    }


def test_saved_session(raw: str = "") -> Dict[str, object]:
    cookie = str(raw or "").strip() or load_cookie()
    if cookie:
        save_cookie(cookie)
    from sff.network.cs_rin import CSRinClient

    client = CSRinClient(cookie=cookie)
    try:
        status = client.session_status()
    finally:
        try:
            client.close()
        except Exception:
            pass
    user_id = session_user_id(cookie)
    status = dict(status or {})
    status["user_id"] = user_id or status.get("user_id") or ""
    status["logged_in"] = bool(status.get("ok"))
    status["has_cookie"] = bool(cookie)
    return status


def _dpapi_unprotect(data: bytes) -> bytes:
    class DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", ctypes.c_uint32),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    blob_in = DATA_BLOB(len(data), ctypes.create_string_buffer(data, len(data)))
    blob_out = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    ):
        raise OSError("CryptUnprotectData failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def _chrome_master_key(local_state: Path) -> Optional[bytes]:
    try:
        data = json.loads(local_state.read_text(encoding="utf-8"))
        enc = base64.b64decode(data.get("os_crypt", {}).get("encrypted_key") or "")
    except Exception:
        return None
    if enc.startswith(b"DPAPI"):
        enc = enc[5:]
    if not enc:
        return None
    try:
        return _dpapi_unprotect(enc)
    except Exception as exc:
        logger.debug("chrome master key: %s", exc)
        return None


def _aes_gcm_plain(key: bytes, value: bytes) -> bytes:
    try:
        from Crypto.Cipher import AES
    except Exception:
        from Cryptodome.Cipher import AES
    nonce = value[3:15]
    cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
    return cipher.decrypt_and_verify(value[15:-16], value[-16:])


def _as_cookie_text(plain: bytes) -> str:
    for candidate in (plain, plain[32:] if len(plain) > 32 else b""):
        if not candidate:
            continue
        try:
            text = candidate.decode("utf-8")
        except Exception:
            continue
        if text and "\x00" not in text:
            return text
    return ""


def _decrypt_chrome_value(
    master_key: Optional[bytes],
    value: bytes,
    v20_keys: Optional[List[bytes]] = None,
) -> str:
    if not value:
        return ""
    if value.startswith((b"v10", b"v11")) and master_key:
        try:
            return _as_cookie_text(_aes_gcm_plain(master_key, value))
        except Exception:
            return ""
    if value.startswith(b"v20"):
        for key in v20_keys or []:
            if not key:
                continue
            try:
                text = _as_cookie_text(_aes_gcm_plain(key, value))
            except Exception:
                continue
            if text:
                return text
        return ""
    try:
        return _dpapi_unprotect(value).decode("utf-8", "replace")
    except Exception:
        try:
            return value.decode("utf-8", "replace")
        except Exception:
            return ""


_ELEVATOR_CLSID = {
    "Chrome": "{708860E0-F641-4611-8895-7D867DD3675B}",
    "Edge": "{1FCBE96C-1697-43AF-9140-2897C7C69767}",
    "Brave": "{576B31AF-6369-4B6B-8560-E4B2039D3C9A}",
}

_ELEVATOR_HELPER = r"""
import sys, ctypes
blob = bytes.fromhex(sys.stdin.read().strip())
clsid_s = sys.argv[1] if len(sys.argv) > 1 else "{708860E0-F641-4611-8895-7D867DD3675B}"
ole32 = ctypes.OleDLL("ole32")
oleaut32 = ctypes.WinDLL("oleaut32")
ole32.CoInitializeEx(None, 0x2)
try:
    ole32.CoInitializeSecurity(None, -1, None, None, 0, 3, None, 0, None)
except Exception:
    pass
ole32.CoSetProxyBlanket.argtypes = [
    ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
    ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
]
ole32.CoSetProxyBlanket.restype = ctypes.HRESULT
oleaut32.SysAllocStringByteLen.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
oleaut32.SysAllocStringByteLen.restype = ctypes.c_void_p
oleaut32.SysStringByteLen.argtypes = [ctypes.c_void_p]
oleaut32.SysStringByteLen.restype = ctypes.c_uint32

class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8),
    ]

def guid(text):
    g = GUID()
    ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(g))
    return g

clsid = guid(clsid_s)
punk = ctypes.c_void_p()
ctxs = (0x17, 0x15, 0x4, 0x1)
iids = (
    "{A949CB4E-C4C4-4F61-8A7B-4780F7C7E9AA}",
    "{463ABEC8-C4C4-4DB0-9F5A-6C72633F9A16}",
    "{1BF5208B-295F-43B2-90CA-C4764BC4D3C6}",
    "{F396861E-0C8E-4C53-8306-60250D56CDA5}",
    "{C9C2B807-7731-4F34-81B7-44FF7779522B}",
    "{E12B779C-CDB8-4F19-95AD-3D6EB7870C01}",
)
for ctx in ctxs:
    for iid_s in iids:
        iid = guid(iid_s)
        punk = ctypes.c_void_p()
        hr = ole32.CoCreateInstance(ctypes.byref(clsid), None, ctx, ctypes.byref(iid), ctypes.byref(punk))
        if hr == 0 and punk:
            break
    else:
        continue
    break
else:
    sys.exit(2)
try:
    ole32.CoSetProxyBlanket(punk, 0xFFFFFFFF, 0xFFFFFFFF, None, 6, 3, None, 0x40)
except Exception:
    pass
vtbl = ctypes.cast(ctypes.cast(punk, ctypes.POINTER(ctypes.c_void_p)).contents, ctypes.POINTER(ctypes.c_void_p))
buf = ctypes.create_string_buffer(blob, len(blob))
bstr_in = oleaut32.SysAllocStringByteLen(ctypes.addressof(buf), len(blob))
for idx in range(3, 14):
    try:
        Decrypt = ctypes.WINFUNCTYPE(
            ctypes.HRESULT, ctypes.c_void_p, ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32),
        )(vtbl[idx])
        bstr_out = ctypes.c_void_p()
        err = ctypes.c_uint32(0)
        hr = Decrypt(punk, bstr_in, ctypes.byref(bstr_out), ctypes.byref(err))
    except Exception:
        continue
    if hr == 0 and bstr_out:
        n = oleaut32.SysStringByteLen(bstr_out)
        sys.stdout.write(ctypes.string_at(bstr_out, n).hex())
        sys.exit(0)
sys.exit(3)
"""

_v20_cache: Dict[str, List[bytes]] = {}


def _run_elevator(blob: bytes, clsid: str) -> Optional[bytes]:
    if not blob or os.name != "nt":
        return None
    try:
        proc = subprocess.run(
            [sys.executable, "-c", _ELEVATOR_HELPER, clsid],
            input=blob.hex(),
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=0x08000000,
        )
    except Exception as exc:
        logger.info("IElevator helper: %s", exc)
        return None
    if proc.returncode != 0 or not (proc.stdout or "").strip():
        logger.info(
            "IElevator rc=%s err=%s",
            proc.returncode,
            (proc.stderr or "").strip()[:240],
        )
        return None
    try:
        return bytes.fromhex(proc.stdout.strip())
    except Exception:
        return None


def _key_candidates(blob: bytes) -> List[bytes]:
    out: List[bytes] = []
    seen = set()
    for piece in (blob, blob[-32:] if len(blob) >= 32 else b"", blob[:32] if len(blob) >= 32 else b"", blob[1:33] if len(blob) >= 33 else b""):
        if len(piece) != 32:
            continue
        if piece in seen:
            continue
        seen.add(piece)
        out.append(piece)
    return out


def _v20_keys(local_state: Path, browser: str = "Chrome") -> List[bytes]:
    cache_key = f"{local_state}|{browser}"
    if cache_key in _v20_cache:
        return _v20_cache[cache_key]
    keys: List[bytes] = []
    try:
        data = json.loads(local_state.read_text(encoding="utf-8"))
        raw = base64.b64decode(data.get("os_crypt", {}).get("app_bound_encrypted_key") or "")
    except Exception:
        raw = b""
    blob = raw[4:] if raw.startswith(b"APPB") else b""
    if not blob:
        _v20_cache[cache_key] = keys
        return keys
    clsid = _ELEVATOR_CLSID.get(browser) or _ELEVATOR_CLSID["Chrome"]
    pieces: List[bytes] = []
    elev = _run_elevator(blob, clsid)
    if elev:
        pieces.append(elev)
        try:
            pieces.append(_dpapi_unprotect(elev))
        except Exception:
            pass
    try:
        mid = _dpapi_unprotect(blob)
    except Exception:
        mid = b""
    if mid:
        pieces.append(mid)
        nested = _run_elevator(mid, clsid)
        if nested:
            pieces.append(nested)
    for piece in pieces:
        keys.extend(_key_candidates(piece))
    logger.info("%s v20 keys: %s", browser, len(keys))
    if keys:
        _v20_cache[cache_key] = keys
    return keys


def _is_lock_error(exc: BaseException) -> bool:
    winerr = getattr(exc, "winerror", None)
    if winerr in (5, 32, 33):
        return True
    if isinstance(exc, PermissionError):
        return True
    text = str(exc).lower()
    return "używany przez inny proces" in text or "being used by another process" in text


def _windows_copy_shared(src: Path, dst: Path) -> None:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.argtypes = [
        ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
        ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
    ]
    k32.CreateFileW.restype = ctypes.c_void_p
    k32.ReadFile.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p,
    ]
    k32.ReadFile.restype = ctypes.c_int
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k32.CreateFileW(
        str(src),
        0x80000000,
        7,
        None,
        3,
        0x80,
        None,
    )
    invalid = ctypes.c_void_p(-1).value
    if handle in (None, 0, invalid):
        raise ctypes.WinError(ctypes.get_last_error() or 32)
    try:
        chunks = []
        buf = ctypes.create_string_buffer(1024 * 1024)
        read = ctypes.c_uint32(0)
        while True:
            ok = k32.ReadFile(handle, buf, len(buf), ctypes.byref(read), None)
            if not ok:
                raise ctypes.WinError(ctypes.get_last_error() or 32)
            if read.value == 0:
                break
            chunks.append(buf.raw[: read.value])
        dst.write_bytes(b"".join(chunks))
    finally:
        k32.CloseHandle(handle)


def _copy_file(src: Path, dst: Path) -> None:
    try:
        shutil.copy2(src, dst)
        return
    except OSError as exc:
        if os.name != "nt":
            raise
        try:
            _windows_copy_shared(src, dst)
        except OSError:
            raise exc


def _copy_sqlite(src: Path) -> Optional[Path]:
    if not src.is_file():
        return None
    fd, name = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    tmp = Path(name)
    try:
        _copy_file(src, tmp)
        wal = Path(str(src) + "-wal")
        shm = Path(str(src) + "-shm")
        if wal.is_file():
            try:
                _copy_file(wal, Path(str(tmp) + "-wal"))
            except OSError:
                pass
        if shm.is_file():
            try:
                _copy_file(shm, Path(str(tmp) + "-shm"))
            except OSError:
                pass
        return tmp
    except Exception as exc:
        logger.info("cookie db copy failed %s: %s", src, exc)
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass
        return None


def _browser_procs(*exe_names: str) -> Dict[str, dict]:
    wanted = {name.lower() for name in exe_names}
    found: Dict[str, dict] = {}
    try:
        import psutil
    except Exception:
        return found
    for proc in psutil.process_iter(["name", "exe"]):
        name = str((proc.info or {}).get("name") or "").lower()
        if name not in wanted:
            continue
        rec = found.setdefault(name, {"exe": "", "pids": []})
        rec["pids"].append(proc.pid)
        rec["exe"] = rec["exe"] or str((proc.info or {}).get("exe") or "")
    return found


def _close_browser(exe_name: str, force: bool = False) -> None:
    cmd = ["taskkill", "/IM", exe_name, "/T"]
    if force:
        cmd.append("/F")
    subprocess.run(cmd, capture_output=True, text=True, check=False)


def _wait_unlocked(path: Path, timeout: float = 16.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with path.open("rb"):
                return True
        except OSError:
            time.sleep(0.35)
    return False


def _wait_gone(exe_name: str, timeout: float = 16.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if exe_name.lower() not in _browser_procs(exe_name):
            return True
        time.sleep(0.35)
    return exe_name.lower() not in _browser_procs(exe_name)


def _default_browser_exe(exe_name: str) -> str:
    name = (exe_name or "").lower()
    pf = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
    pf86 = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
    local = _localapp()
    candidates = []
    if name == "chrome.exe":
        candidates = [
            pf / "Google" / "Chrome" / "Application" / "chrome.exe",
            pf86 / "Google" / "Chrome" / "Application" / "chrome.exe",
            local / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
    elif name == "msedge.exe":
        candidates = [
            pf / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            pf86 / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        ]
    elif name == "brave.exe":
        candidates = [
            local / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
            pf / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
        ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return ""


def _relaunch(exe: str) -> None:
    if not exe or not Path(exe).is_file():
        return
    flags = 0x00000008 | 0x00000200
    subprocess.Popen(
        [exe, "--restore-last-session"],
        close_fds=False,
        creationflags=flags,
        cwd=str(Path(exe).parent),
    )


def _clear_stale_singleton(user_data: Path) -> None:
    if not user_data or not user_data.is_dir():
        return
    if _browser_procs("chrome.exe", "msedge.exe", "brave.exe"):
        return
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        path = user_data / name
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass


def _free_debug_port(start: int = 9333) -> int:
    import socket
    for port in range(start, start + 10):
        sock = socket.socket()
        try:
            sock.bind(("127.0.0.1", port))
            sock.close()
            return port
        except OSError:
            try:
                sock.close()
            except Exception:
                pass
    return start


def _read_devtools_port(user_data: Optional[Path]) -> int:
    if not user_data:
        return 0
    path = user_data / "DevToolsActivePort"
    try:
        first = path.read_text(encoding="utf-8", errors="replace").splitlines()[0].strip()
        port = int(first)
        return port if 1 <= port <= 65535 else 0
    except Exception:
        return 0


def _kill_chrome_with_profile(user_data: Path) -> None:
    needle = str(user_data).lower()
    try:
        import psutil
    except Exception:
        return
    for proc in psutil.process_iter(["name", "cmdline"]):
        name = str((proc.info or {}).get("name") or "").lower()
        if name not in ("chrome.exe", "msedge.exe", "brave.exe"):
            continue
        cmd = " ".join(str(x) for x in ((proc.info or {}).get("cmdline") or []))
        if needle and needle in cmd.lower():
            try:
                proc.kill()
            except Exception:
                pass


def _chrome_profile_names(user_data: Path) -> List[str]:
    names = []
    if not user_data or not user_data.is_dir():
        return ["Default"]
    for profile in user_data.iterdir():
        if not profile.is_dir():
            continue
        if profile.name != "Default" and not profile.name.startswith("Profile"):
            continue
        if (profile / "Network" / "Cookies").is_file() or (profile / "Cookies").is_file():
            names.append(profile.name)
    return names or ["Default"]


def _clone_profile_min(src: Path) -> Optional[Path]:
    if not src or not src.is_dir():
        return None
    dest = Path(tempfile.mkdtemp(prefix="kraken-rin-"))
    copied = 0
    files = ["Local State", "First Run", "Last Version"]
    for name in _chrome_profile_names(src):
        files.extend([
            f"{name}/Preferences",
            f"{name}/Secure Preferences",
            f"{name}/Cookies",
            f"{name}/Network/Cookies",
            f"{name}/Network/Cookies-journal",
        ])
    for rel in files:
        src_file = src / rel
        if not src_file.is_file():
            continue
        dst_file = dest / rel
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            _copy_file(src_file, dst_file)
            copied += 1
        except Exception as exc:
            logger.debug("clone %s: %s", rel, exc)
    for name in _chrome_profile_names(src):
        cookies = src / name / "Network" / "Cookies"
        if not cookies.is_file():
            continue
        for suffix in ("-wal", "-shm"):
            side = Path(str(cookies) + suffix)
            if side.is_file():
                try:
                    _copy_file(side, Path(str(dest / name / "Network" / "Cookies") + suffix))
                    copied += 1
                except Exception:
                    pass
    if copied < 2:
        shutil.rmtree(dest, ignore_errors=True)
        return None
    try:
        (dest / "First Run").touch(exist_ok=True)
    except Exception:
        pass
    return dest


def _cdp_json(port: int, path: str, timeout: float = 2.0):
    url = f"http://127.0.0.1:{port}{path}"
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def _cdp_wait_version(port: int, timeout: float = 22.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            data = _cdp_json(port, "/json/version", 1.5)
            if isinstance(data, dict) and data.get("webSocketDebuggerUrl"):
                return data
        except Exception:
            time.sleep(0.35)
    return {}


def _cdp_discover(user_data: Optional[Path], fallback: int, timeout: float = 28.0) -> dict:
    deadline = time.time() + timeout
    ports = []
    if fallback:
        ports.append(fallback)
    while time.time() < deadline:
        file_port = _read_devtools_port(user_data)
        for port in [file_port] + ports:
            if not port:
                continue
            data = _cdp_wait_version(port, timeout=1.2)
            if data:
                return data
        time.sleep(0.35)
    return {}


def _cdp_list(port: int) -> List[dict]:
    for path in ("/json/list", "/json"):
        try:
            data = _cdp_json(port, path, 2.0)
        except Exception:
            continue
        if isinstance(data, list):
            return data
    return []


def _cdp_ws_connect(url: str):
    from websocket import create_connection

    headers = ["Origin: http://127.0.0.1"]
    try:
        return create_connection(url, timeout=12, suppress_origin=True, header=headers)
    except TypeError:
        return create_connection(url, timeout=12, header=headers)


def _cdp_call(ws, req_id: int, method: str, params: Optional[dict] = None, timeout: float = 8.0):
    payload = {"id": req_id, "method": method}
    if params:
        payload["params"] = params
    ws.send(json.dumps(payload))
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = json.loads(ws.recv())
        if data.get("id") != req_id:
            continue
        err = data.get("error")
        if err:
            return None, str(err)
        return data.get("result") or {}, None
    return None, "timeout"


def _rin_from_cdp_cookies(rows: List[dict]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for cookie in rows or []:
        host = str(cookie.get("domain") or cookie.get("host") or "").lower()
        if _HOST_NEEDLE not in host:
            continue
        name = str(cookie.get("name") or "")
        value = str(cookie.get("value") or "")
        if name and value:
            out[name] = value
    return out


def _cdp_pull_cookies(ws, start_id: int) -> Tuple[Dict[str, str], int, List[str]]:
    out: Dict[str, str] = {}
    notes: List[str] = []
    req_id = start_id
    for method, params in (
        ("Storage.enable", None),
        ("Network.enable", None),
        ("Storage.getCookies", None),
        ("Network.getCookies", {"urls": [
            "https://cs.rin.ru/",
            "https://cs.rin.ru/forum/",
            "http://cs.rin.ru/",
        ]}),
        ("Network.getAllCookies", None),
    ):
        req_id += 1
        result, err = _cdp_call(ws, req_id, method, params)
        if err:
            if method not in ("Storage.enable", "Network.enable", "Network.getAllCookies"):
                notes.append(f"{method}: {err}")
            continue
        extra = _rin_from_cdp_cookies(list((result or {}).get("cookies") or []))
        if extra:
            out.update(extra)
    return out, req_id, notes


def _wait_profile_free(user_data: Path, timeout: float = 10.0) -> None:
    lock = user_data / "SingletonLock"
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not lock.exists():
            return
        time.sleep(0.3)


def _launch_debug_chrome(
    exe: str,
    user_data: Optional[Path],
    port: int,
    headless: bool,
    profile: str = "Default",
) -> Optional[subprocess.Popen]:
    args = [exe]
    if user_data and user_data.is_dir():
        args += [f"--user-data-dir={user_data}", f"--profile-directory={profile or 'Default'}"]
    if headless:
        args += ["--headless=new", "--disable-gpu"]
    else:
        args += ["--window-position=-2400,-2400", "--window-size=900,700"]
    args += [
        f"--remote-debugging-port={port}",
        "--remote-allow-origins=*",
        "--remote-debugging-address=127.0.0.1",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-sync",
        "--disable-background-networking",
        "--disable-component-update",
        "--disable-features=Translate,MediaRouter",
        "--hide-crash-restore-bubble",
        "about:blank",
    ]
    flags = 0x08000000 if headless else (0x00000008 | 0x00000200)
    try:
        return subprocess.Popen(
            args,
            close_fds=False,
            creationflags=flags,
            cwd=str(Path(exe).parent),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception as exc:
        logger.info("cdp launch failed: %s", exc)
        return None


def _cdp_cs_rin_cookies(
    exe: str, user_data: Optional[Path] = None, port: int = 0
) -> Tuple[Dict[str, str], str]:
    """Ask Chrome itself for cookies over DevTools — works for v20 App-Bound blobs."""
    if not exe or not Path(exe).is_file():
        return {}, "brak chrome.exe"
    try:
        from websocket import create_connection  # noqa: F401
    except Exception as exc:
        logger.info("cdp: websocket-client missing: %s", exc)
        return {}, "brak biblioteki websocket-client"

    work_dir = user_data if user_data and user_data.is_dir() else None
    cloned = None
    proc = None

    def stop_proc() -> None:
        nonlocal proc
        if proc and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
        proc = None
        if work_dir:
            _kill_chrome_with_profile(work_dir)

    def stop_debug() -> None:
        stop_proc()
        if cloned:
            shutil.rmtree(cloned, ignore_errors=True)

    def pull_once(profile: str, headless: bool, debug_port: int) -> Tuple[Dict[str, str], str]:
        nonlocal proc
        stop_proc()
        proc = _launch_debug_chrome(exe, work_dir, debug_port, headless, profile=profile)
        if not proc:
            return {}, "nie uruchomił debuggera"
        version = _cdp_discover(work_dir, debug_port, timeout=18.0 if headless else 16.0)
        ws_url = str((version or {}).get("webSocketDebuggerUrl") or "")
        if not ws_url:
            return {}, "Chrome nie otworzył portu debugowania"
        live_port = _read_devtools_port(work_dir) if work_dir else 0
        match = re.search(r":(\d+)/", ws_url)
        if match:
            live_port = int(match.group(1))
        elif not live_port:
            live_port = debug_port
        out: Dict[str, str] = {}
        errors: List[str] = []
        sockets = []

        def take(ws, start_id: int) -> int:
            found, next_id, notes = _cdp_pull_cookies(ws, start_id)
            out.update(found)
            errors.extend(notes)
            return next_id

        try:
            browser_ws = _cdp_ws_connect(ws_url)
            sockets.append(browser_ws)
            req_id = take(browser_ws, 0)
            pages = [t for t in _cdp_list(live_port) if str(t.get("type") or "") == "page"]
            rin_pages = [t for t in pages if _HOST_NEEDLE in str(t.get("url") or "").lower()]
            if not rin_pages:
                _cdp_call(
                    browser_ws,
                    req_id + 1,
                    "Target.createTarget",
                    {"url": "https://cs.rin.ru/forum/"},
                )
                deadline = time.time() + 12
                while time.time() < deadline:
                    rin_pages = [
                        t for t in _cdp_list(live_port)
                        if str(t.get("type") or "") == "page"
                        and _HOST_NEEDLE in str(t.get("url") or "").lower()
                    ]
                    if rin_pages:
                        break
                    time.sleep(0.4)
                req_id += 2
            target = (rin_pages or pages or [None])[0]
            if target and target.get("webSocketDebuggerUrl"):
                page_ws = _cdp_ws_connect(str(target["webSocketDebuggerUrl"]))
                sockets.append(page_ws)
                _cdp_call(page_ws, req_id + 1, "Network.enable")
                _cdp_call(page_ws, req_id + 2, "Page.enable")
                time.sleep(1.2)
                req_id = take(page_ws, req_id + 10)
            if not cookie_has_autologin("; ".join(f"{k}={v}" for k, v in out.items())) and sockets:
                time.sleep(1.6)
                take(sockets[-1], req_id + 20)
        except Exception as exc:
            logger.info("cdp cookies: %s", exc)
            errors.append(str(exc))
        finally:
            for ws in sockets:
                try:
                    ws.close()
                except Exception:
                    pass
        if out:
            return out, ""
        return {}, "; ".join(errors[:3]) if errors else "debugger nie oddał ciasteczek cs.rin.ru"

    try:
        if user_data and user_data.is_dir():
            cloned = _clone_profile_min(user_data)
            if cloned:
                work_dir = cloned
            elif _browser_procs(Path(exe).name):
                return {}, "profil Chrome jest zajęty — zamykam go i próbuję jeszcze raz"
        if work_dir:
            _clear_stale_singleton(work_dir)
        profiles = _chrome_profile_names(user_data or work_dir or Path("."))
        last_err = ""
        for profile in profiles:
            debug_port = int(port or 0) or _free_debug_port()
            found, err = pull_once(profile, True, debug_port)
            if not found and err and ("portu debugowania" in err or "nie uruchomił" in err):
                found, err = pull_once(profile, False, debug_port)
            if found:
                logger.info("cdp cs.rin cookies (%s): %s", profile, list(found.keys()))
                return found, ""
            last_err = err or last_err
        logger.info("cdp: no cookies, last=%s", last_err)
        return {}, last_err or "Chrome nie otworzył portu debugowania — spróbuj ponownie za chwilę"
    finally:
        stop_debug()


def _cleanup_sqlite(tmp: Optional[Path]) -> None:
    if not tmp:
        return
    for extra in (tmp, Path(str(tmp) + "-wal"), Path(str(tmp) + "-shm")):
        try:
            extra.unlink(missing_ok=True)
        except Exception:
            pass


def _chromium_cookie_dbs(user_data: Path) -> List[Path]:
    found: List[Path] = []
    if not user_data.is_dir():
        return found
    for profile in user_data.iterdir():
        if not profile.is_dir():
            continue
        if profile.name not in ("Default",) and not profile.name.startswith("Profile"):
            continue
        for rel in ("Network/Cookies", "Cookies"):
            path = profile / rel
            if path.is_file():
                found.append(path)
    return found


def _read_chromium(name: str, user_data: Path) -> Tuple[Dict[str, str], dict]:
    local_state = user_data / "Local State"
    master = _chrome_master_key(local_state) if local_state.is_file() else None
    v20: List[bytes] = []
    out: Dict[str, str] = {}
    stats = {"rows": 0, "v20": 0, "locked": False, "dbs": 0, "v20_keys": 0}
    dbs = _chromium_cookie_dbs(user_data)
    stats["dbs"] = len(dbs)
    if not dbs:
        return out, stats
    for db_path in dbs:
        tmp = _copy_sqlite(db_path)
        if not tmp:
            stats["locked"] = True
            continue
        if local_state.is_file() and not v20:
            v20 = _v20_keys(local_state, name)
            stats["v20_keys"] = len(v20)
        try:
            conn = sqlite3.connect(str(tmp))
            try:
                rows = conn.execute(
                    "SELECT name, value, encrypted_value, host_key FROM cookies "
                    "WHERE host_key LIKE ?",
                    (f"%{_HOST_NEEDLE}%",),
                ).fetchall()
            finally:
                conn.close()
        except Exception as exc:
            logger.debug("%s cookies %s: %s", name, db_path, exc)
            rows = []
        finally:
            _cleanup_sqlite(tmp)
        for cookie_name, plain, encrypted, host in rows:
            if _HOST_NEEDLE not in str(host or "").lower():
                continue
            stats["rows"] += 1
            blob = encrypted or b""
            if blob.startswith(b"v20"):
                stats["v20"] += 1
            value = _decrypt_chrome_value(master, blob, v20) or str(plain or "")
            if cookie_name and value:
                out[str(cookie_name)] = value
    logger.info(
        "%s cookies: dbs=%s rows=%s decrypted=%s v20=%s keys=%s locked=%s",
        name, stats["dbs"], stats["rows"], len(out), stats["v20"],
        stats["v20_keys"], stats["locked"],
    )
    return out, stats


def _read_firefox() -> Dict[str, str]:
    root = Path(os.environ.get("APPDATA", "")) / "Mozilla" / "Firefox" / "Profiles"
    if not root.is_dir():
        return {}
    out: Dict[str, str] = {}
    for profile in root.iterdir():
        db_path = profile / "cookies.sqlite"
        if not db_path.is_file():
            continue
        tmp = _copy_sqlite(db_path)
        if not tmp:
            continue
        try:
            conn = sqlite3.connect(str(tmp))
            try:
                rows = conn.execute(
                    "SELECT name, value, host FROM moz_cookies WHERE host LIKE ?",
                    (f"%{_HOST_NEEDLE}%",),
                ).fetchall()
            finally:
                conn.close()
        except Exception as exc:
            logger.debug("firefox cookies %s: %s", db_path, exc)
            rows = []
        finally:
            _cleanup_sqlite(tmp)
        for cookie_name, value, host in rows:
            if _HOST_NEEDLE not in str(host or "").lower():
                continue
            if cookie_name and value:
                out[str(cookie_name)] = str(value)
    return out


def _localapp() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", ""))


def _chromium_sources() -> List[Tuple[str, Path, str]]:
    local = _localapp()
    return [
        ("Chrome", local / "Google" / "Chrome" / "User Data", "chrome.exe"),
        ("Edge", local / "Microsoft" / "Edge" / "User Data", "msedge.exe"),
        ("Brave", local / "BraveSoftware" / "Brave-Browser" / "User Data", "brave.exe"),
    ]


def _harvest_browsers() -> Tuple[Dict[str, str], List[str], List[str], dict]:
    collected: Dict[str, str] = {}
    used: List[str] = []
    notes: List[str] = []
    summary = {"locked": False, "v20": 0, "rows": 0, "dbs": 0}
    for label, root, _exe in _chromium_sources():
        if not root.is_dir():
            continue
        try:
            found, stats = _read_chromium(label, root)
        except Exception as exc:
            notes.append(f"{label}: {exc}")
            continue
        summary["locked"] = summary["locked"] or bool(stats.get("locked"))
        summary["v20"] += int(stats.get("v20") or 0)
        summary["rows"] += int(stats.get("rows") or 0)
        summary["dbs"] += int(stats.get("dbs") or 0)
        if found:
            collected.update(found)
            used.append(label)
        elif stats.get("locked"):
            notes.append(f"{label}: baza Cookies zablokowana (przeglądarka jest otwarta).")
        elif stats.get("v20"):
            if stats.get("v20_keys"):
                notes.append(f"{label}: mam klucz v20, ale rozszyfrowanie ciasteczek cs.rin.ru nie wyszło.")
            else:
                notes.append(f"{label}: ciasteczka cs.rin.ru są, ale Chrome je zaszyfrował (v20).")
    try:
        ff = _read_firefox()
        if ff:
            collected.update(ff)
            used.append("Firefox")
    except Exception as exc:
        notes.append(f"Firefox: {exc}")
    return collected, used, notes, summary


def _cdp_targets() -> List[Tuple[str, str, str, Path]]:
    seen = set()
    out = []
    for label, root, exe_name in _chromium_sources():
        key = exe_name.lower()
        if key in seen or not root.is_dir():
            continue
        seen.add(key)
        procs = _browser_procs(exe_name)
        exe = ""
        if procs:
            exe = next(iter(procs.values())).get("exe") or ""
        exe = exe or _default_browser_exe(exe_name)
        if exe:
            out.append((label, exe_name, exe, root))
    return out


def _unlock_chromium_then_harvest() -> Tuple[Dict[str, str], List[str], List[str], dict, List[str]]:
    """Decrypt from disk, then a cloned Chrome profile over CDP. Avoid killing the user's Chrome unless needed."""
    collected, used, notes, summary = _harvest_browsers()
    relaunched: List[str] = []
    if collected:
        return collected, used, notes, summary, relaunched

    targets = _cdp_targets()
    if not collected and (summary.get("v20") or summary.get("rows") or targets):
        for label, _exe_name, exe, root in targets:
            notes.append(f"Odczytuję sesję cs.rin.ru z kopii profilu {label} (Twoje okna zostają otwarte).")
            found, err = _cdp_cs_rin_cookies(exe, user_data=root)
            if found:
                collected.update(found)
                if label not in used:
                    used.append(label)
                summary["rows"] = max(int(summary.get("rows") or 0), len(found))
                return collected, used, notes, summary, relaunched
            if err:
                notes.append(f"{label}: {err}.")

    to_close = []
    for label, exe_name, exe, root in targets:
        dbs = _chromium_cookie_dbs(root)
        wait_path = dbs[0] if dbs else root / "Default" / "Network" / "Cookies"
        if _browser_procs(exe_name):
            to_close.append((label, exe_name, exe, wait_path, root))

    if to_close:
        labels = ", ".join(item[0] for item in to_close)
        notes.append(f"Zamykam {labels} na chwilę, żeby zrzucić ciasteczka na dysk.")
        for _label, exe_name, _exe, _db, _root in to_close:
            _close_browser(exe_name, force=False)
        for _label, exe_name, _exe, db, root in to_close:
            if not _wait_gone(exe_name, 14):
                _close_browser(exe_name, force=True)
                _wait_gone(exe_name, 8)
            _wait_unlocked(db, 8)
            _wait_profile_free(root, 8)
            _clear_stale_singleton(root)
        _v20_cache.clear()
        collected, used, notes2, summary = _harvest_browsers()
        notes.extend(notes2)

    if not collected:
        for label, exe_name, exe, root in targets:
            _clear_stale_singleton(root)
            notes.append(f"Druga próba odczytu sesji z {label}.")
            found, err = _cdp_cs_rin_cookies(exe, user_data=root)
            if found:
                collected.update(found)
                if label not in used:
                    used.append(label)
                summary["rows"] = max(int(summary.get("rows") or 0), len(found))
                break
            if err:
                notes.append(f"{label}: {err}.")

    for _label, exe_name, exe, _db, _root in to_close:
        target = exe or _default_browser_exe(exe_name)
        if not target:
            continue
        try:
            _relaunch(target)
            relaunched.append(target)
        except Exception as exc:
            notes.append(f"Nie udało się ponownie otworzyć przeglądarki: {exc}")
    return collected, used, notes, summary, relaunched


def import_from_browsers() -> Dict[str, object]:
    """Copy cs.rin.ru cookies from installed browsers into cs_rin_cookie.txt."""
    collected, used, notes, summary, relaunched = _unlock_chromium_then_harvest()

    if not collected:
        if summary.get("locked"):
            msg = (
                "Chrome trzyma plik Cookies na wyłączność, więc Kraken nie widzi sesji. "
                "Zamknij całkowicie Chrome (wszystkie okna i ikona w zasobniku), "
                "potem kliknij ponownie. Albo wklej nagłówek Cookie: F12 na cs.rin.ru → Network."
            )
            code = "browser_locked"
        elif summary.get("v20") or summary.get("rows"):
            msg = (
                "Chrome trzyma sesję cs.rin.ru zaszyfrowaną (v20) i odczyt przez debugger "
                "nie doszedł. Zostaw Chrome otwarte, kliknij ponownie „Pobierz ciasteczka”. "
                "Gdyby znów padło: F12 na cs.rin.ru → Network → nagłówek Cookie."
            )
            code = "encrypted"
        else:
            msg = (
                "W Chrome nie ma sesji cs.rin.ru. Zaloguj się na forum i zaznacz "
                "Log me on automatically, potem pobierz ciasteczka ponownie."
            )
            code = "empty"
        return {
            "ok": False,
            "code": code,
            "msg": msg,
            "browsers": used,
            "notes": notes,
            "relaunched": relaunched,
        }

    header = "; ".join(f"{k}={v}" for k, v in collected.items() if k and v)
    save_cookie(header)
    user_id = session_user_id(header)
    if not user_id:
        return {
            "ok": False,
            "code": "guest",
            "msg": (
                f"Skopiowano ciasteczka z {', '.join(used) or 'przeglądarki'}, ale wyglądają na gościa. "
                "Zaloguj się na cs.rin.ru i pobierz ponownie."
            ),
            "browsers": used,
            "has_cookie": True,
            "user_id": "",
            "notes": notes,
        }
    live = test_saved_session(header)
    live["browsers"] = used
    live["notes"] = notes
    live["relaunched"] = relaunched
    live["user_id"] = user_id or live.get("user_id") or ""
    live["has_cookie"] = True
    if live.get("ok"):
        live["msg"] = f"Pobrano z {', '.join(used)} — zalogowany jako user {user_id}."
    elif not cookie_has_autologin(header):
        live["code"] = "no_autologin"
        live["msg"] = (
            f"Skopiowano user {user_id}, ale bez „Log me on automatically”. "
            "Forum kasuje taką sesję po zamknięciu Chrome. Zaznacz to przy logowaniu i pobierz ponownie."
        )
    else:
        live["msg"] = (
            f"Pobrano z {', '.join(used)} (user {user_id}), ale forum odrzuciło sesję. "
            "Zaloguj się jeszcze raz (z Log me on automatically) i pobierz ciasteczka."
        )
    return live
