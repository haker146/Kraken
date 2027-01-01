# language: Python, file: cs_rin_crawler.py, runtime: Python 3.10+, target: Windows 10/11
import argparse
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import httpx
except ImportError:
    import requests as httpx

from sff.network.cs_rin import CSRinClient, pick_topic, to_catalog_fix

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("CSRinCrawler")

REMOTE_CRACKFILES_URL = (
    "https://github.com/haker146/Kraken/releases/download/ship-hold/crackfiles.json"
)
REMOTE_CRACKFILES_FALLBACK_URL = (
    "https://raw.githubusercontent.com/haker146/Kraken/Ship-hold/crackfiles.json"
)
COOKIE_DEFAULT_FILE = "cs_rin_cookie.txt"


def load_cookie_from_file(path_str: str = COOKIE_DEFAULT_FILE) -> Optional[str]:
    p = Path(path_str)
    if not p.is_absolute():
        p = Path(__file__).parent / path_str
    if p.is_file():
        try:
            val = p.read_text(encoding="utf-8").strip()
            if val:
                return val
        except Exception:
            pass
    return None


class CrackFilesDB:
    def __init__(self, file_path: Path):
        self.file_path = file_path
        self.entries: List[Dict[str, Any]] = []
        self._load()

    def _load(self):
        if not self.file_path.exists():
            logger.info("%s not found locally. Seeding from Kraken Ship-hold catalog...", self.file_path)
            for url in (REMOTE_CRACKFILES_URL, REMOTE_CRACKFILES_FALLBACK_URL):
                try:
                    try:
                        r = httpx.get(url, timeout=12.0, follow_redirects=True)
                    except TypeError:
                        r = httpx.get(url, timeout=12.0)
                    if r.status_code == 200:
                        raw = r.json()
                        self.entries = raw if isinstance(raw, list) else raw.get("games", [])
                        self.save()
                        logger.info("Successfully seeded %s with %d remote entries.", self.file_path, len(self.entries))
                        return
                except Exception as e:
                    logger.warning("Could not seed from %s: %s", url, e)
            self.entries = []
            return

        try:
            with open(self.file_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, list):
                self.entries = raw
            elif isinstance(raw, dict):
                self.entries = raw.get("games") or raw.get("entries") or []
            else:
                self.entries = []
            logger.info("Loaded %d game record(s) from %s", len(self.entries), self.file_path)
        except Exception as exc:
            logger.error("Failed to parse %s: %s", self.file_path, exc)
            self.entries = []

    def save(self):
        try:
            with open(self.file_path, "w", encoding="utf-8") as f:
                json.dump(self.entries, f, indent=2, ensure_ascii=False)
            logger.info("Saved %d record(s) to %s", len(self.entries), self.file_path)
        except Exception as exc:
            logger.error("Failed to write %s: %s", self.file_path, exc)

    def find_entry(self, name: str, appid: Optional[str] = None) -> Optional[Dict[str, Any]]:
        norm_target = " ".join(name.lower().replace("’", "'").split())
        for e in self.entries:
            e_appid = str(e.get("appid") or "").strip()
            if appid and e_appid and e_appid == str(appid):
                return e
            e_name = " ".join(str(e.get("name", "")).lower().replace("’", "'").split())
            if norm_target and e_name == norm_target:
                return e
        return None

    def upsert_game(
        self,
        name: str,
        appid: str,
        buildid: str,
        source_crack_urls: List[str],
        original_downloads: List[str],
        fixes: List[Dict[str, Any]],
        badge: str = "Crack",
    ):
        entry = self.find_entry(name, appid)
        if not entry:
            entry = {
                "name": name,
                "appid": str(appid) if appid else "",
                "buildid": buildid or "",
                "source_crack": [],
                "original_download": [],
                "fixes": [],
            }
            self.entries.append(entry)

        if appid and not entry.get("appid"):
            entry["appid"] = str(appid)
        if buildid:
            entry["buildid"] = buildid

        sc_set = set(entry.get("source_crack") or [])
        for u in source_crack_urls:
            if u:
                sc_set.add(u)
        entry["source_crack"] = list(sc_set)

        od_set = set(entry.get("original_download") or [])
        for u in original_downloads:
            if u:
                od_set.add(u)
        entry["original_download"] = list(od_set)

        existing_fixes = entry.setdefault("fixes", [])
        for item in fixes:
            href = item.get("href") or ""
            if not href or any(f.get("href") == href for f in existing_fixes):
                continue
            record = to_catalog_fix(name, item)
            if badge and record["badges"] and record["badges"][0] == "Crack" and badge != "Crack":
                record["badges"][0] = badge
            existing_fixes.append(record)


