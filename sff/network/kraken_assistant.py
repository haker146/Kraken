"""Kraken Assistant: Polish prose from crack_status evidence.

Gemini never invents build IDs or download URLs. Forum links come from the
catalog (cs.rin.ru threads) or a search URL on that forum — not mega/gofile.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import quote_plus

from sff.network.gemini_client import enabled as gemini_enabled
from sff.network.gemini_client import generate_json

logger = logging.getLogger(__name__)

_APPID_RE = re.compile(r"\b(\d{6,7})\b")
_HTTP_RE = re.compile(r"https?://[^\s)>\"]+", re.I)
_LINK_RE = re.compile(
    r"\b(link|linka|linku|url|mega|gofile|pixeldrain|pobierz|pobrać|pobrac|"
    r"gdzie (?:to |go )?(?:znajdę|znajde|ściągn|sciagn)|podaj)\b",
    re.I,
)
_FOLLOW_RE = re.compile(
    r"\b(link|linka|url|pobierz|pobrać|podaj|gdzie|jak |"
    r"ten pack|tej wersji|tej gry|nadal|denuvo|build|cs\.rin|rin|"
    r"hasło|haslo|instal|crack|pack)\b",
    re.I,
)
_KNOWN = {
    "hogwarts": "990080",
    "hogwarts legacy": "990080",
    "cyberpunk": "1091500",
    "indiana jones": "2677660",
    "007": "3159330",
    "first light": "3159330",
    "rdr2": "1174180",
    "rdr 2": "1174180",
    "red dead": "1174180",
    "redemption 2": "1174180",
    "red redemption": "1174180",
    "red redem": "1174180",
}


_VERSION_RE = re.compile(
    r"(?:wersj\w*|version).{0,24}(?:crack|pack)|(?:crack|pack).{0,24}(?:wersj\w*|version)|"
    r"najnowsz\w*.{0,24}(?:crack|pack)",
    re.I,
)
_INSTALL_RE = re.compile(r"jak\s+zainstal|jak\s+wgra|jak\s+aplik|preview|apply", re.I)
_DRM_RE = re.compile(r"denuvo|drm|ochron|zabezpiecz|launcher|arxan|social club", re.I)


def _link_intent(query: str) -> bool:
    return bool(_LINK_RE.search(str(query or "")))


def _query_intent(query: str) -> str:
    q = str(query or "")
    versionish = bool(_VERSION_RE.search(q))
    if _link_intent(q) and re.search(r"link|url|mega|gofile|pixeldrain|pobierz|pobra", q, re.I):
        return "links"
    if versionish:
        return "version"
    if _INSTALL_RE.search(q):
        return "install"
    if _DRM_RE.search(q):
        return "drm"
    return "general"


def _looks_like_followup(query: str) -> bool:
    q = str(query or "").strip().lower()
    if not q:
        return False
    if _APPID_RE.search(q):
        return False
    if any(key in q for key in _KNOWN):
        return False
    return bool(_FOLLOW_RE.search(q)) or len(q.split()) <= 8


def _resolve_title(query: str, *, allow_suggest: bool = True) -> dict:
    q = str(query or "").strip()
    hit = {"app_id": "", "name": "", "query": q}
    if not q:
        return hit
    digits = _APPID_RE.search(q)
    if digits:
        hit["app_id"] = digits.group(1)
    low = q.lower()
    if not hit["app_id"]:
        for key, aid in sorted(_KNOWN.items(), key=lambda kv: -len(kv[0])):
            if key in low:
                hit["app_id"] = aid
                break
    try:
        from sff.game_list_fallback import get_app_name, suggest_titles
    except Exception:
        get_app_name = lambda _aid: ""
        suggest_titles = lambda *args, **kwargs: []
    if hit["app_id"]:
        hit["name"] = get_app_name(hit["app_id"]) or ""
        return hit
    if not allow_suggest:
        return hit
    try:
        rows = suggest_titles([q], limit=4) or []
    except Exception:
        rows = []
    if rows:
        first = rows[0]
        hit["app_id"] = str(first.get("app_id") or first.get("appid") or "")
        hit["name"] = str(first.get("name") or "")
    return hit


def _forum_links(ev: dict, name: str) -> list[dict]:
    links = []
    seen = set()

    def _add(url, label, kind):
        url = str(url or "").strip()
        if not url or not url.startswith("http") or url in seen:
            return
        if re.search(r"mega\.nz|gofile|mediafire|pixeldrain|anonfiles|rapidgator", url, re.I):
            if kind != "catalog_pack":
                return
        seen.add(url)
        links.append({"url": url, "label": label, "kind": kind})

    for url in ev.get("source_crack") or []:
        if re.search(r"cs\.rin\.ru", str(url), re.I):
            _add(url, "Wątek cs.rin.ru (z katalogu)", "cs_rin")
        else:
            _add(url, "Źródło z katalogu", "catalog")
    for vote in ev.get("protection_votes") or []:
        if not isinstance(vote, dict):
            continue
        if vote.get("id") == "pcgamingwiki" and vote.get("url"):
            _add(vote.get("url"), "PCGamingWiki", "pcgw")
    title = quote_plus((name or "game").strip() or "game")
    aid = str(ev.get("app_id") or "").strip()
    if aid.isdigit():
        _add(f"https://store.steampowered.com/app/{aid}/", "Strona Steam (DRM)", "steam")
    _add(
        f"https://cs.rin.ru/forum/search.php?keywords={title}&terms=all&sc=1&sf=titleonly&sr=topics&sk=t&sd=d&st=0&ch=300&submit=Search",
        "Szukaj wątku na cs.rin.ru",
        "cs_rin_search",
    )
    _add(
        f"https://www.pcgamingwiki.com/w/index.php?search={title}",
        "Szukaj DRM na PCGamingWiki",
        "pcgw_search",
    )
    return links[:8]


def _install_steps(ev: dict) -> list[str]:
    denuvo_removed = bool(ev.get("denuvo_removed"))
    steam_only = bool(ev.get("steam_only"))
    needs_file = bool(ev.get("needs_crack_file"))
    catalog = bool(ev.get("catalog_found") or (ev.get("fix") or {}).get("href"))
    lua = bool(ev.get("lua"))
    luma = bool(ev.get("lumacore_installed"))
    steps = []
    if not luma:
        steps.append("Zainstaluj LumaCore (sidebar → Setup LumaCore), potem zrestartuj Steam.")
    else:
        steps.append("LumaCore jest w folderze Steam — zostaw je. To licencja, nie crack exe.")
    if not lua:
        steps.append("Pobierz grę przez Store / Lua, żeby powstał plik stplug-in/{appid}.lua.")
    else:
        steps.append("Lua tej gry już jest w stplug-in.")
    if steam_only or denuvo_removed:
        steps.append("Ten tytuł nie potrzebuje extra pliku crack — LumaCore + Lua wystarczy. Zrestartuj Steam i odpal z biblioteki.")
        return steps
    if needs_file and catalog:
        steps.append("Otwórz Game Hub → zakładka Crack. Tam jest pack z katalogu Krakena.")
        steps.append("Preview files, potem Apply to game folder (hasło archiwum często cs.rin.ru).")
        if not ev.get("match_latest"):
            steps.append("Pack może być na inny build niż najnowszy Steam — wtedy Downgrade w Game Hub, potem Apply.")
        steps.append("Nie wklejaj SmokeAPI na tytuł odblokowany Krakeneem — to psuje ownership.")
    elif needs_file:
        steps.append("W katalogu Krakena nie ma pliku. Game Hub → Crack → Search pack (sesja cs.rin.ru w Ustawieniach).")
        steps.append("Albo otwórz wątek / wyszukiwarkę cs.rin.ru z linków poniżej — Kraken nie zgaduje URL-i mega.")
    else:
        steps.append("Extra plik nie jest wymagany według evidence.")
    return steps


def _hit_ids(items) -> list[str]:
    out = []
    for hit in items or []:
        if isinstance(hit, dict):
            out.append(str(hit.get("id") or hit.get("human") or "").lower())
        else:
            out.append(str(hit or "").lower())
    return [x for x in out if x]


def _pack_meta(ev: dict) -> tuple[str, list[str]]:
    fix = ev.get("fix") or {}
    name = str(fix.get("filename") or fix.get("name") or "").strip()
    badges = [str(x) for x in (fix.get("badges") or []) if x]
    return name, badges


def _drm_line(ev: dict) -> str:
    protection = ev.get("protection") or ev.get("drm") or "unknown"
    notes = str(ev.get("notes") or "")
    denuvo_removed = bool(ev.get("denuvo_removed"))
    denuvo_disk = bool((ev.get("fingerprint") or {}).get("denuvo_present"))
    steam_only = bool(ev.get("steam_only"))
    ids = set(_hit_ids(ev.get("launchers"))) | set(_hit_ids(ev.get("anti_tamper")))
    blob = f"{protection} {notes}".lower()
    has_rockstar = "rockstar" in ids or "rockstar" in blob or "social club" in blob
    has_arxan = "arxan" in ids or "arxan" in blob or "digital.ai" in blob
    has_denuvo = denuvo_disk or (
        not denuvo_removed
        and re.search(r"denuvo", str(protection), re.I)
        and "removed" not in str(protection).lower()
    )
    never_denuvo = bool(re.search(r"never (shipped|had) denuvo|nie (miał|mial).*denuvo", notes, re.I))
    if has_denuvo:
        return (
            f"Denuvo jest w ochronie ({protection}). LumaCore odblokowuje tylko licencję Steam — "
            "nie zdejmuje Denuvo, bez packa gra nie wstanie."
        )
    if denuvo_removed and steam_only:
        return "Denuvo zdjęte przez wydawcę. Extra crack nie jest wymagany — LumaCore + Lua."
    if has_rockstar:
        extra = " + Digital.ai/Arxan" if has_arxan else ""
        never = " Nie ma Denuvo na PC." if (never_denuvo or not has_denuvo) else ""
        return (
            f"{never} Ochrona to launcher Rockstar (Social Club){extra}. "
            "LumaCore nie zastąpi cracka launchera — potrzebny pack do folderu gry."
        ).strip()
    if steam_only:
        return f"Ochrona: {protection}. Wystarczy LumaCore + Lua."
    return (
        f"Ochrona: {protection}. LumaCore pokrywa tylko Steam DRM, "
        "nie launchery (Rockstar / Ubisoft) ani Arxan."
    )


def _build_line(ev: dict) -> str:
    latest = str(ev.get("latest_buildid") or "").strip()
    installed = str(ev.get("installed_buildid") or "").strip()
    if not latest:
        return "Kraken nie dostał najnowszego builda ze Steama — nie zgaduję numeru."
    line = f"Najnowszy build Steam: {latest}."
    if installed:
        line += f" Zainstalowany: {installed}."
    return line


def _pack_line(ev: dict) -> str:
    steam_only = bool(ev.get("steam_only"))
    denuvo_removed = bool(ev.get("denuvo_removed"))
    catalog = bool(ev.get("catalog_found") or ev.get("can_install"))
    match_latest = bool(ev.get("match_latest"))
    pack_explicit = bool(ev.get("pack_build_explicit"))
    crack = str(ev.get("crack_buildid") or "").strip()
    latest = str(ev.get("latest_buildid") or "").strip()
    fname, badges = _pack_meta(ev)
    file_bit = f" Plik z katalogu: {fname}" if fname else ""
    if badges:
        file_bit += f" ({', '.join(badges)})"
    if file_bit and not file_bit.endswith("."):
        file_bit += "."
    if steam_only or (denuvo_removed and not ev.get("needs_crack_file")):
        return "Extra crack niepotrzebny — LumaCore + Lua."
    if match_latest and pack_explicit and crack:
        return f"Katalog ma pack na build {crack} = najnowszy Steam.{file_bit} Game Hub → Crack → Apply."
    if catalog and pack_explicit and crack and latest and crack != latest:
        return f"Katalog ma pack na build {crack}, nie na najnowszy Steam {latest}.{file_bit}"
    if catalog:
        return (
            f"W katalogu jest pack, ale bez potwierdzonego numeru wersji/builda.{file_bit} "
            "Nie zgaduję sceny z Reddita. Game Hub → Crack: Preview / Apply."
        )
    return (
        "W katalogu Krakena nie ma pliku. Szukaj wątku na cs.rin.ru "
        "albo Game Hub → Crack → Search pack."
    )


def _fallback_prose(ev: dict, intent: str = "general") -> dict:
    name = ev.get("name") or ev.get("game_name") or f"App {ev.get('app_id')}"
    denuvo_line = _drm_line(ev)
    build_line = _build_line(ev)
    pack_line = _pack_line(ev)
    fname, badges = _pack_meta(ev)
    if intent == "version":
        if fname:
            verdict = (
                f"Najnowszy pack, jaki Kraken ma w katalogu: {fname}"
                f"{' (' + ', '.join(badges) + ')' if badges else ''}. "
                "Katalog nie podaje numeru wersji exe — nie zgaduję sceny z Reddita. "
                "Szczegóły wersji są w wątku cs.rin.ru z katalogu. "
                "To crack launchera Rockstar, nie Denuvo."
            )
        elif ev.get("catalog_found"):
            verdict = (
                "W katalogu jest pack, ale bez nazwy wersji. "
                "Nie zgaduję numeru sceny. Otwórz wątek cs.rin.ru z przycisków."
            )
        else:
            verdict = (
                "W katalogu Krakena nie ma packa z numerem wersji. "
                "Szukaj na cs.rin.ru — Kraken nie ściąga warezu z Google/Reddit."
            )
        return {
            "verdict": verdict,
            "denuvo": denuvo_line,
            "latest_build": build_line,
            "pack": pack_line,
            "install": "",
            "from_gemini": False,
            "name": name,
        }
    if intent == "drm":
        return {
            "verdict": denuvo_line,
            "denuvo": denuvo_line,
            "latest_build": build_line,
            "pack": pack_line,
            "install": "",
            "from_gemini": False,
            "name": name,
        }
    steps = _install_steps(ev) if intent == "install" else []
    verdict = denuvo_line if intent == "drm" else " ".join(part for part in (denuvo_line, pack_line) if part)
    if intent == "install":
        verdict = pack_line
    return {
        "verdict": verdict,
        "denuvo": denuvo_line,
        "latest_build": build_line,
        "pack": pack_line,
        "install": " ".join(steps[:4]) if steps else "",
        "from_gemini": False,
        "name": name,
    }


def _link_prose(ev: dict, links: list[dict]) -> dict:
    name = ev.get("name") or ev.get("game_name") or f"App {ev.get('app_id')}"
    rin = next((x for x in links if x.get("kind") in ("cs_rin", "cs_rin_search")), None)
    catalog = bool(ev.get("catalog_found") or ev.get("can_install"))
    if catalog:
        pack_line = (
            "Pack z katalogu Krakena aplikujesz w Game Hub → Crack → Preview → Apply. "
            "Nie wklejam mega/gofile — Kraken ma href w katalogu i sam rozpakowuje."
        )
    else:
        pack_line = (
            "W katalogu nie ma pliku. Otwórz wątek / wyszukiwarkę cs.rin.ru z przycisków poniżej "
            "albo Game Hub → Crack → Search pack (sesja forum w Ustawieniach)."
        )
    if rin:
        pack_line += f" Forum: {rin.get('url')}"
    fname, badges = _pack_meta(ev)
    if fname:
        pack_line = f"{fname}{' (' + ', '.join(badges) + ')' if badges else ''}. " + pack_line
    return {
        "verdict": pack_line,
        "denuvo": _drm_line(ev),
        "latest_build": _build_line(ev),
        "pack": pack_line,
        "install": "",
        "from_gemini": False,
        "name": name,
    }


def _gemini_prose(ev: dict, query: str, links: list[dict], history=None) -> dict | None:
    if not gemini_enabled():
        return None
    slim = {
        "user_question": query,
        "app_id": ev.get("app_id"),
        "name": ev.get("name") or ev.get("game_name"),
        "latest_buildid": ev.get("latest_buildid") or "",
        "installed_buildid": ev.get("installed_buildid") or "",
        "crack_buildid": ev.get("crack_buildid") or "",
        "match_latest": ev.get("match_latest"),
        "pack_build_explicit": ev.get("pack_build_explicit"),
        "catalog_found": ev.get("catalog_found"),
        "can_install": bool((ev.get("fix") or {}).get("href") or ev.get("can_install")),
        "protection": ev.get("protection") or ev.get("drm"),
        "denuvo_removed": ev.get("denuvo_removed"),
        "steam_only": ev.get("steam_only"),
        "needs_crack_file": ev.get("needs_crack_file"),
        "lua": ev.get("lua"),
        "lumacore_installed": ev.get("lumacore_installed"),
        "fingerprint_denuvo": (ev.get("fingerprint") or {}).get("denuvo_present"),
        "launchers": ev.get("launchers") or [],
        "anti_tamper": ev.get("anti_tamper") or [],
        "notes": str(ev.get("notes") or "")[:240],
        "pack_filename": _pack_meta(ev)[0],
        "pack_badges": _pack_meta(ev)[1],
        "plan": ev.get("plan") or [],
        "install_steps": _install_steps(ev),
        "links": links,
        "history": [
            {"role": str(item.get("role") or ""), "text": str(item.get("text") or "")[:240]}
            for item in (history or [])[-6:]
            if isinstance(item, dict)
        ],
    }
    allowed = " ".join(str(x.get("url") or "") for x in links)
    prompt = (
        "Jesteś Asystentem Krakena w czacie. Odpowiedz NA PYTANIE użytkownika, nie wklejaj szablonu.\n"
        "Pisz po polsku TYLKO z JSON evidence. Trzymaj wątek z history.\n"
        "Launcher Rockstar/Ubisoft/EA to NIE Denuvo — LumaCore nie zastępuje cracka launchera.\n"
        "Pytanie o wersję cracka: podaj pack_filename i badges z katalogu. Nie wymyślaj grupy sceny ani numeru exe.\n"
        "Nie wymyślaj mega/gofile/pixeldrain/reddit URL. Nie dodawaj linku spoza links. "
        "Nie zgaduj numeru builda. Pack pasuje do latest tylko gdy match_latest i pack_build_explicit.\n"
        "install wypełnij TYLKO gdy pytają jak zainstalować; inaczej pusty string.\n"
        f"Evidence JSON:\n{slim}\n"
        "Zwróć JSON: verdict, denuvo, latest_build, pack, install (kroki w Krakenie, 3-6 zdań)."
    )
    parsed = generate_json(
        prompt,
        schema_hint='{"verdict":"","denuvo":"","latest_build":"","pack":"","install":""}',
    )
    if not parsed:
        return None
    latest = str(slim.get("latest_buildid") or "")

    def _clean(text):
        out = str(text or "").strip()
        for url in _HTTP_RE.findall(out):
            if url.rstrip(").,") not in allowed:
                out = out.replace(url, "")
        invented = re.findall(r"\b(\d{6,})\b", out)
        known = {latest, str(slim.get("crack_buildid") or ""), str(slim.get("installed_buildid") or "")}
        if any(n not in known for n in invented) and not latest:
            out = re.sub(r"\b\d{6,}\b", "(brak builda ze Steama)", out)
        return out[:800]

    if not str(parsed.get("verdict") or "").strip():
        return None
    return {
        "verdict": _clean(parsed.get("verdict"))[:600],
        "denuvo": _clean(parsed.get("denuvo"))[:400],
        "latest_build": _clean(parsed.get("latest_build"))[:400],
        "pack": _clean(parsed.get("pack"))[:400],
        "install": _clean(parsed.get("install"))[:800],
        "from_gemini": True,
        "name": slim.get("name") or "",
    }


def ask(query: str, steam_path="", progress=None, last_app_id="", history=None) -> dict:
    def _note(msg):
        if callable(progress):
            try:
                progress(msg)
            except Exception:
                pass

    _note("Rozpoznaję tytuł…")
    follow = _looks_like_followup(query)
    resolved = _resolve_title(query, allow_suggest=not follow)
    app_id = resolved.get("app_id") or str(last_app_id or "").strip()
    if not app_id:
        return {
            "ok": False,
            "query": query,
            "message": "Nie rozpoznałem tytułu ani AppID. Wpisz np. RDR2, Hogwarts Legacy albo 1174180.",
        }
    from sff.network.crack_status import build_crack_status

    _note("Zbieram DRM, katalog i Steam…")
    evidence = build_crack_status(
        app_id,
        resolved.get("name") or "",
        steam_path,
        live=False,
        fingerprint=True,
    )
    evidence["name"] = evidence.get("name") or resolved.get("name") or f"App {app_id}"
    links = _forum_links(evidence, evidence["name"])
    intent = _query_intent(query)
    if intent == "links":
        _note("Linki z katalogu i cs.rin.ru…")
        prose = _link_prose(evidence, links)
    elif intent in ("version", "drm"):
        _note("Odpowiedź z katalogu…")
        prose = _fallback_prose(evidence, intent)
    else:
        _note("Gemini pisze odpowiedź z evidence…")
        prose = _gemini_prose(evidence, query, links, history=history) or _fallback_prose(evidence, intent)
    if intent == "install" and not prose.get("install"):
        prose["install"] = " ".join(_install_steps(evidence))
    sources = []
    for item in links:
        sources.append({
            "id": item.get("kind") or "",
            "label": item.get("label") or item.get("kind") or "",
            "url": item.get("url") or "",
        })
    for item in evidence.get("sources") or []:
        if isinstance(item, dict) and item.get("id") not in {s["id"] for s in sources}:
            sources.append({
                "id": item.get("id") or "",
                "label": item.get("label") or item.get("id") or "",
                "url": item.get("url") or "",
            })
    return {
        "ok": True,
        "query": query,
        "app_id": str(app_id),
        "name": evidence.get("name"),
        "latest_buildid": evidence.get("latest_buildid") or "",
        "installed_buildid": evidence.get("installed_buildid") or "",
        "crack_buildid": evidence.get("crack_buildid") or "",
        "protection": evidence.get("protection") or evidence.get("drm") or "",
        "denuvo_removed": bool(evidence.get("denuvo_removed")),
        "steam_only": bool(evidence.get("steam_only")),
        "match_latest": bool(evidence.get("match_latest")),
        "pack_build_explicit": bool(evidence.get("pack_build_explicit")),
        "catalog_found": bool(evidence.get("catalog_found")),
        "can_install": bool(evidence.get("can_install")),
        "steam_notice": next(
            (str(v.get("quote") or "") for v in (evidence.get("protection_votes") or []) if v.get("id") == "steam_api"),
            "",
        ),
        "needs_crack_file": bool(evidence.get("needs_crack_file")),
        "protection_conflict": bool(evidence.get("protection_conflict")),
        "fingerprint": evidence.get("fingerprint") or {},
        "install_steps": _install_steps(evidence) if intent == "install" else [],
        "catalog_filename": _pack_meta(evidence)[0],
        "catalog_badges": _pack_meta(evidence)[1],
        "prose": prose,
        "sources": sources,
        "from_gemini": bool(prose.get("from_gemini")),
        "intent": intent,
        "followup": bool(follow and last_app_id),
    }
