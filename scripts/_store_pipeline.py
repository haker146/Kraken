from sff.network.steam_store import search_store_browse
from sff.gui.bridges.store_bridge import _enrich_store_rows, _steam_featured_rows

browse = search_store_browse(tag="", start=0, count=8, sort_key="all")
games = browse.get("games") or []
print("browse", len(games))
for g in games[:8]:
    print(" before", g.get("app_id"), (g.get("image_url") or "")[:110])
_enrich_store_rows(games)
print("--- after enrich ---")
for g in games[:8]:
    print(" after ", g.get("app_id"), "img", (g.get("image_url") or "")[:110])
    print("        cover", (g.get("cover_url") or "")[:110])

print("--- featured ---")
feat = _steam_featured_rows(6)
_enrich_store_rows(feat)
for g in feat[:6]:
    print(g.get("app_id"), g.get("name"), (g.get("image_url") or "")[:110])
