"""Google AI Studio (Gemini) client. Classification only — no crack search."""

from __future__ import annotations

import json
import logging
import re

import httpx

from sff.core.storage.settings import get_setting
from sff.core.structs import Settings

logger = logging.getLogger(__name__)

_API = "https://generativelanguage.googleapis.com/v1beta"
_TIMEOUT = 18.0
_TEST_TIMEOUT = httpx.Timeout(8.0, connect=4.0)

# Text models only. Image / live / TTS / video stay out of the picker.
DEFAULT_MODELS = (
    {"id": "gemini-3.8-flash", "label": "Gemini 3.8 Flash", "hint": "Recommended — current Flash"},
    {"id": "gemini-3.6-flash", "label": "Gemini 3.6 Flash", "hint": "Previous Flash"},
    {"id": "gemini-3.5-flash-lite", "label": "Gemini 3.5 Flash-Lite", "hint": "Cheap, new"},
    {"id": "gemini-3.1-flash-lite", "label": "Gemini 3.1 Flash-Lite", "hint": "Lightweight"},
    {"id": "gemini-3-flash-preview", "label": "Gemini 3 Flash (preview)", "hint": "Preview"},
    {"id": "gemini-3.1-pro-preview", "label": "Gemini 3.1 Pro (preview)", "hint": "Heavier preview"},
    {"id": "gemini-2.5-flash", "label": "Gemini 2.5 Flash", "hint": "Legacy — Google limits new projects"},
    {"id": "gemini-2.5-flash-lite", "label": "Gemini 2.5 Flash-Lite", "hint": "Legacy, cheap"},
    {"id": "gemini-2.5-pro", "label": "Gemini 2.5 Pro", "hint": "Legacy 2.5 reasoning"},
)
DEFAULT_MODEL = "gemini-3.8-flash"

_SKIP_MODEL = re.compile(
    r"image|tts|live|audio|video|omni|embedding|nano-banana|imagen|lyria|"
    r"transcribe|translate|robotics|computer-use|deep-research|antigravity",
    re.I,
)


def api_key() -> str:
    return str(get_setting(Settings.GEMINI_API_KEY) or "").strip()


def enabled() -> bool:
    if not api_key():
        return False
    flag = get_setting(Settings.GEMINI_ENABLED)
    if flag is None:
        return True
    return bool(flag)


def selected_model() -> str:
    raw = str(get_setting(Settings.GEMINI_MODEL) or "").strip()
    return raw or DEFAULT_MODEL


def _headers(key: str) -> dict:
    return {
        "Content-Type": "application/json",
        "x-goog-api-key": key,
    }


def list_models(key: str = "") -> list[dict]:
    token = (key or api_key()).strip()
    catalog = [dict(item) for item in DEFAULT_MODELS]
    if not token:
        return catalog
    try:
        resp = httpx.get(
            f"{_API}/models",
            params={"pageSize": 80, "key": token},
            timeout=_TIMEOUT,
            headers={"User-Agent": "KrakenGemini/1.0"},
        )
        if resp.status_code != 200:
            logger.debug("gemini models %s", resp.status_code)
            return catalog
        remote = []
        for item in (resp.json().get("models") or []):
            name = str(item.get("name") or "").split("/")[-1]
            methods = item.get("supportedGenerationMethods") or []
            if not name or _SKIP_MODEL.search(name):
                continue
            if methods and "generateContent" not in methods:
                continue
            remote.append({
                "id": name,
                "label": str(item.get("displayName") or name),
                "hint": str(item.get("description") or "")[:80],
            })
        if not remote:
            return catalog
        seen = {row["id"] for row in remote}
        for item in catalog:
            if item["id"] not in seen:
                remote.append(item)
        return remote
    except Exception as exc:
        logger.debug("gemini list_models: %s", exc)
        return catalog


def generate_json(prompt: str, *, model: str = "", schema_hint: str = "") -> dict | None:
    """One-shot JSON completion. Returns parsed object or None."""
    if not enabled():
        return None
    token = api_key()
    if not token:
        return None
    mid = (model or selected_model()).strip() or DEFAULT_MODEL
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
        },
    }
    if schema_hint:
        body["contents"][0]["parts"][0]["text"] = f"{prompt}\n\nReturn JSON only. {schema_hint}"
    try:
        resp = httpx.post(
            f"{_API}/models/{mid}:generateContent",
            params={"key": token},
            json=body,
            timeout=_TIMEOUT,
            headers=_headers(token),
        )
        if resp.status_code != 200:
            logger.info("gemini generate %s: %s", resp.status_code, (resp.text or "")[:180])
            return None
        data = resp.json()
        parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
        text = "".join(str(p.get("text") or "") for p in parts).strip()
        if not text:
            return None
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I).strip()
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except Exception as exc:
        logger.debug("gemini generate: %s", exc)
        return None


def test_key(key: str = "", model: str = "") -> dict:
    """Cheap key check: list models. Never call generateContent (too slow on GUI)."""
    token = (key or api_key()).strip()
    if not token:
        return {"ok": False, "error": "no_api_key"}
    mid = (model or selected_model() or DEFAULT_MODEL).strip()
    catalog = [dict(item) for item in DEFAULT_MODELS]
    try:
        resp = httpx.get(
            f"{_API}/models",
            params={"pageSize": 40, "key": token},
            timeout=_TEST_TIMEOUT,
            headers={"User-Agent": "KrakenGemini/1.0"},
        )
        if resp.status_code in (401, 403):
            return {"ok": False, "error": "invalid_key", "model": mid, "models": catalog}
        if resp.status_code != 200:
            return {
                "ok": False,
                "error": f"http_{resp.status_code}",
                "detail": (resp.text or "")[:180],
                "model": mid,
                "models": catalog,
            }
        remote = []
        for item in (resp.json().get("models") or []):
            name = str(item.get("name") or "").split("/")[-1]
            methods = item.get("supportedGenerationMethods") or []
            if not name or _SKIP_MODEL.search(name):
                continue
            if methods and "generateContent" not in methods:
                continue
            remote.append({
                "id": name,
                "label": str(item.get("displayName") or name),
                "hint": str(item.get("description") or "")[:80],
            })
        models = remote or catalog
        seen = {row["id"] for row in models}
        for item in catalog:
            if item["id"] not in seen:
                models.append(item)
        return {"ok": True, "model": mid, "models": models}
    except httpx.TimeoutException:
        return {"ok": False, "error": "timeout", "model": mid, "models": catalog}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "model": mid, "models": catalog}
