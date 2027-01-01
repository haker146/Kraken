"""AI as label normalizer / title triager. Never a detector, never a pack judge."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path

from sff.core.utils import sff_data_dir
from sff.network.protection_taxonomy import LABELS, labels_from_text


def generate_json(*_args, **_kwargs):
    return None

logger = logging.getLogger(__name__)

_TTL = 24 * 3600.0
_TRIAGE = ("released", "denuvo_removed", "update_crack", "request", "unrelated")


def _cache_path(kind: str, digest: str) -> Path:
    folder = sff_data_dir() / "ai_label_cache"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{kind}_{digest}.json"


def _load(kind: str, digest: str) -> dict | None:
    path = _cache_path(kind, digest)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if time.time() - float(data.get("cached_at") or 0) > _TTL:
        return None
    payload = data.get("payload")
    return payload if isinstance(payload, dict) else None


def _save(kind: str, digest: str, payload: dict) -> None:
    try:
        _cache_path(kind, digest).write_text(
            json.dumps({"cached_at": time.time(), "payload": payload}, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as exc:
        logger.debug("ai cache write: %s", exc)


def _digest(*chunks: str) -> str:
    blob = "\n".join(str(c or "") for c in chunks).encode("utf-8", errors="replace")
    return hashlib.sha256(blob).hexdigest()[:24]


def _quote_ok(quote: str, source: str) -> bool:
    q = str(quote or "").strip()
    src = str(source or "").lower()
    if len(q) < 4:
        return False
    return q[:12].lower() in src


def normalize_protection(texts: list[str], *, as_of: str = "") -> dict | None:
    """Map messy DRM strings onto the closed label list. No binary, no buildid invention."""
    chunks = [str(t).strip() for t in texts if str(t or "").strip()]
    if not chunks:
        return None
    source = " | ".join(chunks)[:1200]
    digest = _digest("prot_multi", source)
    cached = _load("prot_multi", digest)
    if cached:
        return cached

    allowed = ", ".join(LABELS)
    prompt = (
        "You classify PC game DRM labels from short source quotes.\n"
        "You cannot see executables. Do not say whether a crack exists. "
        "Do not invent a Steam buildid unless those digits appear verbatim in a quote.\n"
        f"Allowed labels: {allowed}\n"
        "List EVERY label the quotes support. Steam plus a launcher is two labels "
        "(e.g. rockstar and steam), never steam alone. Extra anti-tamper (denuvo, arxan) "
        "outranks steam as the primary label.\n"
        "If the quote is TBD/TBA/N/A/unknown, use steam.\n"
        "Return JSON keys: label (primary extra DRM if any, else steam), labels (array), "
        "confidence (0-1), source_quote, as_of (YYYY-MM-DD or empty), "
        "buildid (digits only if copied from the quote, else empty).\n\n"
        f"Quotes:\n{source}"
    )
    parsed = generate_json(
        prompt,
        schema_hint='{"label":"steam","labels":["steam"],"confidence":0.0,"source_quote":"","as_of":"","buildid":""}',
    )
    if not parsed:
        return None
    raw_labels = parsed.get("labels") if isinstance(parsed.get("labels"), list) else []
    labels = []
    for item in raw_labels + [parsed.get("label")]:
        value = str(item or "").strip()
        if value not in LABELS:
            mapped = labels_from_text(value)
            value = mapped[0] if mapped else ""
        if value and value not in labels:
            labels.append(value)
    label = str(parsed.get("label") or "").strip()
    if label not in LABELS:
        mapped = labels_from_text(label)
        label = mapped[0] if mapped else ""
    if label and label not in labels:
        labels.insert(0, label)
    if not label and labels:
        label = labels[0]
    quote = str(parsed.get("source_quote") or "").strip()[:240]
    if not label or not _quote_ok(quote, source):
        return None
    buildid = str(parsed.get("buildid") or "").strip()
    if buildid and buildid not in source:
        buildid = ""
    try:
        conf = float(parsed.get("confidence") or 0)
    except (TypeError, ValueError):
        conf = 0.0
    rec = {
        "label": label,
        "labels": labels,
        "confidence": max(0.0, min(1.0, conf)),
        "source_quote": quote,
        "as_of": str(parsed.get("as_of") or as_of or "").strip()[:10],
        "buildid": buildid,
    }
    _save("prot_multi", digest, rec)
    return rec


def triage_title(title: str, flair: str = "", *, as_of: str = "") -> dict | None:
    """Classify one CrackWatch title. Request stays request."""
    title = str(title or "").strip()
    if not title:
        return None
    digest = _digest("title", flair, title)
    cached = _load("title", digest)
    if cached:
        return cached
    allowed = ", ".join(_TRIAGE)
    prompt = (
        "Classify this r/CrackWatch post. Closed labels only: "
        f"{allowed}.\n"
        "Rules: a crack request is request, never released. "
        "A FitGirl/DODI repack is released as a rumor, not proof a file exists. "
        "denuvo_removed means the publisher stripped Denuvo, not that a crack dropped. "
        "Do not invent dates or buildids. Copy source_quote from the title.\n"
        f"Flair: {flair or '(none)'}\nTitle: {title}"
    )
    parsed = generate_json(
        prompt,
        schema_hint='{"kind":"unrelated","confidence":0.0,"source_quote":"","as_of":""}',
    )
    if not parsed:
        return None
    kind = str(parsed.get("kind") or "").strip()
    if kind not in _TRIAGE:
        return None
    quote = str(parsed.get("source_quote") or "").strip()[:240]
    if quote and quote[:16].lower() not in title.lower():
        quote = title[:240]
    rec = {
        "kind": kind,
        "confidence": 0.0,
        "source_quote": quote or title[:240],
        "as_of": str(parsed.get("as_of") or as_of or "").strip()[:10],
    }
    try:
        rec["confidence"] = max(0.0, min(1.0, float(parsed.get("confidence") or 0)))
    except (TypeError, ValueError):
        pass
    _save("title", digest, rec)
    return rec


def explain_conflict(evidence: dict) -> dict | None:
    """Polish 2–3 sentences when PCGW / Steam / fingerprint disagree. Disk wins."""
    if not isinstance(evidence, dict):
        return None
    digest = _digest(
        "explain",
        str(evidence.get("app_id") or ""),
        str(evidence.get("protection") or ""),
        str((evidence.get("fingerprint") or {}).get("denuvo_present")),
        str(evidence.get("denuvo_removed")),
    )
    cached = _load("explain", digest)
    if cached:
        return cached
    slim = {
        "protection": evidence.get("protection") or evidence.get("drm"),
        "denuvo_removed": evidence.get("denuvo_removed"),
        "steam_only": evidence.get("steam_only"),
        "conflict": evidence.get("protection_conflict"),
        "votes": evidence.get("protection_votes") or evidence.get("votes") or [],
        "disk_denuvo": (evidence.get("fingerprint") or {}).get("denuvo_present"),
        "disk_ticket": (evidence.get("fingerprint") or {}).get("own_ticket"),
        "pcgw": evidence.get("pcgw") or "",
        "steam_notice": evidence.get("steam_drm_notice") or evidence.get("steam_notice") or "",
    }
    prompt = (
        "Wyjaśnij po polsku konflikt źródeł DRM. 2–3 zdania.\n"
        "Dysk (fingerprint) wygrywa z PCGW i notką Steam. "
        "Nie mów czy istnieje crack. Nie wymyślaj URL-i ani build ID.\n"
        f"Evidence: {slim}\n"
        "JSON: summary, disk_wins (bool), source_quote."
    )
    parsed = generate_json(
        prompt,
        schema_hint='{"summary":"","disk_wins":true,"source_quote":""}',
    )
    if not parsed:
        disk = slim.get("disk_denuvo")
        if disk:
            summary = "Na dysku exe ma Denuvo. PCGW albo katalog mogą mówić inaczej — pliki wygrywają."
        elif slim.get("denuvo_removed"):
            summary = "PCGW / Steam mówią, że wydawca zdjął Denuvo, a skan exe tego nie potwierdza."
        else:
            summary = f"Źródła nie zgadzają się ({slim.get('protection')}). Dysk wygrywa, gdy jest skan PE."
        rec = {"summary": summary, "disk_wins": True, "source_quote": "", "from_gemini": False}
        _save("explain", digest, rec)
        return rec
    rec = {
        "summary": str(parsed.get("summary") or "").strip()[:500],
        "disk_wins": bool(parsed.get("disk_wins", True)),
        "source_quote": str(parsed.get("source_quote") or "").strip()[:240],
        "from_gemini": True,
    }
    if not rec["summary"]:
        return None
    _save("explain", digest, rec)
    return rec
