/**
 * Steam-style store: official tags, sort tabs, capsule + copy cards.
 * Crack / DRM live in Game Hub. No screenshot mosaic, no pack filters.
 */
import React, { useState, useCallback, useRef, useEffect, useMemo } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Search, X, ChevronDown } from 'lucide-react';
import { useAppStore } from '../store/useAppStore';
import { bridge } from '../lib/bridge';
import SteamImage from '../components/SteamImage';
import './Store.css';

const PAGE_SIZE = 12;

const PRIMARY_TAGS = [
  { id: '', label: 'Wszystkie' },
  { id: '19', label: 'Akcja' },
  { id: '21', label: 'Przygodowe' },
  { id: '597', label: 'Casual' },
  { id: '492', label: 'Indie' },
  { id: '122', label: 'RPG' },
  { id: '599', label: 'Symulatory' },
  { id: '9', label: 'Strategiczne' },
  { id: '701', label: 'Sport' },
  { id: '699', label: 'Wyścigi' },
  { id: '1667', label: 'Horror' },
  { id: '3859', label: 'Multiplayer' },
];

const MORE_TAGS = [
  { id: '4182', label: 'Singleplayer' },
  { id: '1774', label: 'Fighting' },
  { id: '1676', label: 'RTS' },
  { id: '3810', label: 'Sandbox' },
  { id: '1695', label: 'Open World' },
  { id: '3942', label: 'Sci-fi' },
  { id: '1663', label: 'FPS' },
  { id: '1742', label: 'Story Rich' },
  { id: '1685', label: 'Co-op' },
  { id: '3843', label: 'Online Co-Op' },
  { id: '113', label: 'Free to Play' },
  { id: '1755', label: 'MMO' },
  { id: '1716', label: 'Roguelike' },
  { id: '1659', label: 'Zombies' },
  { id: '1702', label: 'Crafting' },
  { id: '4667', label: 'VR' },
  { id: '3839', label: 'First-Person' },
  { id: '1697', label: 'Third Person' },
  { id: '1645', label: 'Tower Defense' },
  { id: '4328', label: 'City Builder' },
];

const SORTS = [
  { id: 'all', label: 'Wszystkie' },
  { id: 'popularnew', label: 'Popularne nowości' },
  { id: 'recent', label: 'Ostatnio wydane' },
  { id: 'topsellers', label: 'Bestsellery' },
  { id: 'reviews', label: 'Najwyżej oceniane' },
  { id: 'comingsoon', label: 'Nadchodzące' },
];

function tagList(raw) {
  if (Array.isArray(raw)) {
    return raw.map((t) => (typeof t === 'string' ? t : t?.name || t?.description || '')).filter(Boolean);
  }
  return [];
}

function reviewTone(label, pct) {
  const s = String(label || '').toLowerCase();
  const n = Number(pct) || 0;
  if (n >= 80 || /overwhelming|very positive|bardzo/.test(s)) return 'good';
  if (n >= 55 || /positive|mixed|pozytyw/.test(s)) return n >= 70 ? 'good' : 'mixed';
  if (!s && !n) return '';
  return 'bad';
}

function normalizeGame(g) {
  const aid = String(g.app_id || g.appid || '');
  return {
    app_id: aid,
    name: g.name,
    image_url: g.image_url || g.hero_url || `https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/${aid}/capsule_616x353.jpg`,
    cover_url: g.cover_url || '',
    hero_url: g.hero_url || '',
    tags: tagList(g.catalog_tags || g.tags),
    short_description: g.short_description || '',
    developers: g.developers || [],
    publishers: g.publishers || [],
    release_date: g.release_date || '',
    review_label: g.review_label || '',
    review_percent: g.review_percent || 0,
    review_count: g.review_count || 0,
  };
}

function hashedSteamArt(url) {
  return /\/apps\/\d+\/[0-9a-f]{12,}\//i.test(String(url || ''));
}

function pickCover(game) {
  if (hashedSteamArt(game.cover_url)) return game.cover_url;
  if (hashedSteamArt(game.image_url)) return game.image_url;
  if (hashedSteamArt(game.capsule_url)) return game.capsule_url;
  return game.cover_url
    || game.image_url
    || game.capsule_url
    || `https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/${game.app_id}/library_600x900.jpg`;
}

