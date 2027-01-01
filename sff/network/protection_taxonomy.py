"""Closed protection labels. Text in, ids out — no free-form DRM names."""

from __future__ import annotations

import re

LABELS = (
    "denuvo",
    "denuvo_removed",
    "arxan",
    "vmprotect",
    "themida",
    "steamstub",
    "eac",
    "battleye",
    "ubisoft",
    "ea",
    "rockstar",
    "epic",
    "battlenet",
    "steam",
    "drm_free",
    "unknown",
)

HUMAN = {
    "denuvo": "Denuvo",
    "denuvo_removed": "Denuvo removed by developer",
    "arxan": "Digital.ai (Arxan)",
    "vmprotect": "VMProtect",
    "themida": "Themida",
    "steamstub": "SteamStub",
    "eac": "Easy Anti-Cheat",
    "battleye": "BattlEye",
    "ubisoft": "Ubisoft Connect",
    "ea": "EA App",
    "rockstar": "Rockstar Launcher",
    "epic": "Epic Online Services",
    "battlenet": "Battle.net",
    "steam": "Steam DRM",
    "drm_free": "DRM-Free",
    "unknown": "Unknown",
}

_PLACEHOLDER_RE = re.compile(
    r"^(tbd|tba|n/?a|n\.a\.|na|unknown|unk|null|undefined|"
    r"to be (determined|announced|decided)|coming soon|-+|\?+)$",
    re.I,
)

_CONFLICT_PAIRS = {frozenset({"denuvo", "denuvo_removed"})}

_RULES = (
    (re.compile(r"denuvo.{0,48}(removed|stripped|dropped|retired)|(removed|stripped|dropped|retired).{0,24}denuvo", re.I), "denuvo_removed"),
    (re.compile(r"denuvo", re.I), "denuvo"),
    (re.compile(r"arxan|digital\.?\s*ai", re.I), "arxan"),
    (re.compile(r"vmprotect", re.I), "vmprotect"),
    (re.compile(r"themida|winlicense", re.I), "themida"),
    (re.compile(r"steamstub|\.bind\b", re.I), "steamstub"),
    (re.compile(r"easy.?anti.?cheat|\beac\b", re.I), "eac"),
    (re.compile(r"battleye", re.I), "battleye"),
    (re.compile(r"ubisoft|uplay", re.I), "ubisoft"),
    (re.compile(r"\bea\s*app\b|\borigin\b|ea desktop", re.I), "ea"),
    (re.compile(r"rockstar|social club", re.I), "rockstar"),
    (re.compile(r"epic|eosdk|\beos\b", re.I), "epic"),
    (re.compile(r"battle\.?net|blizzard", re.I), "battlenet"),
    (re.compile(r"\bsteam\b|ceg", re.I), "steam"),
    (re.compile(r"drm-?free|\bnone\b", re.I), "drm_free"),
)


def is_placeholder(text: str) -> bool:
    value = str(text or "").strip()
    if not value:
        return True
    if _PLACEHOLDER_RE.fullmatch(value):
        return True
    return False


def clean_protection_text(text: str) -> str:
    parts = []
    for token in re.split(r"\s*(?:\+|\/|,|&|\band\b)\s*", str(text or ""), flags=re.I):
        token = token.strip()
        if token and not is_placeholder(token):
            parts.append(token)
    return " + ".join(parts)


def labels_from_text(*chunks: str) -> list[str]:
    blob = clean_protection_text(" ".join(str(c or "") for c in chunks))
    if not blob.strip() or is_placeholder(blob):
        return []
    found = []
    for rx, label in _RULES:
        if rx.search(blob) and label not in found:
            found.append(label)
    if "denuvo_removed" in found and "denuvo" in found:
        found = [x for x in found if x != "denuvo"]
    return found


def human_label(label: str) -> str:
    return HUMAN.get(str(label or "").strip(), HUMAN["unknown"])


def format_labels(labels: list[str]) -> str:
    parts = []
    for label in labels:
        text = human_label(label)
        if text not in parts and label != "unknown":
            parts.append(text)
    return " + ".join(parts)


def labels_conflict(a: str, b: str) -> bool:
    return frozenset({a, b}) in _CONFLICT_PAIRS


LAUNCHER_LABELS = frozenset({"ubisoft", "ea", "rockstar", "epic", "battlenet"})
EXTRA_TAMPER_LABELS = frozenset({"denuvo", "arxan", "vmprotect", "themida", "hypervisor"})


def decide_file_policy(
    *,
    labels,
    denuvo_removed: bool = False,
    drm_free: bool = False,
    catalog_pack: bool = False,
    denuvo_on_disk: bool = False,
) -> dict:
    """Steam-only vs extra crack file. Catalog pack always means a file is needed.

    AI does not call this — it only votes on labels. A pack in crackfiles.json
    is never hidden behind a Steam-DRM-is-enough message.
    """
    ids = {str(x or "").strip() for x in (labels or []) if str(x or "").strip()}
    if denuvo_on_disk:
        denuvo_removed = False
        ids.add("denuvo")
        ids.discard("denuvo_removed")
    if denuvo_removed:
        ids.discard("denuvo")
    launchers = ids & LAUNCHER_LABELS
    tamper = ids & EXTRA_TAMPER_LABELS
    extra = bool(launchers or tamper)
    if (drm_free or denuvo_removed) and not extra:
        return {"steam_only": True, "needs_file": False}
    if extra or (catalog_pack and not drm_free and not denuvo_removed):
        return {"steam_only": False, "needs_file": True}
    return {"steam_only": True, "needs_file": False}