def run_sync(
    query: str,
    appid: str,
    db_file: Path,
    cookie: Optional[str] = None,
    user_agent: Optional[str] = None,
    dry_run: bool = False,
):
    logger.info("Starting cs.rin.ru scan for '%s' (AppID: %s)...", query, appid)
    client = CSRinClient(cookie=cookie, user_agent=user_agent)
    db = CrackFilesDB(db_file)

    topics = client.search_topics(query, app_id=appid)
    if not topics:
        logger.warning("No search matches found on cs.rin.ru for '%s'", query)
        return

    target_topic = pick_topic(topics, query, app_id=appid)
    if not target_topic:
        logger.warning("No usable topic for '%s'", query)
        return

    logger.info("Found topic: '%s' [%s]", target_topic["title"], target_topic["url"])

    result = client.harvest_topic(target_topic.get("topic_id") or "")
    if result.get("error"):
        logger.warning("Harvest failed: %s", result["error"])
        return

    fixes = result.get("fixes") or []
    attachments = result.get("attachments") or []
    sources = [item.get("source_post") for item in fixes + attachments if item.get("source_post")]
    downloads = [item.get("href") for item in attachments if item.get("href")]
    resolved_buildid = result.get("buildid") or ""
    resolved_badge = result.get("group") or "Crack"

    logger.info(
        "Discovered %d fix link(s), %d attachment(s), build ID: '%s' (pages=%s, in-topic hits=%s)",
        len(fixes),
        len(attachments),
        resolved_buildid or "N/A",
        result.get("pages_scanned"),
        result.get("search_hits"),
    )

    if not fixes and not downloads:
        logger.warning("No crack-only links or attachments found in parsed posts.")
        return

    if dry_run:
        logger.info("[Dry Run] Would update %s:", db_file)
        logger.info("  Name: %s", query)
        logger.info("  AppID: %s", appid)
        logger.info("  BuildID: %s", resolved_buildid or "(unknown — post had no build/version)")
        logger.info("  Version: %s", result.get("version") or "(unknown)")
        logger.info("  Fixes: %s", [f.get("href") for f in fixes[:5]])
        logger.info("  Original Downloads: %s", downloads[:5])
        logger.info("  Source Threads: %s", sources[:5])
        return

    db.upsert_game(
        name=query,
        appid=appid,
        buildid=resolved_buildid,
        source_crack_urls=sources,
        original_downloads=downloads,
        fixes=fixes,
        badge=resolved_badge,
    )
    db.save()


def main():
    parser = argparse.ArgumentParser(
        description="External cs.rin.ru Scanner & Synchronizer for Kraken (crackfiles.json)"
    )
    parser.add_argument("--query", "-q", help="Game title or search keyword")
    parser.add_argument("--appid", "-a", help="Steam App ID for the game")
    parser.add_argument("--file", "-f", help="Target crackfiles.json path", default="crackfiles.json")
    parser.add_argument("--cookie", "-c", help="cs.rin.ru session cookie (phpbb3_* or Cookie header)", default=None)
    parser.add_argument("--cookie-file", help="Path to text file containing cookie", default=COOKIE_DEFAULT_FILE)
    parser.add_argument("--user-agent", "-u", help="Browser User-Agent", default=None)
    parser.add_argument("--batch-all", action="store_true", help="Scan cs.rin.ru for all entries in crackfiles.json")
    parser.add_argument("--dry-run", action="store_true", help="Print links without writing to disk")

    args = parser.parse_args()

    cookie = (
        args.cookie
        or os.environ.get("CSRIN_COOKIE")
        or load_cookie_from_file(args.cookie_file)
    )
    target_file = Path(args.file).resolve()

    if args.batch_all:
        db = CrackFilesDB(target_file)
        if not db.entries:
            logger.error("No entries available in %s to scan.", target_file)
            sys.exit(1)

        logger.info("Running batch scan on %d entries from %s...", len(db.entries), target_file)
        for item in db.entries:
            name = item.get("name")
            appid = item.get("appid", "")
            if not name:
                continue
            run_sync(name, appid, target_file, cookie=cookie, user_agent=args.user_agent, dry_run=args.dry_run)
            time.sleep(2.0)
        return

    query = args.query
    appid = args.appid

    if not query:
        query = input("Enter game title: ").strip()
    if not appid:
        appid = input("Enter Steam AppID: ").strip()

    if not query or not appid:
        logger.error("Both game title and AppID are required.")
        sys.exit(1)

    run_sync(query, appid, target_file, cookie=cookie, user_agent=args.user_agent, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
