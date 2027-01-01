import { useEffect, useState } from 'react';
import { Pause, Play, X, Download, ChevronUp, ChevronDown, AlertCircle } from 'lucide-react';
import { bridge } from '../lib/bridge';
import { useAppStore } from '../store/useAppStore';
import { useT } from '../lib/i18n';
import './DownloadBar.css';

export default function DownloadBar() {
  const t = useT();
  const sidebarCollapsed = useAppStore(s => s.sidebarCollapsed);
  const manifestJobs = useAppStore(s => s.manifestJobs);
  const [state, setState] = useState({ items: [], paused: false });
  const [drawerOpen, setDrawerOpen] = useState(false);

  useEffect(() => {
    const apply = (raw) => {
      try {
        const data = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (data && Array.isArray(data.items)) setState(data);
      } catch { /* ignore */ }
    };
    const unsub = bridge.on('download_queue_state', apply);
    let cancelled = false;
    bridge.ready.then(async () => {
      try {
        const snap = await bridge.call('download_queue_get_state');
        if (!cancelled) apply(snap);
      } catch { /* ignore */ }
    });
    return () => {
      cancelled = true;
      unsub?.();
    };
  }, []);

  useEffect(() => {
    if (!drawerOpen) return undefined;
    const onKey = (e) => {
      if (e.key === 'Escape') setDrawerOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [drawerOpen]);

  const activeQueue = (state.items || []).filter(i => i.state === 'queued' || i.state === 'downloading');
  const activeJobs = Object.values(manifestJobs || {}).filter(j => j.active || j.error);
  const totalCount = activeQueue.length + activeJobs.filter(j => j.active).length;

  if (!totalCount && !state.paused && !activeJobs.some(j => j.error)) return null;

  const current = activeQueue.find(i => i.state === 'downloading') || activeQueue[0];
  const currentJob = activeJobs.find(j => j.active) || activeJobs[0];
  const title = current?.name || (currentJob ? `App ${currentJob.app_id}` : t('dl.title'));
  const statusLabel = state.paused
    ? t('dl.paused')
    : current?.state === 'downloading'
      ? t('dl.downloading')
      : currentJob?.status || t('dl.queued');

  return (
    <div className={`dl-host ${sidebarCollapsed ? 'is-mini' : ''}`}>
      {drawerOpen && (
        <div className="dl-drawer" role="region" aria-label={t('dl.title')}>
          <div className="dl-drawer-head">
            <strong>{t('dl.title')} ({activeQueue.length + activeJobs.length})</strong>
            <button type="button" onClick={() => setDrawerOpen(false)} aria-label={t('common.close')}>
              <X size={14} />
            </button>
          </div>
          <div className="dl-drawer-body">
            {activeQueue.length === 0 && activeJobs.length === 0 ? (
              <div className="dl-drawer-empty">{t('dl.empty')}</div>
            ) : (
              <>
                {activeQueue.map((item) => (
                  <div key={item.id} className="dl-row">
                    <div className="dl-row-copy">
                      <span className="dl-row-title">{item.name || item.id}</span>
                      <span className="dl-row-sub">
                        {item.state === 'downloading' ? t('dl.downloading') : t('dl.queued')}
                      </span>
                    </div>
                    <button
                      type="button"
                      title={t('dl.remove')}
                      onClick={() => bridge.call('download_queue_remove', item.id)}
                    >
                      <X size={13} />
                    </button>
                  </div>
                ))}
                {activeJobs.map((job) => (
                  <div key={`job-${job.app_id}`} className={`dl-row ${job.error ? 'is-error' : ''}`}>
                    <div className="dl-row-copy">
                      <span className="dl-row-title mono">
                        {job.error && <AlertCircle size={12} />} App {job.app_id}
                      </span>
                      <span className="dl-row-sub">{job.status || (job.active ? t('dl.downloading') : '')}</span>
                      {Number.isFinite(job.progress) && job.progress > 0 && job.progress < 100 && (
                        <div className="dl-progress">
                          <div className="dl-progress-fill" style={{ width: `${Math.min(100, job.progress)}%` }} />
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </>
            )}
          </div>
        </div>
      )}

      <div className="dl-bar">
        <Download size={14} className="dl-icon" />
        <div className="dl-bar-copy">
          <strong>{title}</strong>
          <span>
            {statusLabel}
            {totalCount > 1 ? ` · ${totalCount} ${t('dl.inQueue')}` : ''}
          </span>
        </div>
        <button
          type="button"
          title={t('dl.details')}
          onClick={() => setDrawerOpen((v) => !v)}
        >
          {drawerOpen ? <ChevronDown size={14} /> : <ChevronUp size={14} />}
        </button>
        {activeQueue.length > 0 && (
          <button
            type="button"
            title={state.paused ? t('dl.resume') : t('dl.pause')}
            onClick={() => {
              if (state.paused) bridge.call('download_queue_resume');
              else bridge.call('download_queue_pause');
            }}
          >
            {state.paused ? <Play size={14} /> : <Pause size={14} />}
          </button>
        )}
        {current?.id && (
          <button
            type="button"
            title={t('dl.remove')}
            onClick={() => bridge.call('download_queue_remove', current.id)}
          >
            <X size={14} />
          </button>
        )}
      </div>
    </div>
  );
}
