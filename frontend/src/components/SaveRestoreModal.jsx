import React, { useState } from 'react';
import { Cloud, Loader2 } from 'lucide-react';
import { bridge } from '../lib/bridge';
import './SaveRestoreModal.css';

export default function SaveRestoreModal({ offer, busy, onRestore, onSkip, onClose }) {
  if (!offer) return null;
  return (
    <div className="srm-backdrop" onClick={onClose}>
      <div className="srm-card" onClick={(e) => e.stopPropagation()}>
        <Cloud size={22} />
        <h3>Przywrócić zapis?</h3>
        <p>
          <strong>{offer.name}</strong> jest zainstalowana, ale lokalnie nie ma plików zapisu.
          Na Google Drive jest kopia{offer.backed_up_at ? ` z ${offer.backed_up_at}` : ''}.
        </p>
        <div className="srm-actions">
          <button type="button" className="srm-skip" disabled={busy} onClick={onSkip}>
            Pomiń
          </button>
          <button type="button" className="srm-go" disabled={busy} onClick={onRestore}>
            {busy ? <Loader2 size={14} className="spin" /> : null}
            Przywróć zapis
          </button>
        </div>
      </div>
    </div>
  );
}

export function useSaveRestoreOffers() {
  const [offers, setOffers] = useState([]);
  const [busy, setBusy] = useState(false);

  const refresh = async () => {
    try {
      const res = await bridge.invokeAsync('list_save_restore_offers', [], 'save_restore_offers', null, 120000);
      const rows = Array.isArray(res?.offers) ? res.offers : [];
      setOffers(rows);
    } catch {
      setOffers([]);
    }
  };

  const current = offers[0] || null;

  const skip = async () => {
    if (!current) return;
    try {
      await bridge.call('dismiss_save_restore', String(current.app_id), String(current.backed_up_at || ''));
    } catch { /* ignore */ }
    setOffers((rows) => rows.slice(1));
  };

  const restore = async () => {
    if (!current) return;
    setBusy(true);
    try {
      const res = await bridge.invokeAsync(
        'restore_game_saves',
        [String(current.app_id), current.name || '', JSON.stringify(current.entry || {})],
        'restore_game_saves',
        String(current.app_id),
        180000,
      );
      if (res?.success !== false) setOffers((rows) => rows.slice(1));
    } finally {
      setBusy(false);
    }
  };

  return { current, busy, refresh, skip, restore, close: skip };
}
