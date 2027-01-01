import React, { useState, useEffect } from 'react';
import { motion } from 'framer-motion';
import { Search, RefreshCw, Loader2, AlertTriangle, Download, Bell, LayoutGrid, List } from 'lucide-react';
import { useAppStore } from '../store/useAppStore';
import SteamImage from '../components/SteamImage';
import { useCrackDB } from '../hooks/useCrackDB';
import { gameNeedsDownload, installViaSteam } from '../lib/libraryActions';
import { badgeOf } from '../lib/crackStates';
import { bridge } from '../lib/bridge';
import { useT } from '../lib/i18n';
import './Library.css';

function buildVsCrack(game, lookupGame) {
  let match;
  if (game.playable_now) {
    match = { tone: 'green', label: 'Ready', title: 'Looks playable on this install' };
  } else if (game.crack_stale) {
    match = { tone: 'yellow', label: 'Crack stale', title: 'Steam overwrote applied files or the build moved' };
  } else if (game.badge === 'build_mismatch') {
    match = { tone: 'red', label: 'Build mismatch', title: 'Catalog pack is for another Steam build' };
  } else {
    const rec = lookupGame(game.app_id);
    const installed = String(game.buildid || '').trim();
    const crack = String(game.crack_buildid || rec?.required_build || '').trim();
    if (installed && crack && installed === crack) {
      match = { tone: 'green', label: 'Build match', title: `Installed ${installed} matches crack ${crack}` };
    } else if (installed && crack && installed !== crack) {
      match = { tone: 'red', label: 'Wrong build', title: `Installed ${installed} vs crack ${crack}` };
    } else if (!installed || !crack) {
      match = { tone: 'yellow', label: installed ? `Build ${installed}` : 'Build unknown', title: crack ? `Crack build ${crack}` : 'Installed or crack build is unknown' };
    } else {
      match = { tone: 'yellow', label: 'Build unknown', title: 'Could not compare installed build vs crack' };
    }
  }
  if (game.has_update) {
    return {
      ...match,
      tone: 'yellow',
      title: `Steam build ${game.target_buildid} is newer than installed ${game.buildid}. ${match.title}`,
    };
  }
  return match;
}

const STATUS_META = {
  unlocked: { label: 'Ready', cls: 'clean' },
  cracked: { label: 'Scene release', cls: 'cracked' },
  clean:   { label: 'DRM-Free', cls: 'clean'  },
  locked:  { label: 'Not playable',  cls: 'locked' },
  crack_stale: { label: 'Crack stale', cls: 'locked' },
  build_mismatch: { label: 'Build mismatch', cls: 'locked' },
};

const LIB_FILTERS = [
  { id: 'all', label: 'All' },
  { id: 'playable_now', label: 'Playable now' },
  { id: 'kraken_unlock', label: 'Kraken unlock' },
  { id: 'owned', label: 'Owned' },
  { id: 'crack_for_your_build', label: 'Pack for my build' },
  { id: 'crack_stale', label: 'Stale' },
  { id: 'denuvo_removed', label: 'Denuvo removed' },
  { id: 'watchlist', label: 'Watchlist' },
];

const cover = (appId) =>
  `https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/${appId}/library_600x900.jpg`;

