import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Cloud, FolderOpen, RefreshCw, Search, UploadCloud } from 'lucide-react';
import { bridge } from '../lib/bridge';
import { useAppStore } from '../store/useAppStore';
import { useT } from '../lib/i18n';
import './CloudSaves.css';

function parseJson(raw, fallback) {
  if (!raw) return fallback;
  if (typeof raw === 'object') return raw;
  try { return JSON.parse(raw); } catch { return fallback; }
}

function formatBytes(n) {
  const v = Number(n) || 0;
  if (v < 1024) return `${v} B`;
  if (v < 1024 * 1024) return `${(v / 1024).toFixed(1)} KB`;
  return `${(v / (1024 * 1024)).toFixed(1)} MB`;
}

function kindLabel(kind) {
  return {
    steam: 'Steam',
    ludusavi: 'Manifest',
    custom: 'Wskazany',
    emu: 'Emu',
    heuristic: 'Wykryty',
  }[kind] || kind;
}

export default function CloudSaves() {
  const t = useT();
  const games = useAppStore((s) => s.games);
  const [gdrive, setGdrive] = useState({ available: false, connected: false, email: '' });
  const [enabled, setEnabled] = useState({});
  const [gdriveBusy, setGdriveBusy] = useState(false);
  const [syncBusy, setSyncBusy] = useState(false);
  const [query, setQuery] = useState('');
  const [details, setDetails] = useState({});
  const [rowBusy, setRowBusy] = useState('');
  const [note, setNote] = useState('');

  const loadState = useCallback(async () => {
    try {
      const raw = await bridge.call('get_save_sync_state');
      const data = parseJson(raw, {});
      setGdrive(data.gdrive || {});
      setEnabled(data.enabled || {});
    } catch {
      setGdrive({ available: false, connected: false, email: '' });
    }
  }, []);

  const loadGame = useCallback(async (appId, name) => {
    try {
      const raw = await bridge.call('detect_game_saves', String(appId), name || '');
      const data = parseJson(raw, {});
      setDetails((prev) => ({ ...prev, [String(appId)]: data }));
    } catch { /* ignore */ }
  }, []);

  useEffect(() => {
    loadState();
    const unsub = bridge.on('task_progress', (raw) => {
      try {
        const payload = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (payload?.task === 'save_sync' && payload.status) setNote(String(payload.status));
      } catch { /* ignore */ }
    });
    return unsub;
  }, [loadState]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    const rows = (games || []).filter((g) => g.installed || g.path);
    const filtered = q
      ? rows.filter((g) => `${g.name} ${g.app_id}`.toLowerCase().includes(q))
      : rows;
    return [...filtered].sort((a, b) => {
      const ae = enabled[String(a.app_id)] ? 0 : 1;
      const be = enabled[String(b.app_id)] ? 0 : 1;
      if (ae !== be) return ae - be;
      return String(a.name || '').localeCompare(String(b.name || ''));
    });
  }, [games, query, enabled]);

  const toggleSync = async (game, on) => {
    const id = String(game.app_id);
    setRowBusy(id);
    try {
      const raw = await bridge.call('set_game_save_sync', id, on ? 'true' : 'false');
      const data = parseJson(raw, {});
      setEnabled(data.enabled || { ...enabled, [id]: on });
      if (on) {
        await loadGame(id, game.name);
        await bridge.invokeAsync('backup_game_saves', [id, game.name || ''], 'backup_game_saves', id, 180000);
      }
    } finally {
      setRowBusy('');
    }
  };

  const pickFolder = async (game) => {
    const id = String(game.app_id);
    try {
      const path = await bridge.call('open_file_dialog');
      if (!path) return;
      await bridge.call('set_custom_save_path', id, String(path));
      await loadGame(id, game.name);
      if (enabled[id]) {
        await bridge.invokeAsync('backup_game_saves', [id, game.name || ''], 'backup_game_saves', id, 180000);
      }
    } catch { /* ignore */ }
  };

  const syncNow = async () => {
    setSyncBusy(true);
    setNote('Wrzucam zapisy na Drive…');
    try {
      const res = await bridge.invokeAsync('run_save_sync', [], 'save_sync', null, 300000);
      setNote(res?.message || res?.msg || 'Gotowe.');
    } catch (e) {
      setNote(String(e?.message || e));
    } finally {
      setSyncBusy(false);
    }
  };

  return (
    <div className="cloudsaves-page">
      <div className="cloudsaves-header">
        <div className="header-title">
          <Cloud size={28} className="icon-accent" />
          <h2>Cloud Saves</h2>
        </div>
        <p>
          Włącz sync przy grze — przy starcie Krakena kopia idzie na Google Drive.
          Jak zainstalujesz tytuł, w który grałeś wcześniej, Kraken zapyta czy przywrócić zapis.
        </p>
      </div>

      <div className="cs-gdrive">
        <div>
          <strong>Google Drive</strong>
          <span>
            {!gdrive.available
              ? 'Niedostępne w tej paczce.'
              : gdrive.connected
                ? `Połączono${gdrive.email ? ` jako ${gdrive.email}` : ''}. Sync przy starcie dla włączonych gier.`
                : 'Niepołączone — włączone gry zostają tylko jako kopia lokalna.'}
          </span>
        </div>
        <div className="cs-gdrive-actions">
          {gdrive.available && !gdrive.connected ? (
            <button
              type="button"
              className="cs-btn backup"
              disabled={gdriveBusy}
              onClick={async () => {
                setGdriveBusy(true);
                try {
                  await bridge.invokeAsync('gdrive_authorize', [], 'gdrive_authorize', null, 180000);
                  await loadState();
                } finally {
                  setGdriveBusy(false);
                }
              }}
            >
              {gdriveBusy ? <RefreshCw size={14} className="spin" /> : <Cloud size={14} />}
              Połącz Google Drive
            </button>
          ) : null}
          <button
            type="button"
            className="cs-btn restore"
            disabled={syncBusy || !Object.keys(enabled).length}
            onClick={syncNow}
          >
            {syncBusy ? <RefreshCw size={14} className="spin" /> : <UploadCloud size={14} />}
            Sync teraz
          </button>
        </div>
      </div>
      {note ? <p className="cs-note">{note}</p> : null}

      <div className="cs-toolbar">
        <Search size={14} />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Szukaj gry…"
        />
        <span>{Object.keys(enabled).length} z syncem</span>
      </div>

      <div className="cs-game-list">
        {visible.map((g) => {
          const id = String(g.app_id);
          const on = Boolean(enabled[id]);
          const info = details[id];
          const locs = info?.locations || [];
          return (
            <article key={id} className={`cs-game ${on ? 'is-on' : ''}`}>
              <div className="cs-game-main">
                <button
                  type="button"
                  className={`cs-toggle ${on ? 'is-on' : ''}`}
                  disabled={rowBusy === id}
                  onClick={() => toggleSync(g, !on)}
                >
                  <span />
                </button>
                <div>
                  <strong>{g.name}</strong>
                  <span className="cs-game-id">{id}</span>
                </div>
                <button
                  type="button"
                  className="cs-mini"
                  onClick={() => loadGame(id, g.name)}
                >
                  Foldery
                </button>
                <button type="button" className="cs-mini" onClick={() => pickFolder(g)}>
                  <FolderOpen size={13} /> Wskaż
                </button>
              </div>
              {(info || on) && (
                <ul className="cs-paths">
                  {(locs.length ? locs : [{ path: 'Szukam folderów…', kind: '', file_count: 0, exists: false }]).map((loc) => (
                    <li key={loc.path}>
                      <em>{kindLabel(loc.kind)}</em>
                      <code title={loc.path}>{loc.path}</code>
                      <span>
                        {loc.exists
                          ? `${loc.file_count} plików · ${formatBytes(loc.bytes)}`
                          : 'brak na dysku'}
                      </span>
                    </li>
                  ))}
                  {!locs.length && info ? (
                    <li className="is-empty">Nie znalazłem zapisu — wskaż folder (Documents, AppData, Saved Games…).</li>
                  ) : null}
                </ul>
              )}
            </article>
          );
        })}
        {visible.length === 0 ? (
          <div className="ui-empty">
            <strong>{!gdrive.connected && gdrive.available ? t('cloud.emptyTitle') : t('lib.emptyTitle')}</strong>
            <p>{!gdrive.connected && gdrive.available ? t('cloud.emptyDesc') : t('common.noResults')}</p>
          </div>
        ) : null}
      </div>
    </div>
  );
}
