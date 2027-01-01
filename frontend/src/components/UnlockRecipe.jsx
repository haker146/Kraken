import React, { useEffect, useState } from 'react';
import {
  CheckCircle2, Circle, AlertTriangle, XCircle, ShieldAlert, Download, Loader2, Play,
} from 'lucide-react';
import { bridge } from '../lib/bridge';
import { isDenuvoRemoved, isSteamEnough } from '../data/drmEncyclopedia';
import { useAppStore } from '../store/useAppStore';
import { playViaSteam } from '../lib/libraryActions';
import './UnlockRecipe.css';

function parseJson(raw) {
  if (!raw) return null;
  if (typeof raw === 'object') return raw;
  try { return JSON.parse(raw); } catch { return null; }
}

function Row({ state, title, detail, action }) {
  const Icon = state === 'ok' ? CheckCircle2 : state === 'warn' ? AlertTriangle : state === 'bad' ? XCircle : Circle;
  return (
    <div className={`unlock-row unlock-${state}`}>
      <Icon size={14} />
      <div className="unlock-row-copy">
        <strong>{title}</strong>
        {detail ? <span>{detail}</span> : null}
      </div>
      {action || null}
    </div>
  );
}

export default function UnlockRecipe({
  appId,
  gameName,
  crackInfo,
  currentBuild,
  onDowngrade,
  onOpenCrackTab,
  onFixSmoke,
}) {
  const lumaCore = useAppStore((s) => s.lumaCore);
  const setActivePage = useAppStore((s) => s.setActivePage);
  const [recipe, setRecipe] = useState(null);
  const [playBusy, setPlayBusy] = useState(false);
  const [playNote, setPlayNote] = useState('');

  useEffect(() => {
    if (!appId) {
      setRecipe(null);
      return undefined;
    }
    let cancelled = false;
    bridge.ready.then(async () => {
      try {
        const raw = await bridge.call('get_unlock_recipe', String(appId), gameName || '');
        if (!cancelled) setRecipe(parseJson(raw));
      } catch {
        if (!cancelled) setRecipe(null);
      }
    });
    const unsub = bridge.on('task_progress', (raw) => {
      try {
        const payload = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (payload?.task === 'make_playable' && payload.status) {
          setPlayNote(String(payload.status));
        }
      } catch { /* ignore */ }
    });
    return () => {
      cancelled = true;
      unsub?.();
    };
  }, [appId, gameName]);

  const protection = crackInfo?.protection || crackInfo?.drm || recipe?.protection || '';
  const protConflict = Boolean(recipe?.protection_conflict || crackInfo?.protection_conflict);
  const denuvoOnDisk = Boolean(recipe?.fingerprint?.denuvo_present || crackInfo?.fingerprint?.denuvo_present);
  const denuvoRemoved = !denuvoOnDisk && !protConflict && (
    isDenuvoRemoved(protection, crackInfo) || Boolean(recipe?.denuvo_removed)
  );
  const isDrmFree = /none|drm-free|drm free/i.test(protection) || crackInfo?.status_key === 'drm-free';
  const isSteamDrm = !protConflict && (denuvoRemoved || isSteamEnough(protection, {
    ...crackInfo,
    ...recipe,
    can_install: Boolean(recipe?.can_install ?? crackInfo?.can_install),
    denuvo_removed: denuvoRemoved,
  }));
  const sceneExists = Boolean(recipe?.scene_release_exists ?? crackInfo?.scene_release_exists ?? crackInfo?.cracked);
  const forBuild = Boolean(recipe?.crack_for_your_build ?? crackInfo?.crack_for_your_build);
  const applied = Boolean(recipe?.crack_applied ?? crackInfo?.crack_applied);
  const stale = Boolean(recipe?.crack_stale ?? crackInfo?.crack_stale);
  const playable = Boolean(recipe?.playable_now ?? crackInfo?.playable_now);
  const hasDenuvo = (Boolean(recipe?.fingerprint?.denuvo_present) || /denuvo/i.test(protection)) && !denuvoRemoved;
  const installedBid = String(recipe?.installed_buildid || currentBuild || '').trim();
  const crackBid = String(recipe?.crack_buildid || crackInfo?.required_build || crackInfo?.crack_buildid || '').trim();
  const canInstall = Boolean(recipe?.can_install ?? crackInfo?.can_install);
  const lumaMissing = Boolean(lumaCore?.missing) || (recipe && !recipe.lumacore_installed);
  const lumaUpdate = Boolean(lumaCore?.update_available || recipe?.lumacore_update);
  const conflict = recipe?.dll_conflict || crackInfo?.dll_conflict;
  const antiCheat = recipe?.anti_cheat || crackInfo?.anti_cheat || [];
  const extraDrm = recipe?.fingerprint?.extra_drm || crackInfo?.fingerprint?.extra_drm || [];
  const ownTicket = Boolean(recipe?.fingerprint?.own_ticket || crackInfo?.fingerprint?.own_ticket);
  const ownLauncher = Boolean(recipe?.fingerprint?.own_launcher || crackInfo?.fingerprint?.own_launcher);
  const extraDrmWarn = ownTicket || ownLauncher || extraDrm.length > 0;
  const platform = recipe?.platform || {};

  const runPlatformAction = async () => {
    const action = platform.action;
    if (action === 'setup_luma') {
      window.dispatchEvent(new Event('open_lumacore_modal'));
      return;
    }
    if (action === 'fix_smoke') {
      onFixSmoke?.();
      return;
    }
    if (action === 'play') {
      playViaSteam(appId);
      return;
    }
    if (action === 'download') {
      setActivePage('store');
      return;
    }
    if (action === 'open_crack') {
      onOpenCrackTab?.();
      return;
    }
    if (action === 'restart_steam') {
      window.Bridge?.restart_steam?.();
      return;
    }
    if (action !== 'make_playable' && action !== 'reapply') return;
    setPlayBusy(true);
    setPlayNote('Backup zapisów, potem Apply…');
    try {
      const payload = await bridge.invokeAsync(
        'make_game_playable',
        [String(appId), gameName || ''],
        'make_playable',
        String(appId),
        180000,
      );
      setPlayNote(payload?.message || payload?.msg || '');
      const raw = await bridge.call('get_unlock_recipe', String(appId), gameName || '');
      setRecipe(parseJson(raw));
      if (payload?.code === 'hash_mismatch' && payload?.crack_buildid) {
        onDowngrade?.(payload.crack_buildid);
      }
    } catch (e) {
      setPlayNote(String(e?.message || e));
    } finally {
      setPlayBusy(false);
    }
  };

  let verdict = {
    kind: 'ok',
    title: 'Ready path is LumaCore + Lua. No extra crack file.',
  };
  if (lumaMissing) {
    verdict = { kind: 'bad', title: 'Install LumaCore first — games will not show as owned in Steam without it.' };
  } else if (conflict) {
    verdict = { kind: 'warn', title: conflict.message || 'Goldberg and SmokeAPI/CreamAPI both replace steam_api64.dll.' };
  } else if (playable) {
    verdict = { kind: 'ok', title: 'This install looks playable now (LumaCore + Lua, extra file not blocking).' };
  } else if (stale) {
    verdict = { kind: 'warn', title: recipe?.crack_stale_reason || 'Steam overwrote the applied crack. Re-apply or downgrade.' };
  } else if (protConflict) {
    verdict = {
      kind: 'warn',
      title: `Protection sources disagree (${protection}). Files on disk win. This is not a pack.`,
    };
  } else if (denuvoRemoved) {
    verdict = {
      kind: 'ok',
      title: 'Publisher removed Denuvo. Ready path is LumaCore + Lua on the current Steam build — no extra crack file.',
    };
  } else if (hasDenuvo && !forBuild && !sceneExists) {
    verdict = {
      kind: 'bad',
      title: 'Denuvo is still on this title and there is no catalog file. It will not launch. Do not hunt hypervisor packs.',
    };
  } else if (!isDrmFree && !isSteamDrm && forBuild === false && canInstall && crackBid && installedBid && crackBid !== installedBid) {
    verdict = {
      kind: 'warn',
      title: `Catalog file is for build ${crackBid}. Installed is ${installedBid} — downgrade, then apply the file.`,
    };
  } else if (!isDrmFree && !isSteamDrm && (forBuild || canInstall) && !applied) {
    verdict = { kind: 'ok', title: 'Extra DRM: preview the catalog pack, then apply it into the game folder (backup + rollback).' };
  } else if (!isDrmFree && !isSteamDrm && sceneExists && !canInstall) {
    verdict = { kind: 'warn', title: 'A scene release exists, but the catalog has no file for this build.' };
  } else if (!isDrmFree && !isSteamDrm && !sceneExists) {
    verdict = { kind: 'bad', title: `Still protected (${protection || 'unknown'}). No extra file is listed — this will not start.` };
  }

  const openLuma = () => window.dispatchEvent(new Event('open_lumacore_modal'));

  const cardKind = platform.kind || verdict.kind;
  const cardTitle = platform.title || verdict.title;
  const cardDetail = platform.detail || '';

  return (
    <section className={`unlock-recipe unlock-verdict-${cardKind}`}>
      <div className="unlock-kicker">Stan odblokowania</div>
      <p className="unlock-verdict">{cardTitle}</p>
      {cardDetail ? <p className="unlock-detail">{cardDetail}</p> : null}
      {platform.action_label ? (
        <button
          type="button"
          className="unlock-primary"
          disabled={playBusy}
          onClick={runPlatformAction}
        >
          {playBusy ? <Loader2 size={14} className="spin" /> : (platform.action === 'play' ? <Play size={14} /> : <Download size={14} />)}
          {playBusy ? (playNote || 'Pracuję…') : platform.action_label}
        </button>
      ) : null}
      {playNote && !playBusy ? <p className="unlock-note">{playNote}</p> : null}
      <div className="unlock-list">
        <Row
          state={lumaMissing ? 'bad' : lumaUpdate ? 'warn' : 'ok'}
          title="LumaCore"
          detail={
            lumaMissing
              ? 'Not installed in the Steam folder'
              : lumaUpdate
                ? `Update available (${recipe?.lumacore_version || lumaCore?.installed || 'installed'} → ${recipe?.lumacore_latest || lumaCore?.latest})`
                : recipe?.lumacore_version || lumaCore?.installed || 'Installed'
          }
          action={
            (lumaMissing || lumaUpdate) ? (
              <button type="button" className="unlock-action" onClick={openLuma}>Setup</button>
            ) : null
          }
        />
        <Row
          state={recipe?.lua ? 'ok' : 'warn'}
          title="Lua / license"
          detail={recipe?.lua ? 'stplug-in file is present' : 'Not written yet — download or add the game first'}
        />
        <Row
          state={recipe?.installed ? 'ok' : 'warn'}
          title="Installed files"
          detail={recipe?.installed ? (installedBid ? `Build ${installedBid}` : 'On disk') : 'Not installed'}
        />
        <Row
          state={
            protConflict
              ? 'warn'
              : denuvoRemoved || isDrmFree || isSteamDrm
              ? 'ok'
              : hasDenuvo && !sceneExists && !canInstall
                ? 'bad'
                : canInstall
                  ? 'ok'
                  : 'warn'
          }
          title="Extra DRM"
          detail={
            protConflict
              ? `${protection}. Files on disk win if a PE scan exists.`
              : denuvoRemoved
                ? 'Denuvo was removed by the developer — current Steam build needs no crack file'
                : isDrmFree
                  ? 'DRM-Free — no crack file'
                  : isSteamDrm
                    ? 'Steam DRM only — LumaCore is enough'
                    : hasDenuvo && !sceneExists && !canInstall
                      ? 'Denuvo, no scene file — will not launch'
                      : canInstall
                        ? `Catalog file${crackBid ? ` for build ${crackBid}` : ''}`
                        : (protection || 'Unknown protection')
          }
          action={
            canInstall || crackBid ? (
              <button type="button" className="unlock-action" onClick={onOpenCrackTab}>
                <Download size={11} /> Crack tab
              </button>
            ) : null
          }
        />
        <Row
          state={applied && !stale ? 'ok' : stale ? 'bad' : 'idle'}
          title="Applied in folder"
          detail={
            stale
              ? (recipe?.crack_stale_reason || 'Files changed after apply')
              : applied
                ? `In folder${recipe?.pinned_buildid ? ` · pinned ${recipe.pinned_buildid}` : ''}`
                : 'Not applied yet — download is not the same as applied'
          }
        />
        {(recipe?.protection_conflict || crackInfo?.protection_conflict) && (
          <Row
            state="warn"
            title="Protection sources disagree"
            detail={
              (recipe?.protection || crackInfo?.protection || 'Two sources name different DRM')
              + '. Files on disk win. This does not mean a pack exists.'
            }
          />
        )}
        {antiCheat.length > 0 && (
          <Row
            state="warn"
            title="Anti-cheat"
            detail={`${antiCheat.map((x) => x.id || x).join(', ')} — often OK for single-player, usually blocks online`}
          />
        )}
        {conflict && (
          <Row
            state="bad"
            title="DLL conflict"
            detail={conflict.message}
          />
        )}
        {recipe?.fingerprint?.steamstub_present && (
          <Row
            state="warn"
            title="SteamStub on exe"
            detail="Local PE scan found a .bind / SteamStub section on the installed executable"
          />
        )}
        {extraDrmWarn && (
          <Row
            state="bad"
            title="Own DRM beyond Steam"
            detail={
              ownTicket
                ? 'Exe checks EncryptedAppTicket / Glacier. LumaCore + Lua is not enough — do not install SmokeAPI as a fix.'
                : ownLauncher
                  ? 'A separate launcher sits next to the game. LumaCore patches Steam ownership, not that launcher.'
                  : `Extra check on disk: ${extraDrm.map((x) => x.id || x).join(', ')}`
            }
          />
        )}
        <Row
          state={!crackBid || !installedBid ? 'warn' : crackBid === installedBid ? 'ok' : 'warn'}
          title="Build match"
          detail={
            !installedBid
              ? 'Installed build unknown until the game is on disk'
              : !crackBid
                ? 'Catalog did not name a build — not guessing'
                : crackBid === installedBid
                  ? `${installedBid} matches the catalog file`
                  : `Installed ${installedBid} vs crack ${crackBid}`
          }
          action={
            crackBid && installedBid && crackBid !== installedBid ? (
              <button type="button" className="unlock-action" onClick={() => onDowngrade?.(crackBid)}>
                Downgrade
              </button>
            ) : null
          }
        />
        <Row
          state={recipe?.steam_updates === 'blocked' ? 'ok' : 'warn'}
          title="Steam client updates"
          detail={
            recipe?.steam_updates === 'blocked'
              ? 'Blocked in steam.cfg — Steam will not overwrite installs'
              : recipe?.steam_updates === 'unblocked'
                ? 'Allowed — Steam can overwrite a pinned build'
                : 'Unknown — check Settings if a crack is build-locked'
          }
        />
      </div>
      {hasDenuvo && !sceneExists && !canInstall && (
        <p className="unlock-hv-note">
          <ShieldAlert size={12} /> Hypervisor tools stay out of Kraken. They need kernel/driver changes and were removed after the old host went malware.
        </p>
      )}
    </section>
  );
}
