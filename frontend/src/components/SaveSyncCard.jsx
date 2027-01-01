import React, { useEffect, useState } from 'react';
import { Cloud, FolderOpen, Loader2 } from 'lucide-react';
import { bridge } from '../lib/bridge';
import './SaveSyncCard.css';

function parseJson(raw) {
  if (!raw) return {};
  if (typeof raw === 'object') return raw;
  try { return JSON.parse(raw); } catch { return {}; }
}

export default function SaveSyncCard({ appId, gameName }) {
  const [info, setInfo] = useState(null);
  const [busy, setBusy] = useState(false);

  const refresh = async () => {
    if (!appId) return;
    try {
      const raw = await bridge.call('detect_game_saves', String(appId), gameName || '');
      setInfo(parseJson(raw));
    } catch {
      setInfo(null);
    }
  };

  useEffect(() => { refresh(); }, [appId, gameName]);

  if (!appId) return null;
  const on = Boolean(info?.sync);
  const locs = info?.locations || [];
  const files = locs.reduce((n, loc) => n + (Number(loc.file_count) || 0), 0);

  const toggle = async () => {
    setBusy(true);
    try {
      await bridge.call('set_game_save_sync', String(appId), on ? 'false' : 'true');
      if (!on) {
        await bridge.invokeAsync(
          'backup_game_saves',
          [String(appId), gameName || ''],
          'backup_game_saves',
          String(appId),
          180000,
        );
      }
      await refresh();
    } finally {
      setBusy(false);
    }
  };

  const pickFolder = async () => {
    const path = await bridge.call('open_file_dialog');
    if (!path) return;
    await bridge.call('set_custom_save_path', String(appId), String(path));
    await refresh();
  };

  return (
    <section className={`save-sync-card ${on ? 'is-on' : ''}`}>
      <div className="save-sync-row">
        <Cloud size={15} />
        <div>
          <strong>Zapisy na Google Drive</strong>
          <span>
            {on
              ? `Sync włączony${files ? ` · ${files} plików` : ''}. Kopia przy starcie Krakena.`
              : 'Wyłączone. Włącz, jeśli chcesz kopię na Drive.'}
          </span>
        </div>
        <button type="button" className={`save-sync-toggle ${on ? 'is-on' : ''}`} disabled={busy} onClick={toggle}>
          {busy ? <Loader2 size={12} className="spin" /> : <span />}
        </button>
      </div>
      <div className="save-sync-actions">
        <button type="button" onClick={pickFolder}>
          <FolderOpen size={12} /> Wskaż folder zapisu
        </button>
      </div>
    </section>
  );
}