export default function Library() {
  const t = useT();
  const [query, setQuery] = useState('');
  const libFilter = useAppStore((s) => s.libraryFilter);
  const setLibFilter = useAppStore((s) => s.setLibraryFilter);
  const libraryView = useAppStore((s) => s.libraryView);
  const setLibraryView = useAppStore((s) => s.setLibraryView);
  const [scanning, setScanning] = useState(false);
  const games = useAppStore((s) => s.games);
  const applyLibraryPayload = useAppStore((s) => s.applyLibraryPayload);
  const [loading, setLoading] = useState(() => !(useAppStore.getState().games || []).length);
  const [error, setError] = useState(null);
  const { setActiveGame, setActivePage, setHubBackPage, openGameCtx, favorites, watchlist } = useAppStore();
  const { lookupGame } = useCrackDB({ prefetch: true });

  const loadLibrary = () => {
    setLoading(true);
    setError(null);

    // QWebChannel (production) path
    if (window.Bridge) {
      window.Bridge.load_library();
      return;
    }

    // Electron path
    if (window.KrakenAPI) {
      window.KrakenAPI.call('load_library').then(res => {
        if (res?.ok) {
          applyLibraryPayload(res.data || []);
        } else setError(res?.error || 'Failed to load library');
        setLoading(false);
      }).catch(e => {
        setError(String(e));
        setLoading(false);
      });
      return;
    }

    // Dev HTTP path
    fetch('/api/load_library', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ args: [] }) })
      .then(r => r.json())
      .then(data => {
        // data comes back as task_finished payload via the normal bridge event
        setLoading(false);
      })
      .catch(() => {
        setError('Backend not reachable');
        setLoading(false);
      });
  };

  // Listen for task_finished events from QWebChannel
  useEffect(() => {
    const handler = (json) => {
      try {
        const evt = typeof json === 'string' ? JSON.parse(json) : json;
        if (evt.task === 'library_loaded' || evt.task === 'library_crack_scan') {
          applyLibraryPayload(evt.games || []);
          setError(null);
          setLoading(false);
          setScanning(false);
        }
      } catch { /* ignore */ }
    };

    let attempts = 0;
    let connected = false;

    const init = () => {
      if (window.Bridge?.task_finished?.connect) {
        window.Bridge.task_finished.connect(handler);
        connected = true;
        loadLibrary();
      } else if (window.KrakenAPI || attempts > 20) {
        // Fallback for Electron / Dev HTTP
        loadLibrary();
      } else {
        attempts++;
        setTimeout(init, 50);
      }
    };
    init();
    const timeout = setTimeout(() => {
      setLoading(prev => {
        if (prev) setError('Library took too long to load. Try Refresh.');
        return false;
      });
    }, 20000);

    return () => {
      clearTimeout(timeout);
      if (connected && window.Bridge?.task_finished?.disconnect) {
        try { window.Bridge.task_finished.disconnect(handler); } catch { /* */ }
      }
    };
  }, []);

  const watchIds = new Set((watchlist || []).map((item) => String(item.app_id)));
  const watchedExtras = (watchlist || [])
    .filter((item) => item.app_id && !games.some((g) => String(g.app_id) === String(item.app_id)))
    .map((item) => ({
      app_id: String(item.app_id),
      name: item.name || `App ${item.app_id}`,
      cover_url: cover(item.app_id),
      crack_status: 'locked',
      drm: 'Unknown',
      playtime: '—',
      last_played: '—',
      size: '—',
      installed: false,
      in_library: false,
    }));
  const visibleGames = libFilter === 'watchlist' ? [...games, ...watchedExtras] : games;
  const filtered = visibleGames.filter(g => {
    if (!g.name.toLowerCase().includes(query.toLowerCase())) return false;
    if (libFilter === 'playable_now') return Boolean(g.playable_now);
    if (libFilter === 'kraken_unlock') return g.unlock_mode !== 'owned';
    if (libFilter === 'owned') return g.unlock_mode === 'owned';
    if (libFilter === 'crack_for_your_build') return Boolean(g.crack_for_your_build);
    if (libFilter === 'crack_stale') return Boolean(g.crack_stale);
    if (libFilter === 'denuvo_removed') return Boolean(g.denuvo_removed);
    if (libFilter === 'watchlist') return watchIds.has(String(g.app_id));
    return true;
  });

  const handlePlayGame = (game) => {
    if (!game) return;
    if (gameNeedsDownload(game)) {
      installViaSteam(game.app_id);
      return;
    }
    if (window.Bridge?.launch_game) {
      window.Bridge.launch_game(String(game.app_id));
    }
  };

  if (loading) {
    return (
      <div className="library-page" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 12 }}>
        <Loader2 size={22} className="spin" style={{ color: 'var(--c-accent)' }} />
        <span style={{ color: 'var(--t-muted)', fontSize: 14 }}>Loading your library…</span>
      </div>
    );
  }

  if (error) {
    return (
      <div className="library-page" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 12, opacity: 0.7 }}>
        <span style={{ fontSize: 36 }}>⚠️</span>
        <span style={{ fontSize: 14, color: 'var(--t-secondary)' }}>{error}</span>
        <button className="lib-refresh-btn" onClick={loadLibrary}>Retry</button>
      </div>
    );
  }

  return (
    <div className="library-page">
      <div className="library-header">
        <div>
          <h2 className="library-title">{t('lib.title')}</h2>
          <p className="library-subtitle">
            {filtered.length} / {games.length}
            {games.filter(gameNeedsDownload).length
              ? ` · ${games.filter(gameNeedsDownload).length} waiting for Steam download`
              : ''}
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <div className="library-search-wrap">
            <Search size={13} className="lib-search-icon" />
            <input
              className="lib-search"
              placeholder={t('lib.searchPlaceholder')}
              value={query}
              onChange={e => setQuery(e.target.value)}
            />
          </div>
          <div className="lib-view-toggle" role="group" aria-label="View mode">
            <button
              type="button"
              className={`lib-view-btn ${libraryView === 'grid' ? 'is-on' : ''}`}
              onClick={() => setLibraryView('grid')}
              title={t('common.grid')}
              aria-label={t('common.grid')}
            >
              <LayoutGrid size={14} />
            </button>
            <button
              type="button"
              className={`lib-view-btn ${libraryView === 'list' ? 'is-on' : ''}`}
              onClick={() => setLibraryView('list')}
              title={t('common.list')}
              aria-label={t('common.list')}
            >
              <List size={14} />
            </button>
          </div>
          <button
            className="lib-refresh-btn"
            onClick={() => { setScanning(true); bridge.call('scan_library_cracks'); }}
            title="Recheck crack status for the library"
            disabled={scanning}
          >
            {scanning ? <Loader2 size={14} className="spin" /> : t('lib.scan')}
          </button>
          <button className="lib-refresh-btn" onClick={loadLibrary} title={t('common.refresh')}>
            <RefreshCw size={14} />
          </button>
        </div>
      </div>

      <div className="lib-filters">
        {LIB_FILTERS.map((f) => (
          <button
            key={f.id}
            type="button"
            className={`lib-filter lib-filter-chip ${libFilter === f.id ? 'is-on' : ''}`}
            onClick={() => setLibFilter(f.id)}
          >
            {t(`lib.filter.${f.id}`, f.label)}
          </button>
        ))}
      </div>

      {games.some((g) => g.crack_stale) && (
        <div className="lib-update-banner">
          <AlertTriangle size={14} />
          <div className="lib-update-copy">
            <span>
              Steam nadpisał pack w {games.filter((g) => g.crack_stale).length}{' '}
              {games.filter((g) => g.crack_stale).length === 1 ? 'grze' : 'grach'}.
              Otwórz Game Hub → Uczyń grywalnym, żeby przywrócić (ze backupem zapisów).
            </span>
            <div className="lib-update-names">
              {games.filter((g) => g.crack_stale).map((g) => (
                <button
                  key={g.app_id}
                  type="button"
                  className="lib-update-name"
                  onClick={() => {
                    setHubBackPage('library');
                    setActiveGame(g);
                    setActivePage('game-hub');
                  }}
                >
                  {g.name}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {games.some((g) => g.has_update) && (
        <div className="lib-update-banner">
          <AlertTriangle size={14} />
          <div className="lib-update-copy">
            <span>
              Steam published a newer build for {games.filter((g) => g.has_update).length}{' '}
              {games.filter((g) => g.has_update).length === 1 ? 'game' : 'games'}.
              Yellow chip on the cover — open it to pin the current build or grab the new manifest.
            </span>
            <div className="lib-update-names">
              {games.filter((g) => g.has_update).map((g) => (
                <button
                  key={g.app_id}
                  type="button"
                  className="lib-update-name"
                  title={`Installed ${g.buildid || '?'} → Steam ${g.target_buildid || '?'}`}
                  onClick={() => {
                    setHubBackPage('library');
                    setActiveGame(g);
                    setActivePage('game-hub');
                  }}
                >
                  {g.name}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {games.length === 0 && libFilter !== 'watchlist' ? (
        <div className="ui-empty">
          <strong>{t('lib.emptyTitle')}</strong>
          <p>{t('lib.emptyDesc')}</p>
          <button type="button" className="btn-ui btn-ui-primary" onClick={loadLibrary}>
            {t('common.refresh')}
          </button>
        </div>
      ) : filtered.length === 0 ? (
        <div className="ui-empty">
          <strong>{t('lib.emptyTitle')}</strong>
          <p>{t('common.noResults')}</p>
          {(query || libFilter !== 'all') && (
            <button
              type="button"
              className="btn-ui btn-ui-ghost"
              onClick={() => { setQuery(''); setLibFilter('all'); }}
            >
              {t('common.clearFilters')}
            </button>
          )}
        </div>
      ) : libraryView === 'list' ? (
        <div className="lib-table-wrap">
          <table className="lib-table">
            <thead>
              <tr>
                <th>{t('lib.col.game')}</th>
                <th>{t('lib.col.appId')}</th>
                <th>{t('lib.col.build')}</th>
                <th>{t('lib.col.status')}</th>
                <th>{t('lib.col.size')}</th>
                <th style={{ textAlign: 'right' }}> </th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((game) => {
                const badge = badgeOf(game);
                const st = STATUS_META[game.crack_status] || STATUS_META[badge.id] || STATUS_META.clean;
                const match = buildVsCrack(game, lookupGame);
                const needsDl = gameNeedsDownload(game);
                const coverSrc = game.cover_url || cover(game.app_id);
                return (
                  <tr
                    key={game.app_id}
                    onClick={() => { setHubBackPage('library'); setActiveGame({ ...game, cover_url: coverSrc, image_url: game.image_url }); setActivePage('game-hub'); }}
                    onContextMenu={(e) => openGameCtx(e, game)}
                  >
                    <td className="lib-td-name">
                      <span>{game.name}</span>
                      {(favorites || []).includes(String(game.app_id)) && <span className="lib-inline-star">★</span>}
                      {watchIds.has(String(game.app_id)) && <Bell size={11} style={{ color: 'var(--c-yellow)' }} />}
                    </td>
                    <td className="mono lib-td-muted">{game.app_id}</td>
                    <td className="mono lib-td-muted" title={match.title}>{game.buildid || '—'}</td>
                    <td>
                      <span className={`lib-inline-badge is-${needsDl ? 'queued' : st.cls}`}>
                        {needsDl ? 'Manifest ready' : st.label}
                      </span>
                      {game.has_update && <span className="lib-inline-badge is-warn">New build</span>}
                    </td>
                    <td className="mono lib-td-muted">{game.size || '—'}</td>
                    <td style={{ textAlign: 'right' }}>
                      <button
                        type="button"
                        className={`lib-row-action ${needsDl ? 'is-download' : ''}`}
                        onClick={(e) => { e.stopPropagation(); handlePlayGame(game); }}
                      >
                        {needsDl ? <Download size={12} /> : '▶'}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="library-grid">
          {filtered.map((game, i) => {
            const badge = badgeOf(game);
            const st = STATUS_META[game.crack_status] || STATUS_META[badge.id] || STATUS_META.clean;
            const isFav = (favorites || []).includes(String(game.app_id));
            const isWatched = watchIds.has(String(game.app_id));
            const coverSrc = game.cover_url || cover(game.app_id);
            const match = buildVsCrack(game, lookupGame);
            const needsDl = gameNeedsDownload(game);

            return (
              <motion.div
                key={game.app_id}
                className={`lib-card ${isFav ? 'favorited' : ''} build-${match.tone} ${needsDl ? 'needs-download' : ''}`}
                aria-label={game.name}
                initial={{ opacity: 0, y: 18 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: Math.min(i, 14) * 0.035, duration: 0.38, ease: [0.16, 1, 0.3, 1] }}
                onClick={() => { setHubBackPage('library'); setActiveGame({ ...game, cover_url: coverSrc, image_url: game.image_url }); setActivePage('game-hub'); }}
                onContextMenu={(e) => openGameCtx(e, game)}
              >
                <div className="lib-card-cover">
                  <SteamImage
                    appId={game.app_id}
                    src={coverSrc}
                    alt={game.name}
                    kind="cover"
                  />
                  <div className="lib-card-hover">
                    <button
                      className={`lib-play-btn ${needsDl ? 'is-download' : ''}`}
                      onClick={(e) => { e.stopPropagation(); handlePlayGame(game); }}
                    >
                      {needsDl ? <><Download size={13} /> Download Game</> : '▶ Play Game'}
                    </button>
                  </div>
                </div>

                {isFav && <span className="lib-fav-star">★</span>}
                {isWatched && <span className="lib-watch-bell" title="Watching for pack"><Bell size={12} /></span>}
                <span
                  className={`lib-status-badge ${needsDl ? 'queued' : st.cls}`}
                  title={match.title}
                >
                  {needsDl ? 'Manifest ready' : st.label}
                </span>
                {game.smokeapi_conflict ? (
                  <button
                    type="button"
                    className="lib-unlock-chip is-conflict"
                    title="SmokeAPI replaced steam_api on a Kraken title. Opens Overview."
                    onClick={(e) => {
                      e.stopPropagation();
                      setHubBackPage('library');
                      setActiveGame({ ...game, cover_url: coverSrc, image_url: game.image_url });
                      setActivePage('game-hub');
                    }}
                  >
                    Konflikt steam_api
                  </button>
                ) : (
                  <button
                    type="button"
                    className={`lib-unlock-chip ${game.unlock_mode === 'owned' ? 'is-owned' : 'is-kraken'}`}
                    title={game.unlock_mode === 'owned' ? 'Real Steam license for this title' : 'Kraken unlock: LumaCore + Lua'}
                    onClick={(e) => {
                      e.stopPropagation();
                      setHubBackPage('library');
                      setActiveGame({ ...game, cover_url: coverSrc, image_url: game.image_url });
                      setActivePage('game-hub');
                    }}
                  >
                    {game.unlock_mode === 'owned' ? 'Steam' : 'Kraken'}
                  </button>
                )}
                {game.has_update && (
                  <span
                    className="lib-update-chip"
                    title={`Steam build ${game.target_buildid} is newer than installed ${game.buildid}`}
                  >
                    New build
                  </span>
                )}
              </motion.div>
            );
          })}
        </div>
      )}

    </div>
  );
}
