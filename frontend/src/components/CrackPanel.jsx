import React, { useState, useEffect } from 'react';
import { motion } from 'framer-motion';
import {
  ShieldAlert, ShieldCheck, ShieldX, Download,
  RefreshCw, ArrowDownToLine, CheckCircle, AlertTriangle, ExternalLink, MessagesSquare,
  Search,
} from 'lucide-react';
import { bridge } from '../lib/bridge';
import { DRM_ENTRIES, drmCardsFor, isDenuvoRemoved, isSteamEnough } from '../data/drmEncyclopedia';
import './CrackPanel.css';

const DRM_COLORS = {
  'Denuvo': 'red',
  'Denuvo removed by developer': 'green',
  'Steam DRM': 'yellow',
  'EAC': 'orange',
  'BattleEye': 'orange',
  'None': 'green',
  'Digital.ai (Arxan) + Rockstar Games Launcher': 'orange',
  'Digital.ai (Arxan)': 'orange',
  'Arxan': 'orange',
};

function mainCsRinThread(crackInfo) {
  const urls = [...(crackInfo?.source_crack || [])].filter(Boolean);
  const rin = urls.find((url) => /cs\.rin\.ru/i.test(url));
  if (!rin) return urls[0] || '';
  try {
    const parsed = new URL(rin);
    const topic = parsed.searchParams.get('t');
    if (topic) return `https://cs.rin.ru/forum/viewtopic.php?t=${topic}`;
  } catch { /* fall through */ }
  return rin.split('#')[0];
}

function statusLabel({ isDrmFree, isSteamDrm, sceneExists, denuvoRemoved, playable, stale, forBuild }) {
  if (playable) return { text: 'Ready to play', kind: 'drmfree' };
  if (stale) return { text: 'Crack stale', kind: 'uncracked' };
  if (denuvoRemoved) return { text: 'Removed by developer', kind: 'removed' };
  if (isDrmFree) return { text: 'DRM-Free', kind: 'drmfree' };
  if (isSteamDrm) return { text: 'Steam DRM', kind: 'steamdrm' };
  if (forBuild) return { text: 'Pack for this build', kind: 'cracked' };
  if (sceneExists) return { text: 'Scene release exists', kind: 'cracked' };
  return { text: 'No scene file', kind: 'uncracked' };
}

