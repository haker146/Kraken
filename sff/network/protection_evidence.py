"""Merge protection sources into votes. Fingerprint wins; AI never gets a veto."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sff.network.protection_taxonomy import (
    clean_protection_text,
    format_labels,
    human_label,
    labels_conflict,
    labels_from_text,
)

logger = logging.getLogger(__name__)

WEIGHTS = {
    "local_pe": 90,
    "pcgamingwiki": 70,
    "steam_api": 70,
    "override": 55,
    "catalog": 50,
    "isitcracked": 40,
    "ai": 10,
}

CONFLICT_GAP = 25
ANTI_TAMPER = frozenset({
    "denuvo", "denuvo_removed", "arxan", "vmprotect", "themida", "steamstub", "drm_free",
})


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _vote(source: str, labels: list[str], quote: str = "", as_of: str = "", extra: dict | None = None) -> dict | None:
    clean = [x for x in labels if x]
    if not clean:
        return None
    rec = {
        "id": source,
        "weight": int(WEIGHTS.get(source, 10)),
        "labels": clean,
        "quote": str(quote or "")[:240],
        "as_of": as_of or _now(),
        "human": format_labels(clean) or human_label(clean[0]),
    }
    if extra:
        rec.update(extra)
    return rec


def _votes_from_fingerprint(fp: dict | None) -> list[dict]:
    if not fp:
        return []
    labels = [hit.get("id") for hit in (fp.get("anti_tamper") or []) if (hit or {}).get("id")]
    labels += [hit.get("id") for hit in (fp.get("launchers") or []) if (hit or {}).get("id")]
    labels += [hit.get("id") for hit in (fp.get("anti_cheat") or []) if (hit or {}).get("id")]
    labels = [str(x) for x in labels if x]
    if not labels:
        return []
    evidence = []
    for hit in (fp.get("anti_tamper") or [])[:3]:
        if hit.get("evidence"):
            evidence.append(str(hit["evidence"]))
    return [_vote("local_pe", labels, "; ".join(evidence), extra={"denuvo_present": bool(fp.get("denuvo_present"))})]


def collect_votes(
    *,
    fingerprint: dict | None = None,
    steam_notice: str = "",
    pcgw: dict | None = None,
    catalog: dict | None = None,
    scraped: dict | None = None,
    override: dict | None = None,
    ai: dict | None = None,
) -> list[dict]:
    votes = []
    for item in _votes_from_fingerprint(fingerprint):
        if item:
            votes.append(item)
    steam_text = clean_protection_text(steam_notice)
    steam_labels = labels_from_text(steam_text)
    if steam_labels:
        votes.append(_vote("steam_api", steam_labels, steam_text))
    if pcgw and (pcgw.get("protection") or pcgw.get("ok")):
        labels = labels_from_text(pcgw.get("protection") or "")
        if pcgw.get("denuvo_removed") and "denuvo_removed" not in labels:
            labels = ["denuvo_removed"] + [x for x in labels if x != "denuvo"]
        if labels:
            votes.append(_vote(
                "pcgamingwiki",
                labels,
                pcgw.get("quote") or pcgw.get("protection") or "",
                pcgw.get("as_of") or "",
                extra={"url": pcgw.get("url") or ""},
            ))
    if override and override.get("protection"):
        labels = labels_from_text(override.get("protection") or "")
        if override.get("denuvo_removed") and "denuvo_removed" not in labels:
            labels = ["denuvo_removed"] + [x for x in labels if x != "denuvo"]
        if labels:
            votes.append(_vote(
                "override",
                labels,
                override.get("notes") or override.get("protection") or "",
                override.get("verified_at") or override.get("as_of") or "",
                extra={"source": override.get("source") or ""},
            ))
    if catalog:
        labels = labels_from_text(catalog.get("drm") or catalog.get("protection") or "")
        if catalog.get("denuvo_removed") and "denuvo_removed" not in labels:
            labels = ["denuvo_removed"] + [x for x in labels if x != "denuvo"]
        live_removed = bool((pcgw or {}).get("denuvo_removed")) or (
            "denuvo_removed" in labels_from_text(steam_notice)
        )
        # Catalog drm is pack-era history. PCGW/Steam "removed" beats a
        # stale Denuvo label unless the local PE scan finds Denuvo.
        if live_removed:
            labels = [x for x in labels if x != "denuvo"]
            if "denuvo_removed" not in labels:
                labels.append("denuvo_removed")
        if labels:
            votes.append(_vote("catalog", labels, catalog.get("drm") or ""))
    if scraped:
        scraped_text = clean_protection_text(scraped.get("protection") or "")
        labels = labels_from_text(scraped_text)
        if scraped.get("denuvo_removed") and "denuvo_removed" not in labels:
            labels = ["denuvo_removed"] + [x for x in labels if x != "denuvo"]
        if labels:
            votes.append(_vote("isitcracked", labels, scraped_text or scraped.get("status") or ""))
    if ai and (ai.get("label") or ai.get("labels")):
        ai_labels = []
        for item in list(ai.get("labels") or []) + [ai.get("label")]:
            value = str(item or "").strip()
            if value and value not in ai_labels:
                ai_labels.append(value)
        item = _vote(
            "ai",
            ai_labels,
            ai.get("source_quote") or "",
            ai.get("as_of") or "",
            extra={"confidence": ai.get("confidence")},
        )
        if item:
            votes.append(item)
    return [v for v in votes if v]


def consensus(votes: list[dict], fingerprint: dict | None = None) -> dict:
    scores: dict[str, int] = {}
    owners: dict[str, list[dict]] = {}
    for vote in votes:
        weight = int(vote.get("weight") or 0)
        if vote.get("id") == "ai" and len({tuple(v.get("labels") or []) for v in votes}) > 1:
            weight = min(weight, WEIGHTS["ai"])
        for index, label in enumerate(vote.get("labels") or []):
            add = weight if index == 0 else max(10, weight - 20)
            scores[label] = scores.get(label, 0) + add
            owners.setdefault(label, []).append(vote)

    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    denuvo_on_disk = bool((fingerprint or {}).get("denuvo_present"))
    if denuvo_on_disk:
        scores["denuvo"] = max(scores.get("denuvo") or 0, WEIGHTS["local_pe"])
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))

    if not ranked:
        return {
            "label": "steam",
            "labels": ["steam"],
            "protection": human_label("steam"),
            "denuvo_removed": False,
            "conflict": False,
            "gap": 99,
            "scores": {},
            "votes": votes,
            "as_of": _now(),
        }

    winner = ranked[0][0] if ranked else "steam"
    runner = ranked[1][0] if len(ranked) > 1 else ""
    gap = (ranked[0][1] - ranked[1][1]) if len(ranked) > 1 else 99

    def _owners(label: str) -> set[str]:
        return {str(v.get("id") or "") for v in owners.get(label) or []}

    exclusive = bool(runner and (labels_conflict(winner, runner) or (
        winner in ANTI_TAMPER and runner in ANTI_TAMPER
    )))
    disagree = bool(runner and _owners(winner) != _owners(runner) and not (_owners(winner) & _owners(runner)))
    conflict = bool(exclusive and disagree and gap < CONFLICT_GAP)

    if denuvo_on_disk and winner == "denuvo_removed":
        conflict = True
        winner = "denuvo"

    denuvo_removed = winner == "denuvo_removed" and not denuvo_on_disk
    top_labels = [winner] if winner != "unknown" else []
    extras = [label for label, _score in ranked if label not in ("denuvo", "denuvo_removed", "unknown", winner) and label not in top_labels]
    display = format_labels(([winner] if denuvo_removed else top_labels) + extras[:3])
    if conflict and runner:
        display = f"{human_label(winner)} vs {human_label(runner)}"

    return {
        "label": winner,
        "labels": [item[0] for item in ranked],
        "protection": display or human_label(winner),
        "denuvo_removed": denuvo_removed,
        "conflict": conflict,
        "gap": gap,
        "scores": scores,
        "votes": votes,
        "as_of": _now(),
    }


def resolve_protection(
    *,
    fingerprint: dict | None = None,
    steam_notice: str = "",
    pcgw: dict | None = None,
    catalog: dict | None = None,
    scraped: dict | None = None,
    override: dict | None = None,
    ai: dict | None = None,
) -> dict:
    votes = collect_votes(
        fingerprint=fingerprint,
        steam_notice=steam_notice,
        pcgw=pcgw,
        catalog=catalog,
        scraped=scraped,
        override=override,
        ai=ai,
    )
    return consensus(votes, fingerprint)
