import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Download,
  ExternalLink,
  Loader2,
  X,
} from 'lucide-react';
import { bridge } from '../lib/bridge';
import { useT } from '../lib/i18n';
import './AppUpdateModal.css';

function formatBytes(bytes) {
  const n = Number(bytes || 0);
  if (!Number.isFinite(n) || n <= 0) return '';
  if (n >= 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  if (n >= 1024) return `${Math.round(n / 1024)} KB`;
  return `${n} B`;
}

export default function AppUpdateModal({ update, onClose }) {
  const t = useT();
  const [installing, setInstalling] = useState(false);
  const [stage, setStage] = useState('idle'); // idle | checking | downloading | installing | restarting | error
  const [percent, setPercent] = useState(0);
  const [downloaded, setDownloaded] = useState(0);
  const [total, setTotal] = useState(0);
  const [errorMsg, setErrorMsg] = useState('');

  useEffect(() => {
    setInstalling(false);
    setStage('idle');
    setPercent(0);
    setDownloaded(0);
    setTotal(Number(update?.asset_size || 0));
    setErrorMsg('');
  }, [update?.latest]);

  useEffect(() => {
    if (!update) return undefined;

    const unsubProg = bridge.on('task_progress', (raw) => {
      try {
        const evt = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (evt?.task !== 'app_update_install') return;
        setInstalling(true);
        setStage(evt.stage || 'downloading');
        if (Number.isFinite(Number(evt.percent))) {
          setPercent(Math.max(0, Math.min(100, Number(evt.percent))));
        }
        if (Number.isFinite(Number(evt.downloaded))) setDownloaded(Number(evt.downloaded));
        if (Number.isFinite(Number(evt.total)) && Number(evt.total) > 0) setTotal(Number(evt.total));
      } catch { /* ignore */ }
    });

    const unsubDone = bridge.on('task_finished', (raw) => {
      try {
        const evt = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (evt?.task !== 'app_update_install') return;
        if (evt.success) {
          setStage('restarting');
          setPercent(100);
          setInstalling(true);
        } else {
          setInstalling(false);
          setStage('error');
          setErrorMsg(evt.message || t('update.errorGeneric', 'Aktualizacja nie powiodła się.'));
        }
      } catch { /* ignore */ }
    });

    return () => {
      unsubProg?.();
      unsubDone?.();
    };
  }, [update, t]);

  if (!update) return null;

  const canAutoInstall = Boolean(update.can_auto_install);
  const busy = installing && stage !== 'error';
  const sizeLabel = formatBytes(total || update.asset_size);

  const stageLabel = (() => {
    if (stage === 'checking') return t('update.stageChecking', 'Sprawdzanie paczki…');
    if (stage === 'downloading') return t('update.stageDownloading', 'Pobieranie aktualizacji…');
    if (stage === 'installing') return t('update.stageInstalling', 'Instalowanie i restartowanie Kraken…');
    if (stage === 'restarting') return t('update.stageRestarting', 'Kraken uruchomi się ponownie za chwilę…');
    return '';
  })();

  const handleInstall = async () => {
    setErrorMsg('');
    setInstalling(true);
    setStage('checking');
    setPercent(2);
    try {
      await bridge.call('install_app_update', '');
    } catch (err) {
      setInstalling(false);
      setStage('error');
      setErrorMsg(String(err?.message || err));
    }
  };

  const handleSkip = async () => {
    try {
      await bridge.call('skip_app_update_version', String(update.latest || ''));
    } catch { /* ignore */ }
    onClose?.();
  };

  const handleOpenRelease = () => {
    if (!update.release_url) return;
    try {
      bridge.call('open_url', String(update.release_url));
    } catch { /* ignore */ }
  };

  return (
    <div className="aum-backdrop" onClick={busy ? undefined : onClose}>
      <div className="aum-card" onClick={(e) => e.stopPropagation()}>
        <div className="aum-header">
          <div className="aum-icon">
            <Download size={20} />
          </div>
          <div className="aum-title-wrap">
            <h3>{t('update.title', 'Dostępna nowa wersja Kraken')}</h3>
            <div className="aum-versions">
              <span className="aum-pill">{update.current || '?'}</span>
              <ArrowRight size={12} />
              <span className="aum-pill aum-pill-new">{update.latest || '?'}</span>
              {sizeLabel ? <span>• {sizeLabel}</span> : null}
            </div>
          </div>
          <button
            type="button"
            className="aum-close"
            disabled={busy}
            onClick={onClose}
            aria-label={t('common.close', 'Zamknij')}
          >
            <X size={16} />
          </button>
        </div>

        <div className="aum-notes">
          {update.notes?.trim() || t('update.noNotes', 'Brak opisu zmian dla tej wersji.')}
        </div>

        {busy ? (
          <div className="aum-progress-box">
            <div className="aum-progress-top">
              <span>{stageLabel}</span>
              <span>{percent}%</span>
            </div>
            <div className="aum-progress-track">
              <div className="aum-progress-fill" style={{ width: `${percent}%` }} />
            </div>
            {downloaded > 0 ? (
              <div className="aum-progress-meta">
                {formatBytes(downloaded)}{total > 0 ? ` / ${formatBytes(total)}` : ''}
              </div>
            ) : null}
          </div>
        ) : (
          <p className="aum-hint">
            {canAutoInstall
              ? t('update.silentHint', 'Instalacja przebiegnie w całości w tle bez kreatora. Kraken zrestartuje się automatycznie.')
              : t('update.manualHint', 'Automatyczna instalacja działa w zbudowanej wersji Windows (.exe). Możesz pobrać wydanie z GitHuba.')}
          </p>
        )}

        {errorMsg ? (
          <div className="aum-error">
            <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: 1 }} />
            <span>{errorMsg}</span>
          </div>
        ) : null}

        <div className="aum-actions">
          <button
            type="button"
            className="aum-btn aum-btn-ghost"
            disabled={busy}
            onClick={handleSkip}
          >
            {t('update.skip', 'Pomiń tę wersję')}
          </button>
          <div className="aum-actions-right">
            <button
              type="button"
              className="aum-btn aum-btn-secondary"
              disabled={busy}
              onClick={onClose}
            >
              {t('update.later', 'Później')}
            </button>
            {canAutoInstall ? (
              <button
                type="button"
                className="aum-btn aum-btn-primary"
                disabled={busy}
                onClick={handleInstall}
              >
                {busy ? <Loader2 size={14} className="aum-spin" /> : <Download size={14} />}
                {busy
                  ? t('update.installingBtn', 'Aktualizowanie…')
                  : stage === 'error'
                    ? t('common.retry', 'Spróbuj ponownie')
                    : t('update.installNow', 'Zainstaluj teraz')}
              </button>
            ) : (
              <button
                type="button"
                className="aum-btn aum-btn-primary"
                disabled={!update.release_url}
                onClick={handleOpenRelease}
              >
                <ExternalLink size={14} />
                {t('update.openRelease', 'Otwórz wydanie')}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