export default function CrackPanel({ crackInfo, game, currentBuild, onDowngrade }) {
  const [downloading, setDownloading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [status, setStatus] = useState('');
  const [done, setDone] = useState(false);
  const [error, setError] = useState('');
  const [savedPath, setSavedPath] = useState('');
  const [preview, setPreview] = useState(null);
  const [oversized, setOversized] = useState(null);
  const [conflict, setConflict] = useState(null);
  const [hashCheck, setHashCheck] = useState(null);
  const [candidates, setCandidates] = useState([]);
  const [cookieMsg, setCookieMsg] = useState('');
  const [sceneMeta, setSceneMeta] = useState(null);
  const [resolving, setResolving] = useState(false);
  const [selectedHref, setSelectedHref] = useState('');

  const appId = String(game?.app_id || '');
  const gameName = game?.name || '';

  useEffect(() => {
    const unsubProg = bridge.on('download_progress', (raw) => {
      try {
        const payload = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (String(payload.app_id) !== appId) return;
        if (payload.progress != null) setProgress(payload.progress);
        if (payload.status) setStatus(payload.status);
      } catch { /* ignore */ }
    });
    const unsubTask = bridge.on('task_finished', (raw) => {
      try {
        const payload = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (payload.task === 'crack_resolve' && String(payload.app_id) === appId) {
          setResolving(false);
          setDownloading(false);
          setCandidates(payload.candidates || []);
          setSceneMeta(payload.scene || null);
          const cookie = payload.cookie || {};
          setCookieMsg(cookie.ok ? '' : (cookie.msg || payload.message || ''));
          if (payload.success || cookie.ok === false) setError('');
          else setError(payload.message || 'Resolver found nothing.');
          setStatus(payload.message || '');
          if (payload.success) {
            const first = (payload.candidates || []).find((item) => item?.href);
            if (first?.href) setSelectedHref(first.href);
            bridge.call('get_crack_status', appId, gameName);
          }
          return;
        }
        if (payload.task !== 'crack_apply' && payload.task !== 'crack_rollback') return;
        if (String(payload.app_id) !== appId) return;
        setDownloading(false);
        if (payload.code === 'preview') {
          setPreview(payload.preview || null);
          setConflict(payload.conflict || payload.preview?.conflict || null);
          setHashCheck(payload.hash_check || null);
          setOversized(payload.size_mb && payload.limit_mb && payload.size_mb >= payload.limit_mb
            ? { size_mb: payload.size_mb, limit_mb: payload.limit_mb } : null);
          setError('');
          setStatus(payload.message || 'Preview ready');
          return;
        }
        if (payload.code === 'oversized') {
          setOversized({ size_mb: payload.size_mb, limit_mb: payload.limit_mb, file: payload.saved_file });
          setSavedPath(payload.saved_path || '');
          setError(payload.message || 'File is larger than the crack-pack limit.');
          return;
        }
        if (payload.success) {
          setDone(true);
          setError('');
          setProgress(100);
          setSavedPath(payload.saved_path || payload.message || '');
          setConflict(payload.conflict || null);
          bridge.call('get_crack_status', appId, gameName);
        } else {
          setError(payload.message || 'Crack download failed.');
          setHashCheck(payload.hash_check || null);
          setConflict(payload.conflict || null);
        }
      } catch { /* ignore */ }
    });
    return () => {
      unsubProg?.();
      unsubTask?.();
    };
  }, [appId, gameName]);

  useEffect(() => {
    setCandidates([]);
    setCookieMsg('');
    setSceneMeta(null);
    setResolving(false);
    setSelectedHref('');
  }, [appId]);

  if (!crackInfo) return null;

  const rawProtection = crackInfo.protection || crackInfo.drm || '';
  const protection = /^(tbd|tba|n\/?a|unknown|none)?$/i.test(String(rawProtection).trim())
    ? 'Steam DRM'
    : rawProtection;
  const denuvoRemoved = isDenuvoRemoved(protection, crackInfo);
  const drmColor = DRM_COLORS[protection]
    || (denuvoRemoved ? 'green'
      : String(protection).toLowerCase().includes('denuvo') ? 'red'
      : /arxan|digital\.ai|rockstar/i.test(protection) ? 'orange' : 'muted');
  const requiredBuild = crackInfo.required_build || crackInfo.crack_buildid || '';
  const latestBuild = crackInfo.latest_buildid || '';
  const needsDowngrade = requiredBuild && currentBuild && String(currentBuild) !== String(requiredBuild);
  const crackBehindLatest = requiredBuild && latestBuild && String(requiredBuild) !== String(latestBuild);
  const catalogHref = Boolean(crackInfo.can_install || crackInfo.fix?.href);
  const hrefForInstalled = crackInfo.can_install_this_build ?? catalogHref;
  const canInstall = catalogHref;
  const isDrmFree = /none|drm-free|drm free/i.test(protection) || crackInfo.status_key === 'drm-free';
  const isSteamDrm = denuvoRemoved || isSteamEnough(protection, crackInfo);
  const sceneExists = Boolean(crackInfo.scene_release_exists || crackInfo.cracked || catalogHref);
  const forBuild = Boolean(crackInfo.crack_for_your_build || hrefForInstalled);
  const playable = Boolean(crackInfo.playable_now);
  const stale = Boolean(crackInfo.crack_stale);
  const applied = Boolean(crackInfo.crack_applied);
  const signal = crackInfo.crack_signal || {};
  const drmCards = denuvoRemoved
    ? [DRM_ENTRIES.denuvo_removed, ...drmCardsFor(protection).filter((card) => card.id !== 'denuvo' && card.id !== 'denuvo_removed')]
    : isDrmFree ? [DRM_ENTRIES.drmfree] : drmCardsFor(protection);
  const primaryCard = drmCards.find((card) => card.id !== 'steam')
    || drmCards[0]
    || (isSteamDrm ? DRM_ENTRIES.steam : null);
  const extraCards = drmCards.filter((card) => card !== primaryCard);
  const threadUrl = mainCsRinThread(crackInfo);
  const badge = statusLabel({ isDrmFree, isSteamDrm, sceneExists, denuvoRemoved, playable, stale, forBuild });
  const scene = crackInfo.scene_group || crackInfo.crack_source;

  const showDownload = !done && !isSteamDrm && !denuvoRemoved && (
    currentBuild ? Boolean(hrefForInstalled) || (catalogHref && needsDowngrade) : catalogHref
  );

  const handleInstall = () => {
    if (!showDownload) return;
    setDownloading(true);
    setDone(false);
    setError('');
    setProgress(8);
    setSavedPath('');
    setPreview(null);
    setStatus('Looking up crack…');
    bridge.call('apply_game_crack', appId, gameName, selectedHref || '');
  };

  const handlePreview = () => {
    setDownloading(true);
    setError('');
    setStatus('Listing pack files…');
    bridge.call('preview_crack_apply', appId, gameName, selectedHref || '');
  };

  const handleApply = (forceLarge = false) => {
    setDownloading(true);
    setError('');
    setStatus('Applying into game folder…');
    bridge.call('commit_crack_apply', JSON.stringify({
      app_id: appId,
      game_name: gameName,
      href: selectedHref || '',
      force_large: forceLarge,
      pin: true,
    }));
  };

  const handleRollback = () => {
    setStatus('Restoring backup…');
    bridge.call('rollback_crack_apply', appId);
  };

  const handlePin = (pinned) => {
    bridge.call('pin_crack_build', appId, pinned);
  };

  const handleResolve = () => {
    setResolving(true);
    setDownloading(true);
    setError('');
    setCookieMsg('');
    setStatus('Searching cs.rin.ru by appid / build…');
    bridge.call('resolve_crack_pack', appId, gameName);
  };

  const handleUseCandidate = (href) => {
    setSelectedHref(href || '');
    setDownloading(true);
    setError('');
    setStatus('Previewing selected pack…');
    bridge.call('preview_crack_apply', appId, gameName, href);
  };

  return (
    <motion.div
      className={`crack-panel drm-${drmColor}`}
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25 }}
    >
      <div className="crack-top">
        <div className="crack-drm-tag">
          {isDrmFree || sceneExists || isSteamDrm || denuvoRemoved || playable ? <ShieldCheck size={16} /> : <ShieldAlert size={16} />}
          <span>{denuvoRemoved ? 'Denuvo removed by developer' : isDrmFree ? 'DRM-Free' : protection}</span>
        </div>
        <div className="crack-top-chips">
          {scene && <span className="crack-chip">{scene}</span>}
          {crackInfo.crack_date && <span className="crack-chip">{crackInfo.crack_date}</span>}
          {crackInfo.days && <span className="crack-chip">{crackInfo.days}</span>}
          <span className={`crack-status-badge ${badge.kind}`}>{badge.text}</span>
        </div>
      </div>

      {signal?.kind && signal.kind !== 'unrelated' && (
        <p className="crack-muted crack-signal">
          r/CrackWatch is a rumor, not a pack.
          {signal.kind === 'request'
            ? ' This is a request — not a release.'
            : signal.kind === 'denuvo_removed'
              ? ' Post says the publisher removed Denuvo — that is not a crack file.'
              : signal.repack
                ? ' A repack was mentioned. That does not mean Kraken has a file.'
                : signal.stale
                  ? ` Post from ${signal.as_of || 'earlier'} is older than 90 days.`
                  : ` Crack reported ${signal.age_days != null ? `${signal.age_days} day(s) ago` : (signal.as_of || '')}.`}
          {' '}This never unlocks Apply.
          {signal.watchlisted ? ' Added to the watchlist.' : ''}
          {signal.url ? (
            <>
              {' '}
              <button type="button" className="crack-inline-link" onClick={() => bridge.call('open_url', signal.url)}>
                Open post <ExternalLink size={11} />
              </button>
            </>
          ) : null}
        </p>
      )}

      {denuvoRemoved && (scene || requiredBuild) && (
        <p className="crack-muted">
          Historical scene pack{scene ? ` (${scene})` : ''}{requiredBuild ? ` · build ${requiredBuild}` : ''} is not a current requirement.
          Publisher removed Denuvo — ready path is LumaCore + Lua.
        </p>
      )}

      {primaryCard && (
        <section className={`crack-hero drm-card-${primaryCard.id}`}>
          <div className="crack-hero-copy">
            <span className="drm-card-kicker">{primaryCard.category}</span>
            <h3 className="drm-card-title">{primaryCard.name}</h3>
            <p className="drm-card-blurb">{primaryCard.blurb}</p>
            {extraCards.length > 0 && (
              <div className="crack-extra-drm">
                {extraCards.map((card) => (
                  <span key={card.id} className="crack-chip">+ {card.name}</span>
                ))}
              </div>
            )}
          </div>
          {primaryCard.logo && (
            <div className="crack-hero-logo" aria-hidden="true">
              <img src={primaryCard.logo} alt="" className="drm-card-logo" />
            </div>
          )}
        </section>
      )}

      <div className="crack-actions">
        {threadUrl && (
          <button
            type="button"
            className="crack-link-btn"
            onClick={() => bridge.call('open_url', threadUrl)}
          >
            <MessagesSquare size={14} />
            cs.rin.ru thread
            <ExternalLink size={12} />
          </button>
        )}
        {!isSteamDrm && !denuvoRemoved && !isDrmFree && (
          <button
            type="button"
            className="crack-download-btn"
            onClick={handleResolve}
            disabled={downloading || resolving}
          >
            {resolving
              ? <><RefreshCw size={14} className="spin" /> Searching…</>
              : <><Search size={14} /> Search pack for this build</>}
          </button>
        )}

        {showDownload && (
          <button
            type="button"
            className="crack-download-btn"
            onClick={handleInstall}
            disabled={downloading}
          >
            {downloading
              ? <><RefreshCw size={14} className="spin" /> {status || 'Downloading…'}</>
              : <><Download size={14} /> Download{requiredBuild ? ` · ${requiredBuild}` : ''}</>}
          </button>
        )}
        {(showDownload || done || savedPath) && crackInfo.installed && (
          <button
            type="button"
            className="crack-link-btn"
            onClick={handlePreview}
            disabled={downloading}
          >
            Preview files
          </button>
        )}
        {(preview || done || savedPath) && crackInfo.installed && !applied && (
          <button
            type="button"
            className="crack-download-btn"
            onClick={() => handleApply(Boolean(oversized))}
            disabled={downloading}
          >
            Apply to game folder
          </button>
        )}
        {applied && (
          <button type="button" className="crack-link-btn" onClick={handleRollback}>
            Rollback
          </button>
        )}
        {applied && (
          <button
            type="button"
            className="crack-link-btn"
            onClick={() => handlePin(!crackInfo.pinned)}
          >
            {crackInfo.pinned ? 'Unpin build' : 'Pin this build'}
          </button>
        )}
        {done && (
          <div className="crack-success">
            <CheckCircle size={15} />
            <span>
              {applied
                ? 'Applied into the game folder. Backup zip is in Kraken/crack_backups.'
                : 'Saved in the Kraken cracks folder. Preview, then apply into the game folder.'}
            </span>
            {savedPath && (
              <button
                type="button"
                className="crack-open-folder"
                onClick={() => bridge.call('open_local_path', savedPath)}
              >
                Open folder
              </button>
            )}
          </div>
        )}
      </div>

      {cookieMsg && (
        <div className="crack-note">
          <AlertTriangle size={12} /> {cookieMsg}
        </div>
      )}
      {sceneMeta?.releases?.length > 0 && (
        <p className="crack-muted">
          srrdb: {sceneMeta.releases.slice(0, 3).map((r) => r.release).join(' · ')}
        </p>
      )}
      {candidates.length > 0 && (
        <div className="crack-note crack-candidates">
          Ranked packs (attachments first, then hosters). This is a local cache — not written to Ship-hold.
          <ul className="crack-preview-list">
            {candidates.slice(0, 8).map((item) => (
              <li key={item.href} className={item.href === selectedHref ? 'is-selected' : ''}>
                <code>{item.filename || item.href}</code>
                {item.buildid ? ` · build ${item.buildid}` : ''}
                {item.kind === 'attachment' ? ' · attachment' : ''}
                {item.confidence != null ? ` · ${item.confidence}%` : ''}
                {item.href === selectedHref ? ' · selected' : ''}
                <button
                  type="button"
                  className="crack-open-folder"
                  onClick={() => handleUseCandidate(item.href)}
                  disabled={downloading}
                >
                  {item.href === selectedHref ? 'Selected' : 'Use'}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {preview?.files?.length > 0 && (
        <div className="crack-note">
          Dry-run: {preview.files.length} files, {preview.overwrite_count || 0} overwrites.
          <ul className="crack-preview-list">
            {preview.files.slice(0, 12).map((f) => (
              <li key={f.path}><code>{f.path}</code>{f.overwrites ? ' (overwrite)' : ''}</li>
            ))}
          </ul>
        </div>
      )}
      {oversized && (
        <div className="crack-note">
          <AlertTriangle size={12} />
          File is {oversized.size_mb} MB (limit {oversized.limit_mb} MB). Confirm only if this is really a crack pack, not a full dump.
        </div>
      )}
      {conflict && (
        <div className="crack-note">
          <AlertTriangle size={12} /> {conflict.message}
        </div>
      )}
      {hashCheck?.build_mismatch && (
        <div className="crack-note">
          <AlertTriangle size={12} />
          Installed exe hashes do not match this pack — it is for another build.
        </div>
      )}
      {canInstall && !applied && (
        <div className="crack-note">
          <AlertTriangle size={12} />
          Download keeps the archive in Kraken. Apply writes it into the game folder with a zip backup.
        </div>
      )}
      {downloading && (
        <div className="crack-progress">
          <div className="crack-progress-bar" style={{ width: `${progress}%` }} />
          <span>{progress}%</span>
        </div>
      )}
      {error && <div className="crack-note"><AlertTriangle size={12} /> {error}</div>}

      {(latestBuild || requiredBuild || currentBuild) && (
        <div className="crack-versions">
          <div className="crack-version-cell">
            <span>Steam latest</span>
            <code>{latestBuild || '—'}</code>
          </div>
          <div className="crack-version-cell">
            <span>Crack for</span>
            <code>{requiredBuild || '—'}</code>
          </div>
          <div className="crack-version-cell">
            <span>Installed</span>
            <code>{currentBuild || '—'}</code>
          </div>
        </div>
      )}

      {requiredBuild && (
        <div className={`crack-build-status ${needsDowngrade || crackBehindLatest ? 'needs-downgrade' : 'ok'}`}>
          {needsDowngrade ? (
            <>
              <AlertTriangle size={13} />
              <span>Crack is for Steam build <code>{requiredBuild}</code> (installed: <code>{currentBuild || '?'}</code>)</span>
              <button type="button" className="crack-downgrade-btn" onClick={() => onDowngrade?.(requiredBuild)}>
                <ArrowDownToLine size={12} /> Download that build
              </button>
            </>
          ) : crackBehindLatest ? (
            <>
              <AlertTriangle size={13} />
              <span>Crack targets <code>{requiredBuild}</code>, Steam latest is <code>{latestBuild}</code></span>
              <button type="button" className="crack-downgrade-btn" onClick={() => onDowngrade?.(requiredBuild)}>
                <ArrowDownToLine size={12} /> Get crack build
              </button>
            </>
          ) : (
            <>
              <CheckCircle size={13} />
              <span>Targets build <code>{requiredBuild}</code>{currentBuild ? ' — matches installed' : latestBuild ? ' — matches Steam latest' : ''}</span>
            </>
          )}
        </div>
      )}

      {!canInstall && !done && sceneExists && !isSteamDrm && !isDrmFree && !denuvoRemoved && (
        <p className="crack-muted">A scene release exists, but the catalog has no file for this build. Use the cs.rin.ru thread if it is listed.</p>
      )}
      {!canInstall && !sceneExists && !isDrmFree && !isSteamDrm && !denuvoRemoved && (
        <div className="crack-uncracked-msg">
          <ShieldX size={22} />
          <p>
            Protected by <strong>{protection}</strong>. No extra file is listed — this will not launch.
            {/denuvo/i.test(protection) ? ' Do not download hypervisor packs; Kraken will not install them.' : ''}
          </p>
        </div>
      )}
      {denuvoRemoved && (
        <p className="crack-muted">
          The publisher removed Denuvo in a later official update. Stay on the current Steam build —
          LumaCore / a native Steam install is enough. No extra crack file needed.
        </p>
      )}
      {isSteamDrm && !denuvoRemoved && (
        <p className="crack-muted">Standard Steam DRM — LumaCore / a native Steam install is enough. No extra crack file needed.</p>
      )}
    </motion.div>
  );
}