function openHub(game, setActiveGame, setHubBackPage, setActivePage) {
  setActiveGame({
    ...game,
    cover_url: pickCover(game),
    image_url: game.image_url || game.capsule_url || game.cover_url,
  });
  setHubBackPage('store');
  setActivePage('game-hub');
}

const StoreRow = React.memo(function StoreRow({ game, eager }) {
  const setActiveGame = useAppStore((s) => s.setActiveGame);
  const setActivePage = useAppStore((s) => s.setActivePage);
  const setHubBackPage = useAppStore((s) => s.setHubBackPage);
  const openGameCtx = useAppStore((s) => s.openGameCtx);
  const tags = tagList(game.tags).slice(0, 6);
  const developers = Array.isArray(game.developers) ? game.developers.filter(Boolean) : [];
  const publishers = Array.isArray(game.publishers) ? game.publishers.filter(Boolean) : [];
  const review = reviewTone(game.review_label, game.review_percent);

  return (
    <article
      className="store-feature"
      onContextMenu={(e) => openGameCtx(e, game)}
      onClick={() => openHub(game, setActiveGame, setHubBackPage, setActivePage)}
    >
      <div className="store-feature-capsule">
        <SteamImage
          appId={game.app_id}
          src={game.image_url}
          alt={game.name}
          kind="wide"
          loading={eager ? 'eager' : 'lazy'}
        />
      </div>
      <div className="store-feature-copy">
        <h3 className="store-feature-title">{game.name}</h3>
        {game.short_description ? <p className="store-feature-desc">{game.short_description}</p> : null}
        {tags.length ? (
          <div className="store-row-tags">
            {tags.map((t) => <span key={t} className="store-tag">{t}</span>)}
          </div>
        ) : null}
        <div className="store-feature-meta">
          {game.release_date ? <span><em>Data wydania:</em> {game.release_date}</span> : null}
          {developers[0] ? <span><em>Producent:</em> {developers[0]}</span> : null}
          {publishers[0] ? <span><em>Wydawca:</em> {publishers[0]}</span> : null}
        </div>
        {game.review_label ? (
          <div className={`store-review is-${review || 'mixed'}`}>
            {game.review_label}
            {game.review_count ? ` (${Number(game.review_count).toLocaleString('pl-PL')})` : ''}
          </div>
        ) : null}
      </div>
    </article>
  );
});

function FeaturedRail({ games, onOpen }) {
  if (!games?.length) return null;
  return (
    <section className="store-rail">
      <div className="store-rail-head">Wyróżnione</div>
      <div className="store-rail-track">
        {games.slice(0, 3).map((game) => (
          <div
            key={game.app_id}
            className="store-rail-card"
            aria-label={game.name}
            role="button"
            tabIndex={0}
            onClick={() => onOpen(game)}
            onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpen(game); } }}
          >
            <SteamImage
              appId={game.app_id}
              src={game.image_url || game.hero_url}
              alt={game.name}
              kind="wide"
              loading="eager"
            />
          </div>
        ))}
      </div>
    </section>
  );
}

