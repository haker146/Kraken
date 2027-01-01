"""Drop old Kraken log lines so the Logs page is not a graveyard of last week's errors."""

from __future__ import annotations

import logging
import re
import tempfile
import threading
from datetime import datetime, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_DAYS = 3
MAX_DAYS = 90
MAX_BYTES = 4 * 1024 * 1024
_STAMP = re.compile(r"^(\d{2}/\d{2}/\d{4} \d{1,2}:\d{2}:\d{2} [AP]M)")
_LOCK = threading.Lock()
_SIDECARS = ("crash.log", "err.log", "launch.log")


def retention_days() -> int:
    try:
        from sff.core.storage.settings import get_setting
        from sff.core.structs import Settings
        raw = get_setting(Settings.LOG_RETENTION_DAYS)
        days = int(str(raw if raw not in (None, "") else DEFAULT_DAYS).strip())
    except Exception:
        days = DEFAULT_DAYS
    if days <= 0:
        return 0
    return max(1, min(days, MAX_DAYS))


def cutoff_at(days: int | None = None) -> datetime | None:
    keep = retention_days() if days is None else days
    if keep <= 0:
        return None
    return datetime.now() - timedelta(days=keep)


def parse_stamp(text: str):
    match = _STAMP.match(str(text or ""))
    if not match:
        return None
    try:
        return datetime.strptime(match.group(1), "%m/%d/%Y %I:%M:%S %p")
    except ValueError:
        return None


def record_is_fresh(record: dict, cutoff: datetime | None) -> bool:
    if cutoff is None:
        return True
    stamp = parse_stamp(str(record.get("time") or ""))
    if stamp is None:
        return True
    return stamp >= cutoff


def debug_log_path() -> Path:
    from sff.core.utils import sff_data_dir
    return sff_data_dir() / "debug.log"


def _keep_records(text: str, cutoff: datetime) -> str:
    kept: list[str] = []
    current: list[str] = []
    current_ts = None

    def flush():
        if current and (current_ts is None or current_ts >= cutoff):
            kept.extend(current)

    for line in text.splitlines(keepends=True):
        stamp = parse_stamp(line)
        if stamp is not None and "::" in line[:40]:
            flush()
            current = [line]
            current_ts = stamp
        elif current:
            current.append(line)
        else:
            current = [line]
            current_ts = None
    flush()
    body = "".join(kept)
    encoded = body.encode("utf-8", errors="replace")
    if len(encoded) > MAX_BYTES:
        body = encoded[-MAX_BYTES:].decode("utf-8", errors="replace")
        nl = body.find("\n")
        if 0 <= nl < 400:
            body = body[nl + 1:]
    return body


def prune_debug_log(path: Path | None = None) -> dict:
    days = retention_days()
    target = Path(path) if path else debug_log_path()
    if days <= 0:
        return {"ok": True, "skipped": True, "days": days}
    if not target.is_file():
        return {"ok": True, "missing": True, "days": days}
    cutoff = cutoff_at(days)
    try:
        original = target.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return {"ok": False, "error": str(exc), "days": days}
    kept = _keep_records(original, cutoff)
    if kept == original:
        _prune_sidecars(target.parent, cutoff)
        return {"ok": True, "unchanged": True, "days": days, "bytes": len(kept)}
    tmp_path = None
    try:
        fd, tmp_name = tempfile.mkstemp(prefix="debug.log.", suffix=".tmp", dir=str(target.parent))
        tmp_path = Path(tmp_name)
        with open(fd, "w", encoding="utf-8", errors="replace", newline="") as fh:
            fh.write(kept)
        tmp_path.replace(target)
    except Exception as exc:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass
        return {"ok": False, "error": str(exc), "days": days}
    _prune_sidecars(target.parent, cutoff)
    return {
        "ok": True,
        "days": days,
        "before": len(original),
        "after": len(kept),
    }


def _prune_sidecars(folder: Path, cutoff: datetime) -> None:
    for name in _SIDECARS:
        path = folder / name
        try:
            if not path.is_file() or path.stat().st_size == 0:
                continue
            mtime = datetime.fromtimestamp(path.stat().st_mtime)
            if mtime < cutoff:
                path.write_text("", encoding="utf-8")
        except Exception:
            continue


def prune_open_debug_log() -> dict:
    """Rewrite debug.log while FileHandlers are closed, then reopen them."""
    with _LOCK:
        handlers = []
        seen = set()
        for log_obj in (logging.getLogger("sff"), logging.getLogger()):
            for handler in list(log_obj.handlers):
                if not isinstance(handler, logging.FileHandler):
                    continue
                try:
                    name = Path(handler.baseFilename).name.lower()
                except Exception:
                    continue
                if name != "debug.log" or id(handler) in seen:
                    continue
                seen.add(id(handler))
                handlers.append(handler)
                handler.acquire()
                try:
                    handler.flush()
                    if handler.stream:
                        handler.stream.close()
                        handler.stream = None
                except Exception:
                    pass
                finally:
                    handler.release()
        result = prune_debug_log()
        for handler in handlers:
            handler.acquire()
            try:
                handler.stream = handler._open()
            except Exception:
                pass
            finally:
                handler.release()
        return result
