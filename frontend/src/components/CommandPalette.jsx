import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Bell, BellOff, Search } from 'lucide-react';
import { useAppStore } from '../store/useAppStore';
import { useCrackDB } from '../hooks/useCrackDB';
import { bridge } from '../lib/bridge';
import { packChip } from '../lib/packStatus';
import { useT } from '../lib/i18n';
import SteamImage from './SteamImage';
import './CommandPalette.css';

const steamCover = (appId) =>
  `https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/${appId}/library_600x900.jpg`;

function openHub(game, from = 'store') {
  if (!game?.app_id) return;
  const store = useAppStore.getState();
  store.setActiveGame({
    ...game,
    app_id: String(game.app_id),
    name: game.name || `App ${game.app_id}`,
    cover_url: game.cover_url || steamCover(game.app_id),
    image_url: game.image_url || game.capsule_url || game.cover_url || '',
  });
  store.setHubBackPage(from);
  store.setActivePage('game-hub');
}

export default function CommandPalette() {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState([]);
  const [active, setActive] = useState(0);
  const inputRef = useRef(null);
  const games = useAppStore((s) => s.games);
  const watchlist = useAppStore((s) => s.watchlist);
  const toggleWatch = useAppStore((s) => s.toggleWatch);
  const { lookupGame } = useCrackDB({ prefetch: true });

  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && String(e.key).toLowerCase() === 'k') {
        e.preventDefault();
        setOpen((prev) => !prev);
      } else if (e.key === 'Escape' && open) {
        e.preventDefault();
        setOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);

  useEffect(() => {
    if (!open) {
      setQuery('');
      setHits([]);
      setActive(0);
      return undefined;
    }
    const t = setTimeout(() => inputRef.current?.focus(), 30);
    return () => clearTimeout(t);
  }, [open]);

  useEffect(() => {
    const q = query.trim();
    if (!open) return undefined;
    if (q.length < 2) {
      setHits([]);
      setActive(0);
      return undefined;
    }
    let cancelled = false;
    const timer = setTimeout(async () => {
      try {
        const res = await bridge.call('suggest_store_games', q);
        if (cancelled) return;
        const parsed = typeof res === 'string' ? JSON.parse(res || '[]') : res;
        setHits(Array.isArray(parsed) ? parsed : []);
        setActive(0);
      } catch {
        if (!cancelled) setHits([]);
      }
    }, 90);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [query, open]);

  const watchIds = useMemo(
    () => new Set((watchlist || []).map((item) => String(item.app_id))),
    [watchlist],
  );

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    const seen = new Set();
    const out = [];
    const push = (game, source) => {
      const appId = String(game?.app_id || '');
      if (!appId || seen.has(appId)) return;
      seen.add(appId);
      out.push({ ...game, app_id: appId, source });
    };
    if (!q) {
      (watchlist || []).forEach((item) => push(item, 'watch'));
      (games || []).slice(0, 8).forEach((g) => push(g, 'library'));
      return out.slice(0, 10);
    }
    (games || []).forEach((g) => {
      if ((g.name || '').toLowerCase().includes(q) || String(g.app_id) === q) {
        push(g, 'library');
      }
    });
    (watchlist || []).forEach((item) => {
      if ((item.name || '').toLowerCase().includes(q) || String(item.app_id) === q) {
        push(item, 'watch');
      }
    });
    hits.forEach((hit) => push(hit, 'store'));
    return out.slice(0, 10);
  }, [query, games, watchlist, hits]);

  const choose = (row) => {
    if (!row) return;
    openHub(row, row.source === 'library' ? 'library' : 'store');
    setOpen(false);
  };

  const onWatch = (e, row) => {
    e.stopPropagation();
    toggleWatch(row.app_id, row.name);
  };

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="cmdk-overlay"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setOpen(false);
          }}
        >
          <motion.div
            className="cmdk-panel"
            initial={{ opacity: 0, y: -10, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -8, scale: 0.98 }}
            transition={{ duration: 0.14 }}
          >
            <div className="cmdk-search">
              <Search size={15} />
              <input
                ref={inputRef}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={t('cmd.placeholder')}
                onKeyDown={(e) => {
                  if (e.key === 'ArrowDown') {
                    e.preventDefault();
                    setActive((i) => Math.min(i + 1, Math.max(rows.length - 1, 0)));
                  } else if (e.key === 'ArrowUp') {
                    e.preventDefault();
                    setActive((i) => Math.max(i - 1, 0));
                  } else if (e.key === 'Enter') {
                    e.preventDefault();
                    choose(rows[active]);
                  }
                }}
              />
              <kbd>Ctrl+K</kbd>
            </div>
            <div className="cmdk-list">
              {rows.length === 0 && (
                <div className="cmdk-empty">
                  {t('cmd.empty')}
                </div>
              )}
              {rows.map((row, i) => {
                const chip = packChip(lookupGame(row.app_id), row);
                const watching = watchIds.has(String(row.app_id));
                return (
                  <button
                    key={row.app_id}
                    type="button"
                    className={`cmdk-row ${i === active ? 'is-active' : ''}`}
                    onMouseEnter={() => setActive(i)}
                    onClick={() => choose(row)}
                  >
                    <SteamImage
                      appId={row.app_id}
                      src={row.capsule_url || row.image_url || row.cover_url}
                      alt={row.name}
                      kind="header"
                      className="cmdk-thumb"
                    />
                    <div className="cmdk-meta">
                      <div className="cmdk-title">{row.name || `App ${row.app_id}`}</div>
                      <div className="cmdk-sub">
                        <span className={`cmdk-chip cmdk-${chip.kind}`}>{chip.label}</span>
                        {row.source === 'library' && <span>Library</span>}
                        {row.source === 'watch' && <span>Watching</span>}
                      </div>
                    </div>
                    <span
                      className={`cmdk-watch ${watching ? 'is-on' : ''}`}
                      title={watching ? 'Stop watching' : 'Watch for pack'}
                      onClick={(e) => onWatch(e, row)}
                    >
                      {watching ? <Bell size={14} /> : <BellOff size={14} />}
                    </span>
                  </button>
                );
              })}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