export default function Store() {
  const setActiveGame = useAppStore((s) => s.setActiveGame);
  const setActivePage = useAppStore((s) => s.setActivePage);
  const setHubBackPage = useAppStore((s) => s.setHubBackPage);
  const storeSort = useAppStore((s) => s.storeSort);
  const setStoreSort = useAppStore((s) => s.setStoreSort);
  const [query, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [tag, setTag] = useState('');
  const sortKey = storeSort || 'all';
  const setSortKey = setStoreSort;
  const [moreOpen, setMoreOpen] = useState(false);
  const [games, setGames] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState(null);
  const [hasMore, setHasMore] = useState(false);
  const [suggestions, setSuggestions] = useState([]);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const [featured, setFeatured] = useState([]);
  const searchWrapRef = useRef(null);
  const moreRef = useRef(null);
  const searchIdRef = useRef('');
  const suggestReqIdRef = useRef(0);
  const offsetRef = useRef(0);

  const searching = Boolean(debouncedQuery.trim());
  const moreActive = MORE_TAGS.find((t) => t.id === tag);

  useEffect(() => {
    const handleDocClick = (e) => {
      if (searchWrapRef.current && !searchWrapRef.current.contains(e.target)) {
        setShowSuggestions(false);
      }
      if (moreRef.current && !moreRef.current.contains(e.target)) {
        setMoreOpen(false);
      }
    };
    document.addEventListener('mousedown', handleDocClick);
    return () => document.removeEventListener('mousedown', handleDocClick);
  }, []);

  useEffect(() => {
    const q = query.trim();
    if (!q || q.length < 2) {
      setSuggestions([]);
      return undefined;
    }
    const currentReq = ++suggestReqIdRef.current;
    const timer = setTimeout(async () => {
      try {
        const res = await bridge.call('suggest_store_games', q);
        if (currentReq !== suggestReqIdRef.current) return;
        const parsed = typeof res === 'string' ? JSON.parse(res) : res;
        setSuggestions(Array.isArray(parsed) ? parsed : []);
        setShowSuggestions(Array.isArray(parsed) && parsed.length > 0);
      } catch {
        /* ignore */
      }
    }, 160);
    return () => clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(query), 280);
    return () => clearTimeout(timer);
  }, [query]);

  const fetchList = useCallback((reset) => {
    const reqId = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    searchIdRef.current = reqId;
    const offset = reset ? 0 : offsetRef.current;
    if (reset) {
      offsetRef.current = 0;
      setLoading(true);
      setError(null);
    } else {
      setLoadingMore(true);
    }
    const q = searching ? debouncedQuery.trim() : '';
    const browseTag = searching ? '' : tag;
    const browseSort = searching ? 'all' : sortKey;
    bridge.ready.then(() => {
      if (searchIdRef.current !== reqId) return;
      const b = window.Bridge;
      if (!b?.search_games) {
        setLoading(false);
        setLoadingMore(false);
        setError('Store search is unavailable.');
        return;
      }
      b.search_games(q, offset, PAGE_SIZE, browseSort, browseTag, reqId);
    });
  }, [debouncedQuery, tag, sortKey, searching]);

  useEffect(() => {
    return bridge.on('search_results', (jsonStr) => {
      try {
        const res = typeof jsonStr === 'string' ? JSON.parse(jsonStr) : jsonStr;
        if (res.request_id !== searchIdRef.current) return;
        const rawGames = res.games || [];
        if (res.error && rawGames.length === 0) {
          setError(String(res.error));
          setLoading(false);
          setLoadingMore(false);
          return;
        }
        const enriched = rawGames.map((g) => normalizeGame(g));
        const pageOffset = Number(res.offset ?? 0) || 0;
        offsetRef.current = pageOffset + rawGames.length;
        setGames((prev) => (pageOffset === 0 ? enriched : [...prev, ...enriched]));
        setTotal(res.total || 0);
        setHasMore((res.total || 0) > pageOffset + rawGames.length);
        setError(null);
        setLoading(false);
        setLoadingMore(false);
      } catch {
        setLoading(false);
        setLoadingMore(false);
        setError('Nie udało się odczytać wyników.');
      }
    });
  }, []);

  useEffect(() => {
    let cancelled = false;
    const loadFront = async () => {
      try {
        const res = await bridge.invokeAsync('get_store_front', [], 'store_front', null, 20000);
        if (cancelled) return;
        setFeatured((res.featured || []).map((g) => normalizeGame(g)));
      } catch {
        /* featured is optional */
      }
    };
    loadFront();
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    fetchList(true);
    return undefined;
  }, [fetchList]);

  const handleSuggestionClick = (sug) => {
    setShowSuggestions(false);
    openHub({
      app_id: sug.app_id,
      name: sug.name,
      image_url: sug.capsule_url,
      cover_url: sug.cover_url || sug.capsule_url,
    }, setActiveGame, setHubBackPage, setActivePage);
  };

  const openGame = (game) => openHub(game, setActiveGame, setHubBackPage, setActivePage);

  const featuredGames = useMemo(
    () => (!searching && !tag && sortKey === 'all' ? featured.slice(0, 3) : []),
    [searching, tag, sortKey, featured],
  );
  const featuredIds = useMemo(
    () => new Set(featuredGames.map((g) => String(g.app_id))),
    [featuredGames],
  );
  const visibleGames = useMemo(
    () => games.filter((g) => !featuredIds.has(String(g.app_id))),
    [games, featuredIds],
  );

  const countLabel = loading && visibleGames.length === 0
    ? 'Ładowanie…'
    : `${visibleGames.length}${total ? ` / ${total}` : ''} gier`;

  const pickTag = (id) => {
    setTag(id);
    setQuery('');
    setDebouncedQuery('');
    setMoreOpen(false);
  };

  return (
    <div className="store-page">
      <div className="store-toolbar">
        <div className="store-cats-row">
          <nav className="store-cats">
            {PRIMARY_TAGS.map((cat) => (
              <button
                key={cat.id || 'all'}
                type="button"
                className={`store-cat ${tag === cat.id && !searching ? 'is-on' : ''}`}
                onClick={() => pickTag(cat.id)}
              >
                {cat.label}
              </button>
            ))}
          </nav>
          <div className="store-more-wrap" ref={moreRef}>
            <button
              type="button"
              className={`store-cat ${moreActive && !searching ? 'is-on' : ''}`}
              onClick={() => setMoreOpen((v) => !v)}
            >
              {moreActive ? moreActive.label : 'Więcej'} <ChevronDown size={12} />
            </button>
            {moreOpen ? (
              <div className="store-more-menu">
                {MORE_TAGS.map((cat) => (
                  <button
                    key={cat.id}
                    type="button"
                    className={tag === cat.id ? 'is-on' : ''}
                    onClick={() => pickTag(cat.id)}
                  >
                    {cat.label}
                  </button>
                ))}
              </div>
            ) : null}
          </div>
        </div>
        <div className="store-search-wrap" ref={searchWrapRef}>
          <Search size={14} className="store-search-icon" />
          <input
            className="store-search"
            placeholder="Szukaj tytułu lub AppID…"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setShowSuggestions(true);
            }}
            onFocus={() => { if (suggestions.length) setShowSuggestions(true); }}
            onKeyDown={(e) => {
              if (e.key === 'Enter') setShowSuggestions(false);
              if (e.key === 'Escape') setShowSuggestions(false);
            }}
          />
          {query ? (
            <button className="store-search-clear" onClick={() => { setQuery(''); setDebouncedQuery(''); setSuggestions([]); }}>
              <X size={13} />
            </button>
          ) : null}
          <AnimatePresence>
            {showSuggestions && suggestions.length > 0 && (
              <motion.div
                className="store-suggestions"
                initial={{ opacity: 0, y: -4 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -4 }}
                transition={{ duration: 0.15 }}
              >
                <div className="store-suggestions-header">Wyniki wyszukiwania</div>
                {suggestions.map((s) => (
                  <div key={s.app_id} className="store-suggestion-row" onClick={() => handleSuggestionClick(s)}>
                    <SteamImage appId={s.app_id} src={s.capsule_url} alt={s.name} className="store-suggestion-thumb" kind="header" />
                    <div className="store-suggestion-info">
                      <div className="store-suggestion-title">{s.name}</div>
                      <div className="store-suggestion-meta">
                        <span className="store-suggestion-appid">AppID: {s.app_id}</span>
                      </div>
                    </div>
                  </div>
                ))}
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>

      {!searching && (
        <nav className="store-sorts">
          {SORTS.map((s) => (
            <button
              key={s.id}
              type="button"
              className={`store-sort ${sortKey === s.id ? 'is-on' : ''}`}
              onClick={() => setSortKey(s.id)}
            >
              {s.label}
            </button>
          ))}
          <span className="store-count">{countLabel}</span>
        </nav>
      )}

      <FeaturedRail games={featuredGames} onOpen={openGame} />

      <div className="store-body store-body-wide">
        <div className="store-list">
          {loading && visibleGames.length === 0 && (
            <div className="store-loading-overlay">
              <div className="store-loading-spin" />
              <div className="store-loading-title">Ładowanie Store</div>
              <div className="store-loading-sub">Kategorie Steam, bez siatki screenshotów.</div>
            </div>
          )}

          {visibleGames.map((game, i) => (
            <StoreRow key={String(game.app_id)} game={game} eager={i < PAGE_SIZE} />
          ))}

          {hasMore && !loading && (
            <button
              type="button"
              className="store-more"
              disabled={loadingMore}
              onClick={() => fetchList(false)}
            >
              {loadingMore ? 'Ładowanie…' : 'Pokaż więcej'}
            </button>
          )}

          {error && visibleGames.length === 0 && !loading && (
            <div className="store-empty">{error}</div>
          )}
          {!loading && visibleGames.length === 0 && !error && (
            <div className="store-empty">Brak gier w tej kategorii.</div>
          )}
        </div>
      </div>
    </div>
  );
}
