# language: Python, file: cs_rin.py, runtime: Python 3.10+, target: Windows 10/11
"""cs.rin.ru topic harvest: latest pages + in-topic search, crack-only classify."""
from __future__ import annotations

import logging
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
from urllib.parse import parse_qs, urlencode, urljoin, urlparse, urlunparse

try:
    import httpx
except ImportError:
    import requests as httpx  # type: ignore

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None

logger = logging.getLogger("CSRin")

CS_RIN_BASE = "https://cs.rin.ru/forum/"
SEARCH_URL = "https://cs.rin.ru/forum/search.php"
TOPIC_URL = "https://cs.rin.ru/forum/viewtopic.php"

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/155.0.0.0 Safari/537.36"
)

REQUEST_GAP = 0.85
MAX_SEARCH_POSTS = 12
MAX_SEARCH_PAGE_FETCHES = 8
IN_TOPIC_KEYWORDS = (
    "crackfix goldberg steam_api steam_api64 hotfix creamapi steamless"
)

ATTACHMENT_PATTERN = re.compile(
    r"https?://(?:www\.)?cs\.rin\.ru/forum/download/file\.php\?id=\d+", re.I
)
NAMED_POST_ANCHOR = re.compile(r"^p\d+$")
FLOOD_RE = re.compile(r"flood control|exceeded the (?:maximum|number)|too many searches", re.I)
SECURITY_TOKEN_RE = re.compile(r'document\.cookie\s*=\s*"securitytoken=([^";]+)')
SECURITY_EXP_RE = re.compile(r'document\.cookie\s*=\s*"securitytoken_expiration=([^";]+)')
SKIP_STORED_COOKIES = {"securitytoken", "securitytoken_expiration"}

HOSTING_PATTERNS = [
    re.compile(r"https?://(?:www\.)?pixeldrain\.com/u/[a-zA-Z0-9]+", re.I),
    re.compile(r"https?://(?:www\.)?gofile\.io/d/[a-zA-Z0-9]+", re.I),
    re.compile(r"https?://(?:www\.)?1fichier\.com/\?[a-zA-Z0-9]+", re.I),
    re.compile(r"https?://(?:www\.)?mega\.nz/(?:file|folder)/[a-zA-Z0-9#_-]+", re.I),
    re.compile(r"https?://(?:www\.)?mediafire\.com/(?:file|download)/[a-zA-Z0-9_-]+", re.I),
    re.compile(r"https?://drive\.google\.com/file/d/[a-zA-Z0-9_-]+", re.I),
    re.compile(r"https?://(?:www\.)?qiwi\.gg/file/[a-zA-Z0-9_-]+", re.I),
    re.compile(r"https?://(?:www\.)?krakenfiles\.com/view/[a-zA-Z0-9_-]+/file\.html", re.I),
    re.compile(r"https?://(?:www\.)?multiup\.(?:org|io)/[a-zA-Z0-9_-]+", re.I),
    re.compile(r"https?://(?:www\.)?buzzheavier\.com/f/[a-zA-Z0-9_-]+", re.I),
    re.compile(r"https?://(?:www\.)?rapidgator\.net/file/[a-zA-Z0-9_-]+", re.I),
    re.compile(r"https?://(?:www\.)?ddownload\.com/[a-zA-Z0-9_-]+", re.I),
    re.compile(r"https?://(?:www\.)?byxatab\.com/[^\s\"'>]+", re.I),
]

# No generic "standalone" — that word is used for both CSF and standalone cracks.
FULL_GAME_REJECT_RE = re.compile(
    r"\b(clean\s*steam\s*files|\bfull\s*game\b|repack|pre-?installed|"
    r"direct\s*play|cue/?bin|\.iso\b|part0*1\.rar|\d{2,4}\s*GB)\b",
    re.I,
)
TARGET_ASSET_RE = re.compile(
    r"\b(crack\s*only|crackfix|fix\s*only|emu(?:lator)?\s*only|steamless|"
    r"update\s*only|delta\s*patch|standalone\s*crack|goldberg|online-?fix|"
    r"steam_api(?:64)?|creamapi|hotfix)\b",
    re.I,
)
SPLIT_ARCHIVE_RE = re.compile(
    r"\b(?:part0*\d+\.(?:rar|zip|7z)|(?:rar|zip|7z)\.0*\d{2,}|[.]r\d{2})\b",
    re.I,
)
IMAGE_OR_TEXT_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".txt", ".nfo", ".md"}
CRACK_FILE_EXT = {".dll", ".zip", ".rar", ".7z", ".ini"}
FILENAME_IN_TEXT = re.compile(
    r"([^\s\\/\"']+\.(?:dll|zip|rar|7z|ini|exe|png|jpg|jpeg|gif|txt|nfo))",
    re.I,
)
BUILD_REGEX = re.compile(
    r"\b(?:build(?:\s*id)?|buildid)[:\s#_-]*(\d{5,9})\b",
    re.I,
)
VERSION_REGEX = re.compile(
    r"\b(?:v|ver\.?|version)[:\s]*(\d+\.\d+(?:\.\d+)*(?:[a-z]|hf\d*)?)\b",
    re.I,
)
FN_BUILD_RE = re.compile(r"(?:build|buildid)[_-]?(\d{5,9})", re.I)
BARE_BUILD_RE = re.compile(r"\b(\d{7,9})\b")
QUOTE_CLASS_RE = re.compile(r"(?:^|\s)(?:quote|quotecontent|quotetitle)(?:\s|$)", re.I)

SCENE_GROUPS = [
    "EMPRESS", "RUNE", "TENOKE", "FLT", "CODEX", "CPY", "SKIDROW",
    "RELOADED", "Goldberg", "Online-Fix", "Razor1911", "Chrone", "DODI", "FitGirl",
]


@dataclass
class Link:
    href: str
    text: str
    block_text: str
    quoted: bool
    kind: str
    sibling_hrefs: List[str] = field(default_factory=list)


@dataclass
class Post:
    post_id: str
    post_url: str
    content: str
    is_op: bool
    links: List[Link] = field(default_factory=list)


def _parse_cookie_header(raw: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for part in (raw or "").split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        key, value = part.split("=", 1)
        key, value = key.strip(), value.strip()
        if not key or not value or key.lower() in SKIP_STORED_COOKIES:
            continue
        out[key] = value
    return out


def _securitycheck_url(url: str) -> str:
    parsed = urlparse(url)
    path = parsed.path or "/"
    if path.startswith("/securitycheck"):
        return url
    rebuilt = f"{parsed.scheme}://{parsed.netloc}/securitycheck{path}"
    if parsed.query:
        rebuilt += "?" + parsed.query
    return rebuilt


def _is_security_check_page(status: int, html: str) -> bool:
    if status != 401 or not html:
        return False
    return "Security check" in html or "securitytoken=" in html


def _canonical_href(url: str) -> str:
    parsed = urlparse((url or "").strip())
    if not parsed.scheme:
        return url
    qs = parse_qs(parsed.query, keep_blank_values=True)
    qs.pop("sid", None)
    query = urlencode(qs, doseq=True)
    fragment = parsed.fragment if "mega.nz" in (parsed.netloc or "").lower() else ""
    return urlunparse(parsed._replace(query=query, fragment=fragment))


def _is_hoster(url: str) -> bool:
    return any(pat.search(url) for pat in HOSTING_PATTERNS)


def _link_kind(url: str) -> str:
    if ATTACHMENT_PATTERN.search(url):
        return "attachment"
    if _is_hoster(url):
        return "hoster"
    return "other"


def _filename_hint(href: str, text: str) -> str:
    blob = f"{text or ''} {href or ''}"
    match = FILENAME_IN_TEXT.search(blob)
    if match:
        return match.group(1)
    path_name = Path(urlparse(href).path).name
    return path_name if "." in path_name else (text or "").strip()


def _ext_of(name: str) -> str:
    return Path(name or "").suffix.lower()


def _is_quoted(tag) -> bool:
    for parent in tag.parents:
        name = getattr(parent, "name", "") or ""
        if name in ("blockquote", "cite"):
            return True
        classes = " ".join(parent.get("class") or [])
        if QUOTE_CLASS_RE.search(classes) and name in ("td", "div", "table"):
            return True
        if name == "div" and "postbody" in classes.lower():
            return False
        if name in ("body", "html"):
            return False
    return False


def _context_parent(anchor):
    for parent in anchor.parents:
        name = getattr(parent, "name", "") or ""
        classes = " ".join(parent.get("class") or []).lower()
        if name in ("blockquote", "li", "p", "tr"):
            return parent
        if name == "div" and "postbody" in classes:
            return None
        if name in ("body", "html"):
            return None
    return None


def _same_host_dump(urls: Sequence[str]) -> bool:
    per_host: Dict[str, Set[str]] = defaultdict(set)
    for raw in urls:
        if not _is_hoster(raw):
            continue
        parsed = urlparse(raw)
        host = (parsed.netloc or "").lower().removeprefix("www.")
        per_host[host].add(parsed.path.rstrip("/"))
    return any(len(paths) >= 4 for paths in per_host.values())


def _extract_build_version(text: str, filename: str = "", *, allow_bare: bool = False) -> Tuple[str, str]:
    blob = " ".join(part for part in (filename, text) if part)
    build = ""
    version = ""
    b_match = BUILD_REGEX.search(blob) or FN_BUILD_RE.search(blob)
    if b_match:
        build = b_match.group(1)
    v_match = VERSION_REGEX.search(blob)
    if v_match:
        version = v_match.group(1)
    if not build and allow_bare:
        candidates = BARE_BUILD_RE.findall(text or "")
        uniq = list(dict.fromkeys(candidates))
        if len(uniq) == 1:
            build = uniq[0]
    return build, version


def _scene_group(text: str) -> str:
    for grp in SCENE_GROUPS:
        if re.search(rf"\b{re.escape(grp)}\b", text or "", re.I):
            return grp
    return "Crack"


def classify_link(link: Link, post: Post) -> Optional[Dict[str, Any]]:
    """Keep standalone crack/update assets; drop CSF dumps and quoted mirrors."""
    if link.kind not in ("attachment", "hoster"):
        return None
    if link.quoted:
        return None

    href = _canonical_href(link.href)
    filename = _filename_hint(href, link.text)
    ext = _ext_of(filename)
    block = link.block_text or ""
    has_target = bool(TARGET_ASSET_RE.search(link.text) or TARGET_ASSET_RE.search(block))
    has_reject = bool(FULL_GAME_REJECT_RE.search(block))
    is_split = bool(SPLIT_ARCHIVE_RE.search(block) or SPLIT_ARCHIVE_RE.search(filename))
    hoster_dump = _same_host_dump(link.sibling_hrefs or [href])

    if is_split or hoster_dump:
        return None

    if link.kind == "attachment":
        if ext in IMAGE_OR_TEXT_EXT:
            return None
        return _asset_dict(href, filename, post, link, kind="attachment", has_target=has_target)

    if post.is_op and not has_target:
        return None
    if has_reject and not has_target:
        return None
    if has_target:
        return _asset_dict(href, filename, post, link, kind="hoster", has_target=True)

    hoster_count = sum(1 for item in post.links if item.kind == "hoster" and not item.quoted)
    if not post.is_op and hoster_count <= 4 and not has_reject:
        return _asset_dict(href, filename, post, link, kind="hoster", has_target=False)
    return None


def _asset_dict(
    href: str,
    filename: str,
    post: Post,
    link: Link,
    *,
    kind: str,
    has_target: bool,
) -> Dict[str, Any]:
    allow_bare = has_target or kind == "attachment"
    buildid, version = _extract_build_version(link.block_text, filename, allow_bare=allow_bare)
    if not buildid and not version:
        buildid, version = _extract_build_version(post.content, filename, allow_bare=False)
    badge = _scene_group(" ".join((link.text, link.block_text, post.content)))
    return {
        "href": href,
        "source_post": post.post_url,
        "filename": filename or Path(urlparse(href).path).name or href,
        "badge": badge,
        "buildid": buildid,
        "version": version,
        "kind": kind,
        "post_id": post.post_id,
    }


def pick_topic(
    topics: Sequence[Dict[str, str]],
    query: str = "",
    app_id: str = "",
) -> Optional[Dict[str, str]]:
    """Pick a topic by appid in the title, then by name. Never the first random hit."""
    if not topics:
        return None
    aid = str(app_id or "").strip()
    q_clean = (query or "").lower()
    scored: List[Tuple[int, Dict[str, str]]] = []
    for topic in topics:
        title = str(topic.get("title") or "").lower()
        if "unreleased" in title or "alpha" in title:
            continue
        score = 0
        if aid and aid in title:
            score += 100
        if q_clean and q_clean in title:
            score += 40
        elif q_clean:
            words = [w for w in q_clean.split() if len(w) > 2]
            score += 8 * sum(1 for w in words if w in title)
        if score:
            scored.append((score, dict(topic)))
    scored.sort(key=lambda item: -item[0])
    if scored:
        return scored[0][1]
    if aid:
        for topic in topics:
            title = str(topic.get("title") or "").lower()
            if "unreleased" in title or "alpha" in title:
                continue
            return dict(topic)
    return None


def _parse_search_topics(html: str) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    seen: Set[str] = set()
    if BeautifulSoup:
        soup = BeautifulSoup(html, "html.parser")
        for a_tag in soup.select("a.topictitle, dt a"):
            href = a_tag.get("href", "")
            title = a_tag.get_text(strip=True)
            if "viewtopic.php" not in href or not title:
                continue
            clean_url = urljoin(CS_RIN_BASE, href)
            topic_id = _extract_topic_id(clean_url)
            key = topic_id or clean_url
            if key in seen:
                continue
            seen.add(key)
            results.append({"title": title, "url": clean_url, "topic_id": topic_id})
        return results

    for match in re.finditer(
        r'<a[^>]+href="([^"]*viewtopic\.php[^"]*)"[^>]*class="topictitle"[^>]*>(.*?)</a>',
        html,
        re.I | re.S,
    ):
        href, title = match.groups()
        clean_url = urljoin(CS_RIN_BASE, href)
        topic_id = _extract_topic_id(clean_url)
        key = topic_id or clean_url
        if key in seen:
            continue
        seen.add(key)
        results.append({
            "title": re.sub(r"<[^>]+>", "", title).strip(),
            "url": clean_url,
            "topic_id": topic_id,
        })
    return results


def _extract_topic_id(url: str) -> str:
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    return (params.get("t") or [""])[0]


def _max_start(html: str) -> int:
    max_start = 0
    for match in re.finditer(r"start=(\d+)", html):
        val = int(match.group(1))
        if val > max_start:
            max_start = val
    return max_start


def _post_url(post_id: str) -> str:
    if not post_id:
        return ""
    return f"https://cs.rin.ru/forum/viewtopic.php?p={post_id}#p{post_id}"


def _links_from_container(container, base: str) -> List[Link]:
    links: List[Link] = []
    for a in container.select("a"):
        href = a.get("href") or ""
        if not href:
            continue
        abs_url = _canonical_href(urljoin(base, href))
        kind = _link_kind(abs_url)
        if kind == "other":
            continue
        parent = _context_parent(a)
        text = a.get_text(" ", strip=True)
        block = (parent.get_text(" ", strip=True) if parent else text)[:800]
        siblings = []
        if parent:
            siblings = [
                _canonical_href(urljoin(base, sa.get("href", "")))
                for sa in parent.select("a[href]")
                if sa.get("href")
            ]
        links.append(Link(
            href=abs_url,
            text=text,
            block_text=block,
            quoted=_is_quoted(a),
            kind=kind,
            sibling_hrefs=siblings,
        ))
    return links


def _parse_topic_page(html: str, *, start: int) -> Tuple[List[Post], int]:
    max_start = _max_start(html)
    posts: List[Post] = []
    if BeautifulSoup:
        soup = BeautifulSoup(html, "html.parser")
        anchors = soup.find_all("a", attrs={"name": NAMED_POST_ANCHOR})
        for index, anchor in enumerate(anchors):
            post_id = str(anchor.get("name", ""))[1:]
            table = anchor.find_parent("table", class_="tablebg")
            if not table:
                continue
            postbody = table.select_one("div.postbody")
            content_root = postbody or table
            content = content_root.get_text(" ", strip=True)
            posts.append(Post(
                post_id=post_id,
                post_url=_post_url(post_id),
                content=content,
                is_op=(start == 0 and index == 0),
                links=_links_from_container(table, CS_RIN_BASE),
            ))
        if posts:
            return posts, max_start
        for index, p_div in enumerate(soup.select("div.post, div.postbody")):
            content = p_div.get_text(" ", strip=True)
            posts.append(Post(
                post_id="",
                post_url="",
                content=content,
                is_op=(start == 0 and index == 0),
                links=_links_from_container(p_div, CS_RIN_BASE),
            ))
        return posts, max_start

    for index, match in enumerate(re.finditer(
        r'<a[^>]+name="p(\d+)"[^>]*>.*?<div class="postbody"[^>]*>(.*?)</div>',
        html,
        re.I | re.S,
    )):
        post_id, body = match.group(1), match.group(2)
        text = re.sub(r"<[^>]+>", " ", body)
        raw_links = re.findall(r'href="([^"]+)"', body, re.I)
        links = []
        for href in raw_links:
            abs_url = _canonical_href(urljoin(CS_RIN_BASE, href))
            kind = _link_kind(abs_url)
            if kind == "other":
                continue
            links.append(Link(
                href=abs_url,
                text="",
                block_text=text[:800],
                quoted=False,
                kind=kind,
                sibling_hrefs=[_canonical_href(urljoin(CS_RIN_BASE, h)) for h in raw_links],
            ))
        posts.append(Post(
            post_id=post_id,
            post_url=_post_url(post_id),
            content=re.sub(r"\s+", " ", text).strip(),
            is_op=(start == 0 and index == 0),
            links=links,
        ))
    return posts, max_start


def _parse_search_post_ids(html: str) -> List[str]:
    ids: List[str] = []
    seen: Set[str] = set()
    for match in re.finditer(r"viewtopic\.php\?[^\"'#]*p=(\d+)", html, re.I):
        post_id = match.group(1)
        if post_id in seen:
            continue
        seen.add(post_id)
        ids.append(post_id)
    return ids


def classify_post(post: Post) -> List[Dict[str, Any]]:
    kept: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for link in post.links:
        asset = classify_link(link, post)
        if not asset:
            continue
        href = asset["href"]
        if href in seen:
            continue
        seen.add(href)
        kept.append(asset)
    return kept


def _newest_meta(assets: Sequence[Dict[str, Any]]) -> Tuple[str, str, str]:
    def _rank_key(item: Dict[str, Any]) -> Tuple[int, int, int]:
        kind_bonus = 1 if item.get("kind") == "attachment" else 0
        try:
            build_n = int(str(item.get("buildid") or "0"))
        except ValueError:
            build_n = 0
        try:
            post_n = int(str(item.get("post_id") or "0"))
        except ValueError:
            post_n = 0
        return (build_n, kind_bonus, post_n)

    ranked = sorted(assets, key=_rank_key, reverse=True)
    buildid = next((item.get("buildid") for item in ranked if item.get("buildid")), "")
    version = next((item.get("version") for item in ranked if item.get("version")), "")
    group = next((item.get("badge") for item in ranked if item.get("badge") and item.get("badge") != "Crack"), "Crack")
    return str(buildid or ""), str(version or ""), str(group or "Crack")


def harvest_to_result(
    assets: Sequence[Dict[str, Any]],
    *,
    pages_scanned: int = 0,
    search_hits: int = 0,
    posts_scanned: int = 0,
) -> Dict[str, Any]:
    fixes = []
    attachments = []
    seen_fix: Set[str] = set()
    seen_att: Set[str] = set()
    for item in assets:
        href = item.get("href") or ""
        if not href:
            continue
        kind = item.get("kind")
        record = dict(item)
        if kind == "attachment":
            if href not in seen_att:
                attachments.append(record)
                seen_att.add(href)
            # Forum attachments are the highest-confidence small payloads.
            if _ext_of(item.get("filename") or "") in CRACK_FILE_EXT or not _ext_of(item.get("filename") or ""):
                if href not in seen_fix:
                    fixes.append(record)
                    seen_fix.add(href)
            continue
        if href not in seen_fix:
            fixes.append(record)
            seen_fix.add(href)

    buildid, version, group = _newest_meta(assets)
    fixes.sort(key=lambda item: (
        0 if item.get("kind") == "attachment" else 1,
        -_item_build_num(item),
        -_item_post_num(item),
    ))
    return {
        "buildid": buildid,
        "version": version,
        "group": group,
        "fixes": fixes,
        "attachments": attachments,
        "pages_scanned": pages_scanned,
        "search_hits": search_hits,
        "posts_scanned": posts_scanned,
    }


def _item_build_num(item: Dict[str, Any]) -> int:
    try:
        return int(str(item.get("buildid") or "0"))
    except ValueError:
        return 0


def _item_post_num(item: Dict[str, Any]) -> int:
    try:
        return int(str(item.get("post_id") or "0"))
    except ValueError:
        return 0


def choose_crack_fix(
    fixes: Sequence[Dict[str, Any]],
    *,
    installed_build: str = "",
    latest_build: str = "",
) -> Optional[Dict[str, Any]]:
    """Prefer a crack for the installed Steam build, then latest, then newest listed."""
    usable = [item for item in (fixes or []) if str((item or {}).get("href") or "").strip()]
    if not usable:
        return None

    def _match(want: str) -> Optional[Dict[str, Any]]:
        target = str(want or "").strip()
        if not target:
            return None
        hits = [item for item in usable if str(item.get("buildid") or "").strip() == target]
        if not hits:
            return None
        return sorted(hits, key=_item_post_num, reverse=True)[0]

    return (
        _match(installed_build)
        or _match(latest_build)
        or sorted(usable, key=lambda item: (_item_build_num(item), _item_post_num(item)), reverse=True)[0]
    )


def to_catalog_fix(game_name: str, item: Dict[str, Any]) -> Dict[str, Any]:
    badge = str(item.get("badge") or "Crack")
    badges = [badge]
    buildid = str(item.get("buildid") or "").strip()
    version = str(item.get("version") or "").strip()
    if buildid:
        badges.append(f"build {buildid}")
    if version:
        badges.append(f"v{version}")
    filename = str(item.get("filename") or "").strip()
    if not filename or filename.startswith("http"):
        bits = [re.sub(r"\s+", "_", game_name or "game")]
        if buildid:
            bits.append(buildid)
        bits.append(badge)
        filename = "_".join(bits) + ".zip"
    record = {
        "href": item.get("href") or "",
        "filename": filename,
        "size": str(item.get("size") or ""),
        "badges": badges,
    }
    if buildid:
        record["buildid"] = buildid
    if version:
        record["version"] = version
    if item.get("kind"):
        record["kind"] = item.get("kind")
    if item.get("source_post"):
        record["source_url"] = item.get("source_post")
    mirrors = [str(m) for m in (item.get("mirrors") or []) if m]
    if mirrors:
        record["mirrors"] = mirrors
    return record


class CSRinClient:
    def __init__(self, cookie: Optional[str] = None, user_agent: Optional[str] = None):
        self.headers = {
            "User-Agent": user_agent or DEFAULT_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": CS_RIN_BASE,
        }
        self.cookie_pairs = _parse_cookie_header(cookie or "")
        self.last_error = ""
        self._httpx_client = None
        self._requests_session = None

    def close(self):
        if self._httpx_client is not None:
            try:
                self._httpx_client.close()
            except Exception:
                pass
            self._httpx_client = None
        if self._requests_session is not None:
            try:
                self._requests_session.close()
            except Exception:
                pass
            self._requests_session = None

    def _apply_forum_cookies(self, jar) -> None:
        for key, value in self.cookie_pairs.items():
            applied = False
            for path in ("/forum", "/"):
                try:
                    jar.set(key, value, domain="cs.rin.ru", path=path)
                    applied = True
                except TypeError:
                    continue
            if not applied:
                try:
                    jar.set(key, value)
                except Exception:
                    pass

    def _set_security_cookies(self, jar, token: str, expiration: str) -> None:
        for key, value in (
            ("securitytoken", token),
            ("securitytoken_expiration", expiration),
        ):
            try:
                jar.set(key, value, domain="cs.rin.ru", path="/")
            except TypeError:
                jar.set(key, value)

    def _httpx(self):
        if self._httpx_client is None:
            self._httpx_client = httpx.Client(
                headers=self.headers,
                timeout=20.0,
                follow_redirects=True,
            )
            self._apply_forum_cookies(self._httpx_client.cookies)
        return self._httpx_client

    def _requests(self):
        if self._requests_session is None:
            self._requests_session = httpx.Session()
            self._requests_session.headers.update(self.headers)
            self._apply_forum_cookies(self._requests_session.cookies)
        return self._requests_session

    def _after_security_check(self, resp, jar, send):
        if resp is None:
            return None
        if _is_security_check_page(resp.status_code, resp.text):
            token = SECURITY_TOKEN_RE.search(resp.text or "")
            expiration = SECURITY_EXP_RE.search(resp.text or "")
            if not token or not expiration:
                self.last_error = "security-check"
                return None
            self._set_security_cookies(jar, token.group(1), expiration.group(1))
            check_url = _securitycheck_url(str(resp.url))
            logger.debug("Passing cs.rin.ru securitycheck via %s", check_url)
            resp = send(check_url)
        if resp is not None and resp.status_code == 200:
            return resp
        if resp is not None and _is_security_check_page(resp.status_code, resp.text):
            self.last_error = "security-check"
        elif resp is not None:
            logger.warning("GET returned status %d", resp.status_code)
        return None

    def get(self, url: str, params: Optional[Dict[str, Any]] = None) -> Optional[str]:
        self.last_error = ""
        try:
            if hasattr(httpx, "Client"):
                client = self._httpx()
                resp = self._after_security_check(
                    client.get(url, params=params),
                    client.cookies,
                    lambda target: client.get(target),
                )
            else:
                session = self._requests()
                resp = self._after_security_check(
                    session.get(url, params=params, timeout=20),
                    session.cookies,
                    lambda target: session.get(target, timeout=20),
                )
            return resp.text if resp is not None else None
        except Exception as exc:
            logger.error("Request failed for %s: %s", url, exc)
            self.last_error = "request-failed"
            return None

    def session_status(self) -> Dict[str, Any]:
        html = self.get(CS_RIN_BASE)
        if not html:
            code = self.last_error or "unreachable"
            return {
                "ok": False,
                "code": code,
                "msg": "cs.rin.ru did not respond. Check the network or cookie.",
            }
        if FLOOD_RE.search(html):
            return {
                "ok": False,
                "code": "flood",
                "msg": "cs.rin.ru flood control — wait and retry (~0.5–1 req/s).",
            }
        low = html.lower()
        logged = (
            "mode=logout" in low
            or "logout" in low
            or "wyloguj" in low
            or "log out" in low
        )
        guest = ("mode=login" in low or "mode=register" in low) and not logged
        if not self.cookie_pairs:
            return {
                "ok": False,
                "code": "no_cookie",
                "msg": "Brak ciasteczka cs.rin.ru. Zaloguj się w Chrome i pobierz sesję w Ustawieniach.",
            }
        if guest or not logged:
            has_k = any(k.lower().endswith("_k") for k in self.cookie_pairs)
            if not has_k:
                return {
                    "ok": False,
                    "code": "no_autologin",
                    "msg": (
                        "cs.rin.ru widzi Cię jako gościa — w ciasteczku nie ma „remember me” (k). "
                        "Zaloguj się na forum, zaznacz Log me on automatically, potem Ustawienia → Pobierz ciasteczka."
                    ),
                }
            return {
                "ok": False,
                "code": "expired",
                "msg": (
                    "cs.rin.ru odrzuciło sesję. Zaloguj się ponownie w Chrome "
                    "(Log me on automatically) i pobierz ciasteczka w Ustawieniach."
                ),
            }
        return {"ok": True, "code": "ok", "msg": "Zalogowany na cs.rin.ru"}

    def _search_once(self, keywords: str, *, title_only: bool) -> List[Dict[str, str]]:
        params = {
            "keywords": keywords,
            "fid[]": "10",
            "sf": "titleonly" if title_only else "all",
            "sr": "topics",
        }
        html = self.get(SEARCH_URL, params=params)
        if not html:
            return []
        if FLOOD_RE.search(html):
            self.last_error = "flood"
            logger.warning("cs.rin.ru search hit flood control for %r", keywords)
            return []
        return _parse_search_topics(html)

    def search_topics(self, query: str, app_id: str = "") -> List[Dict[str, str]]:
        aid = str(app_id or "").strip()
        found: List[Dict[str, str]] = []
        if aid.isdigit():
            found = self._search_once(aid, title_only=True)
            if not found and self.last_error != "flood":
                time.sleep(REQUEST_GAP)
                found = self._search_once(aid, title_only=False)
        if not found and query and self.last_error != "flood":
            if aid:
                time.sleep(REQUEST_GAP)
            found = self._search_once(query, title_only=True)
            if not found and self.last_error != "flood":
                time.sleep(REQUEST_GAP)
                found = self._search_once(query, title_only=False)
        return found

    def harvest_topic_url(self, topic_url: str, build_hint: str = "") -> Dict[str, Any]:
        topic_id = _extract_topic_id(topic_url)
        if not topic_id:
            return {"error": "Invalid topic ID"}
        return self.harvest_topic(topic_id, build_hint=build_hint)

    def harvest_topic(self, topic_id: str, build_hint: str = "") -> Dict[str, Any]:
        if not topic_id:
            return {"error": "Invalid topic ID"}

        first_html = self.get(f"{TOPIC_URL}?t={topic_id}&start=0")
        if not first_html:
            return {"error": "Could not read topic page"}

        page_starts = [0]
        max_start = _max_start(first_html)
        if max_start > 0:
            page_starts.append(max_start)
            if max_start >= 30:
                page_starts.append(max_start - 15)

        posts_by_id: Dict[str, Post] = {}
        anonymous_posts: List[Post] = []
        pages_scanned = 0

        for start in dict.fromkeys(page_starts):
            if start == 0:
                html = first_html
            else:
                time.sleep(REQUEST_GAP)
                html = self.get(f"{TOPIC_URL}?t={topic_id}&start={start}")
            if not html:
                continue
            pages_scanned += 1
            page_posts, _ = _parse_topic_page(html, start=start)
            for post in page_posts:
                if post.post_id:
                    posts_by_id[post.post_id] = post
                else:
                    anonymous_posts.append(post)

        search_posts, search_hits, search_fetches = self._search_in_topic_posts(
            topic_id, already=set(posts_by_id), build_hint=build_hint,
        )
        pages_scanned += search_fetches
        for post in search_posts:
            if post.post_id and post.post_id not in posts_by_id:
                posts_by_id[post.post_id] = post

        all_posts: List[Post] = list(posts_by_id.values()) + anonymous_posts
        assets: List[Dict[str, Any]] = []
        for post in all_posts:
            assets.extend(classify_post(post))

        result = harvest_to_result(
            assets,
            pages_scanned=pages_scanned,
            search_hits=search_hits,
            posts_scanned=len(all_posts),
        )
        logger.info(
            "Topic %s: %d page(s), %d post(s), %d in-topic hit(s), %d fix(es), %d attachment(s)",
            topic_id,
            pages_scanned,
            len(all_posts),
            search_hits,
            len(result["fixes"]),
            len(result["attachments"]),
        )
        return result

    def _search_in_topic_posts(
        self, topic_id: str, already: Set[str], build_hint: str = "",
    ) -> Tuple[List[Post], int, int]:
        """phpBB 'search this topic' — newest matching posts, including middle pages."""
        keywords = IN_TOPIC_KEYWORDS
        hint = str(build_hint or "").strip()
        if hint:
            keywords = f"{keywords} build {hint} {hint}"
        params = {
            "t": topic_id,
            "keywords": keywords,
            "terms": "any",
            "sf": "msgonly",
            "sr": "posts",
            "sk": "t",
            "sd": "d",
        }
        time.sleep(REQUEST_GAP)
        html = self.get(SEARCH_URL, params=params)
        if not html:
            return [], 0, 0
        if FLOOD_RE.search(html):
            logger.warning("cs.rin.ru in-topic search hit flood control for topic %s", topic_id)
            return [], 0, 0

        post_ids = _parse_search_post_ids(html)[:MAX_SEARCH_POSTS]
        wanted = {pid for pid in post_ids if pid not in already}
        if not wanted:
            return [], len(post_ids), 0

        found: Dict[str, Post] = {}
        fetches = 0
        for post_id in post_ids:
            if post_id not in wanted or post_id in found:
                continue
            if fetches >= MAX_SEARCH_PAGE_FETCHES:
                break
            time.sleep(REQUEST_GAP)
            page_html = self.get(f"{TOPIC_URL}?p={post_id}")
            fetches += 1
            if not page_html:
                continue
            # start!=0 so a search hit is never treated as the OP CSF dump.
            page_posts, _ = _parse_topic_page(page_html, start=15)
            for post in page_posts:
                if post.post_id in wanted and post.post_id not in already:
                    found[post.post_id] = post
        return list(found.values()), len(post_ids), fetches
