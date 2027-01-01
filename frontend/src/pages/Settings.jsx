import React, { useState, useEffect } from 'react';
import { motion } from 'framer-motion';
import {
  Save,
  Key,
  CheckCircle,
  Shield,
  Folder,
  RefreshCw,
  XCircle,
  Lock,
  Unlock,
  ShieldAlert,
  Download,
  AlertTriangle,
  Palette,
  ChevronUp,
  ChevronDown,
  Layers,
  RotateCcw,
  SlidersHorizontal,
  Cookie,
  FolderOpen,
  ExternalLink,
  Trash2,
  Sparkles,
} from 'lucide-react';
import { bridge } from '../lib/bridge';
import { applyUiTheme, UI_THEMES, normalizeUiTheme, readStoredUiTheme } from '../lib/theme';
import { useT } from '../lib/i18n';
import {
  MANIFEST_SOURCE_CATALOG,
  DEFAULT_MANIFEST_SOURCES,
  normalizeManifestSources,
} from '../lib/manifestSources';
import { useAppStore } from '../store/useAppStore';
import KrakenSelect from '../components/KrakenSelect';
import './Settings.css';

const TABS = [
  { id: 'keys', label: 'Klucze API', icon: Key, keywords: 'api key klucz gemini hubcap depotbox ryuu morrenus' },
  { id: 'sources', label: 'Manifesty', icon: Layers, keywords: 'manifest source zrodla kolejnosc order' },
  { id: 'paths', label: 'Ścieżki', icon: Folder, keywords: 'path folder steam cache sciezki' },
  { id: 'appearance', label: 'Wygląd', icon: Palette, keywords: 'theme motyw jezyk language pl en lite blur animacje sidebar wyglad' },
  { id: 'behavior', label: 'Zachowanie', icon: SlidersHorizontal, keywords: 'music notifications smokeapi update limit log retention crack zachowanie' },
  { id: 'steam', label: 'Steam', icon: Shield, keywords: 'steam updates block lumacore' },
  { id: 'rin', label: 'cs.rin.ru', icon: Cookie, keywords: 'cookie sesja session rin login' },
];

const TAB_STORAGE = 'kraken.settings.tab';

const GEMINI_MODELS = [
  { id: 'gemini-3.8-flash', label: 'Gemini 3.8 Flash', hint: 'Zalecany — aktualny Flash' },
  { id: 'gemini-3.6-flash', label: 'Gemini 3.6 Flash', hint: 'Poprzedni Flash' },
  { id: 'gemini-3.5-flash-lite', label: 'Gemini 3.5 Flash-Lite', hint: 'Tani, nowy' },
  { id: 'gemini-3.1-flash-lite', label: 'Gemini 3.1 Flash-Lite', hint: 'Lekki' },
  { id: 'gemini-3-flash-preview', label: 'Gemini 3 Flash (preview)', hint: 'Preview' },
  { id: 'gemini-3.1-pro-preview', label: 'Gemini 3.1 Pro (preview)', hint: 'Mocniejszy preview' },
  { id: 'gemini-2.5-flash', label: 'Gemini 2.5 Flash', hint: 'Starszy — Google ogranicza nowe projekty' },
  { id: 'gemini-2.5-flash-lite', label: 'Gemini 2.5 Flash-Lite', hint: 'Starszy, tani' },
  { id: 'gemini-2.5-pro', label: 'Gemini 2.5 Pro', hint: 'Starszy 2.5, najmocniejszy' },
];

function parseJson(raw, fallback) {
  if (!raw) return fallback;
  if (typeof raw === 'object') return raw;
  try {
    return JSON.parse(raw);
  } catch {
    return fallback;
  }
}

export default function Settings() {
  const t = useT();
  const setUiTheme = useAppStore((s) => s.setUiTheme);
  const lang = useAppStore((s) => s.lang);
  const setLang = useAppStore((s) => s.setLang);
  const liteMode = useAppStore((s) => s.liteMode);
  const setLiteMode = useAppStore((s) => s.setLiteMode);
  const sidebarCollapsed = useAppStore((s) => s.sidebarCollapsed);
  const setSidebarCollapsed = useAppStore((s) => s.setSidebarCollapsed);
  const [tabQuery, setTabQuery] = useState('');
  const [dirty, setDirty] = useState(false);
  const initialSnapshotRef = React.useRef({ settings: null, secrets: null, sources: null });
  const [tab, setTab] = useState(() => {
    try {
      const stored = sessionStorage.getItem(TAB_STORAGE);
      if (TABS.some((item) => item.id === stored)) return stored;
    } catch { /* ignore */ }
    return 'keys';
  });
  const [settings, setSettings] = useState(() => ({ ui_theme: readStoredUiTheme() }));
  const [secrets, setSecrets] = useState({
    morrenus_key: '',
    depotbox_key: '',
    ryuu_api_key: '',
    gemini_api_key: '',
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);

  const [steamUpdatesState, setSteamUpdatesState] = useState('unknown');
  const [updatingSteamBlock, setUpdatingSteamBlock] = useState(false);

  const [lcInfo, setLcInfo] = useState({
    installed: '',
    latest: '',
    update_available: false,
  });
  const [checkingLc, setCheckingLc] = useState(false);
  const [manifestSources, setManifestSources] = useState(DEFAULT_MANIFEST_SOURCES);

  const [rinStatus, setRinStatus] = useState({ ok: false, msg: '', user_id: '', has_cookie: false });
  const [rinCookie, setRinCookie] = useState('');
  const [rinBusy, setRinBusy] = useState(false);
  const [geminiModels, setGeminiModels] = useState(GEMINI_MODELS);
  const [geminiTest, setGeminiTest] = useState('');
  const [geminiBusy, setGeminiBusy] = useState(false);

  const selectTab = (id) => {
    setTab(id);
    try { sessionStorage.setItem(TAB_STORAGE, id); } catch { /* ignore */ }
  };

  const fetchSteamUpdatesState = async () => {
    try {
      const state = await bridge.call('steam_updates_get_state');
      if (state) setSteamUpdatesState(state);
    } catch (e) {
      console.error('Failed to get steam updates state:', e);
    }
  };

  const fetchLumaCoreStatus = async (force = false) => {
    setCheckingLc(true);
    try {
      const res = await bridge.call('lumacore_check_update', force ? 'force' : '');
      if (res) {
        const data = parseJson(res, {});
        setLcInfo({
          installed: data.installed || '',
          latest: data.latest || '',
          update_available: !!data.update_available,
        });
      }
    } catch (e) {
      console.error('Failed to check LumaCore update:', e);
    } finally {
      setCheckingLc(false);
    }
  };

  const refreshRinStatus = async () => {
    try {
      const raw = await bridge.call('cs_rin_session_status');
      setRinStatus(parseJson(raw, { ok: false, msg: '' }));
    } catch (e) {
      setRinStatus({ ok: false, msg: String(e) });
    }
  };

  const runRinTask = async (method, args = []) => {
    setRinBusy(true);
    try {
      const payload = await bridge.invokeAsync(method, args, 'cs_rin_session', null, 120000);
      const notes = Array.isArray(payload?.notes) ? payload.notes.filter(Boolean) : [];
      setRinStatus({
        ok: Boolean(payload?.success),
        msg: payload?.message || '',
        notes,
        user_id: payload?.user_id || '',
        has_cookie: payload?.has_cookie,
        browsers: payload?.browsers,
        code: payload?.code || '',
      });
      if (payload?.success) setRinCookie('');
    } catch (e) {
      setRinStatus({ ok: false, msg: String(e?.message || e) });
    } finally {
      setRinBusy(false);
    }
  };

  useEffect(() => {
    let cancelled = false;
    const loadSettings = async () => {
      try {
        const res = await Promise.race([
          bridge.call('get_settings'),
          new Promise((_, reject) => setTimeout(() => reject(new Error('settings timeout')), 4000)),
        ]);
        if (res && !cancelled) {
          const parsed = parseJson(res, {});
          const normalizedSources = normalizeManifestSources(parsed?.manifest_sources);
          setSettings(parsed || {});
          setManifestSources(normalizedSources);
          initialSnapshotRef.current.settings = parsed || {};
          initialSnapshotRef.current.sources = normalizedSources;
        }
        const keys = ['morrenus_key', 'depotbox_key', 'ryuu_api_key', 'gemini_api_key'];
        const sec = {};
        for (const k of keys) {
          try {
            const val = await Promise.race([
              bridge.call('get_secret_setting', k),
              new Promise((resolve) => setTimeout(() => resolve(''), 1500)),
            ]);
            sec[k] = val || '';
          } catch {
            sec[k] = '';
          }
        }
        if (!cancelled) {
          setSecrets(sec);
          initialSnapshotRef.current.secrets = sec;
          setDirty(false);
        }
        await fetchSteamUpdatesState();
        await fetchLumaCoreStatus(false);
        await refreshRinStatus();
      } catch (err) {
        console.error('Failed to load settings:', err);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    loadSettings();
    const fallback = setTimeout(() => {
      if (!cancelled) setLoading(false);
    }, 4500);
    return () => {
      cancelled = true;
      clearTimeout(fallback);
    };
  }, []);

  const handleToggleSteamUpdates = async (block) => {
    const action = block ? 'block' : 'unblock';
    setUpdatingSteamBlock(true);
    try {
      const res = await bridge.call('steam_updates_set_state', action);
      if (res === 'blocked' || res === 'unblocked') {
        setSteamUpdatesState(res);
      } else {
        await fetchSteamUpdatesState();
      }
    } catch (e) {
      console.error('Error toggling steam updates:', e);
    } finally {
      setUpdatingSteamBlock(false);
    }
  };

  const openLumaCoreModal = () => {
    window.dispatchEvent(new Event('open_lumacore_modal'));
  };

  const handleChange = (key, value) => {
    setSettings(prev => ({ ...prev, [key]: value }));
    setDirty(true);
  };

  const revertChanges = () => {
    const snap = initialSnapshotRef.current;
    if (snap.settings) setSettings(snap.settings);
    if (snap.secrets) setSecrets(snap.secrets);
    if (snap.sources) setManifestSources(snap.sources);
    setDirty(false);
  };

  const commitManifestSources = (next) => {
    setManifestSources(next);
    handleChange('manifest_sources', JSON.stringify(next));
  };

  const moveManifestSource = (index, dir) => {
    const dest = index + dir;
    if (dest < 0 || dest >= manifestSources.length) return;
    const next = [...manifestSources];
    [next[index], next[dest]] = [next[dest], next[index]];
    commitManifestSources(next);
  };

  const toggleManifestSource = (index, enabled) => {
    const next = manifestSources.map((item, i) => (
      i === index ? { ...item, enabled } : item
    ));
    commitManifestSources(next);
  };

  const handleThemeChange = (id) => {
    const theme = applyUiTheme(id);
    setUiTheme(theme);
    handleChange('ui_theme', theme);
    bridge.call('set_setting', 'ui_theme', theme).catch(() => {});
  };

  const handleSecretChange = (key, value) => {
    setSecrets(prev => ({ ...prev, [key]: value }));
  };

  const browseSteamPath = async () => {
    try {
      const path = await bridge.call('browse_steam_path', '');
      if (path) handleChange('steam_path', path);
    } catch (e) {
      console.error('browse steam path:', e);
    }
  };

  const browseDlcCache = async () => {
    try {
      const path = await bridge.call('open_file_dialog');
      if (path) handleChange('dlc_unlocker_cache', path);
    } catch (e) {
      console.error('browse dlc cache:', e);
    }
  };

  const saveSettings = async () => {
    setSaving(true);
    setSaveSuccess(false);
    try {
      const payload = {
        ...settings,
        manifest_sources: JSON.stringify(manifestSources),
      };
      for (const [k, v] of Object.entries(payload)) {
        if (v === undefined || v === null) continue;
        const encoded = typeof v === 'object' ? JSON.stringify(v) : String(v);
        await bridge.call('set_setting', k, encoded);
      }
      for (const [k, v] of Object.entries(secrets)) {
        await bridge.call('set_secret_setting', k, String(v));
      }
      initialSnapshotRef.current = {
        settings: { ...settings },
        secrets: { ...secrets },
        sources: [...manifestSources],
      };
      setDirty(false);
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 3000);
    } catch (err) {
      console.error('Save failed:', err);
    } finally {
      setSaving(false);
    }
  };

  const clearRinCookie = async () => {
    setRinBusy(true);
    try {
      const raw = await bridge.call('cs_rin_clear_cookie');
      setRinStatus(parseJson(raw, { ok: false, msg: 'Cookie cleared.' }));
      setRinCookie('');
    } catch (e) {
      setRinStatus({ ok: false, msg: String(e) });
    } finally {
      setRinBusy(false);
    }
  };

  const geminiOn = settings.gemini_enabled === true || settings.gemini_enabled === 'true';

  if (loading) {
    return (
      <div className="settings-page loading">
        <RefreshCw className="spin" size={24} />
      </div>
    );
  }

  return (
    <div className="settings-page">
      <div className="settings-shell">
        <div className="settings-header">
          <div>
            <h2>{t('settings.title')}</h2>
            <p>{t('settings.subtitle')}</p>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <input
              type="text"
              className="settings-filter-input"
              placeholder={t('settings.searchPlaceholder')}
              value={tabQuery}
              onChange={(e) => setTabQuery(e.target.value)}
            />
            {tab !== 'rin' && (
              <button
                className="settings-save-btn"
                onClick={saveSettings}
                disabled={saving}
              >
                {saving ? <RefreshCw size={16} className="spin" /> : <Save size={16} />}
                {saveSuccess ? t('common.saved') : t('common.save')}
              </button>
            )}
          </div>
        </div>

        {dirty && tab !== 'rin' && (
          <div className="settings-unsaved-bar">
            <span>{t('common.unsaved')}</span>
            <div style={{ display: 'flex', gap: 8 }}>
              <button type="button" className="btn-ui btn-ui-ghost" onClick={revertChanges}>
                {t('common.revert')}
              </button>
              <button type="button" className="btn-ui btn-ui-primary" onClick={saveSettings} disabled={saving}>
                {t('common.save')}
              </button>
            </div>
          </div>
        )}

        <nav className="settings-tabs" aria-label="Rodzaje ustawień">
          {TABS.filter((item) => {
            const q = tabQuery.trim().toLowerCase();
            if (!q) return true;
            return item.label.toLowerCase().includes(q) || (item.keywords || '').includes(q);
          }).map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                className={`settings-tab${active ? ' is-active' : ''}`}
                onClick={() => selectTab(item.id)}
              >
                <Icon size={14} />
                {item.label}
                {active && <span className="settings-tab-bar" />}
              </button>
            );
          })}
        </nav>

        <div className="settings-tab-body">
          {tab === 'keys' && (
            <motion.div className="settings-card" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
              <div className="card-icon"><Key size={20} /></div>
              <h3>Klucze API</h3>
              <p className="card-desc">Wymagane do pobierania manifestów i danych gałęzi.</p>

              <div className="settings-field">
                <label>Hubcap API Key</label>
                <input
                  type="password"
                  value={secrets.morrenus_key}
                  onChange={e => handleSecretChange('morrenus_key', e.target.value)}
                  placeholder="sk_..."
                />
                <p className="field-note">
                  Statystyki klucza:{' '}
                  <button
                    type="button"
                    className="settings-inline-link"
                    onClick={() => window.Bridge?.open_url?.('https://hubcapmanifest.com/api-keys/stats')}
                  >
                    hubcapmanifest.com/api-keys/stats
                  </button>
                </p>
              </div>

              <div className="settings-field">
                <label>DepotBox API Key</label>
                <input
                  type="password"
                  value={secrets.depotbox_key}
                  onChange={e => handleSecretChange('depotbox_key', e.target.value)}
                  placeholder="db_..."
                />
              </div>

              <div className="settings-field">
                <label>Ryuu API Key</label>
                <input
                  type="password"
                  value={secrets.ryuu_api_key}
                  onChange={e => handleSecretChange('ryuu_api_key', e.target.value)}
                />
              </div>

              <div className="settings-field gemini-block">
                <label><Sparkles size={12} /> Google AI Studio (Gemini)</label>
                <p className="field-note">
                  Tylko normalizacja etykiet DRM i triaż tytułów z r/CrackWatch.
                  AI nie decyduje, czy jest crack, i nie odblokowuje Apply.
                  Klucz: {' '}
                  <button
                    type="button"
                    className="settings-inline-link"
                    onClick={() => window.Bridge?.open_url?.('https://aistudio.google.com/app/apikey')}
                  >
                    aistudio.google.com/app/apikey
                  </button>
                </p>
                <input
                  type="password"
                  value={secrets.gemini_api_key}
                  onChange={e => handleSecretChange('gemini_api_key', e.target.value)}
                  placeholder="AIza..."
                />
                <div className="settings-switch-row">
                  <div className="settings-switch-copy">
                    <strong>Używaj Gemini</strong>
                    <span>Tylko przy konflikcie etykiet DRM albo niejednoznacznym tytule z CrackWatch.</span>
                  </div>
                  <button
                    type="button"
                    className={`settings-switch ${geminiOn ? 'is-on' : 'is-off'}`}
                    aria-pressed={geminiOn}
                    onClick={() => handleChange('gemini_enabled', !geminiOn)}
                  >
                    <span className="settings-switch-knob" />
                    <span className="settings-switch-state">{geminiOn ? 'ON' : 'OFF'}</span>
                  </button>
                </div>
                <span className="field-subtitle">Model</span>
                <KrakenSelect
                  value={settings.gemini_model || 'gemini-3.8-flash'}
                  options={geminiModels.length ? geminiModels : GEMINI_MODELS}
                  onChange={(id) => handleChange('gemini_model', id)}
                />
                <div className="path-input-group" style={{ marginTop: 10 }}>
                  <button
                    type="button"
                    className="btn-check-lc"
                    disabled={geminiBusy}
                    onClick={async () => {
                      setGeminiBusy(true);
                      setGeminiTest('');
                      try {
                        const res = await bridge.invokeAsync(
                          'test_gemini_key',
                          [secrets.gemini_api_key || '', settings.gemini_model || ''],
                          'test_gemini_key',
                          null,
                          15000,
                        );
                        const err = String(res?.error || '');
                        let label = 'Test nieudany.';
                        if (res?.ok) label = `OK · ${res.model}`;
                        else if (err === 'no_api_key') label = 'Wklej klucz API.';
                        else if (err === 'invalid_key') label = 'Klucz odrzucony przez Google.';
                        else if (err === 'timeout' || /timed out|Timeout/i.test(err)) {
                          label = 'Google nie odpowiedział w czasie. Spróbuj ponownie.';
                        } else if (err.startsWith('http_')) label = `Błąd Google (${err.slice(5)}).`;
                        else if (err) label = err;
                        setGeminiTest(label);
                        if (Array.isArray(res?.models) && res.models.length) {
                          setGeminiModels(res.models);
                        }
                      } catch (err) {
                        const msg = String(err?.message || err);
                        setGeminiTest(
                          /timed out|Timeout/i.test(msg)
                            ? 'Google nie odpowiedział w czasie. Spróbuj ponownie.'
                            : msg,
                        );
                      } finally {
                        setGeminiBusy(false);
                      }
                    }}
                  >
                    {geminiBusy ? <RefreshCw size={14} className="spin" /> : 'Testuj klucz'}
                  </button>
                  {geminiTest ? <span className="field-note">{geminiTest}</span> : null}
                </div>
              </div>
            </motion.div>
          )}

          {tab === 'sources' && (
            <motion.div className="settings-card" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
              <div className="card-icon"><Layers size={20} /></div>
              <h3>Źródła manifestów</h3>
              <p className="card-desc">
                Kolejność, w jakiej Kraken szuka plików <code>.manifest</code>. Strzałki zmieniają priorytet, przełącznik wyłącza źródło. Hubcap ma dzienny limit — jeśli chcesz go oszczędzać, przesuń niżej albo wyłącz.
              </p>

              <ol className="manifest-source-list">
                {manifestSources.map((item, index) => {
                  const meta = MANIFEST_SOURCE_CATALOG.find((s) => s.id === item.id);
                  if (!meta) return null;
                  const hubcapNeedsKey = item.id === 'hubcap' && !secrets.morrenus_key;
                  return (
                    <li
                      key={item.id}
                      className={`manifest-source-row${item.enabled ? '' : ' is-disabled'}`}
                    >
                      <div className="manifest-source-rank">{index + 1}</div>
                      <div className="manifest-source-move">
                        <button
                          type="button"
                          aria-label={`Przesuń ${meta.name} wyżej`}
                          disabled={index === 0}
                          onClick={() => moveManifestSource(index, -1)}
                        >
                          <ChevronUp size={14} />
                        </button>
                        <button
                          type="button"
                          aria-label={`Przesuń ${meta.name} niżej`}
                          disabled={index === manifestSources.length - 1}
                          onClick={() => moveManifestSource(index, 1)}
                        >
                          <ChevronDown size={14} />
                        </button>
                      </div>
                      <label className="settings-toggle manifest-source-toggle">
                        <input
                          type="checkbox"
                          checked={item.enabled}
                          onChange={(e) => toggleManifestSource(index, e.target.checked)}
                        />
                        <span className="slider"></span>
                      </label>
                      <div className="manifest-source-copy">
                        <div className="manifest-source-title">
                          <strong>{meta.name}</strong>
                          <span className={`manifest-source-badge tone-${meta.badgeTone}`}>{meta.badge}</span>
                          {meta.needsKey && <span className="manifest-source-key">klucz</span>}
                        </div>
                        <p>{meta.description}</p>
                        {hubcapNeedsKey && (
                          <p className="manifest-source-warn">Brak klucza Hubcap — to źródło będzie pomijane, dopóki nie wkleisz klucza w zakładce Klucze API.</p>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ol>

              {!manifestSources.some((s) => s.enabled) && (
                <p className="field-note">Wszystkie źródła są wyłączone. Przy pobieraniu Kraken wróci do domyślnej kolejności, żeby update nie stanął w miejscu.</p>
              )}

              <div className="card-button-row">
                <button
                  type="button"
                  className="btn-check-lc"
                  onClick={() => commitManifestSources(DEFAULT_MANIFEST_SOURCES.map((s) => ({ ...s })))}
                >
                  <RotateCcw size={14} />
                  <span>Domyślna kolejność</span>
                </button>
              </div>
            </motion.div>
          )}

          {tab === 'paths' && (
            <motion.div className="settings-card" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
              <div className="card-icon"><Folder size={20} /></div>
              <h3>Ścieżki i cache</h3>
              <p className="card-desc">Lokalne foldery Steam i pamięci podręcznej.</p>

              <div className="settings-field">
                <label>Steam Installation Path</label>
                <div className="path-input-group">
                  <input
                    type="text"
                    value={settings.steam_path || ''}
                    onChange={e => handleChange('steam_path', e.target.value)}
                  />
                  <button type="button" className="btn-check-lc" onClick={browseSteamPath}>
                    <FolderOpen size={14} />
                    Wybierz
                  </button>
                </div>
              </div>
              <div className="settings-field">
                <label>DLC Unlocker Cache</label>
                <div className="path-input-group">
                  <input
                    type="text"
                    value={settings.dlc_unlocker_cache || ''}
                    onChange={e => handleChange('dlc_unlocker_cache', e.target.value)}
                  />
                  <button type="button" className="btn-check-lc" onClick={browseDlcCache}>
                    <FolderOpen size={14} />
                    Wybierz
                  </button>
                </div>
              </div>
            </motion.div>
          )}

          {tab === 'appearance' && (
            <motion.div className="settings-card" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
              <div className="card-icon"><Palette size={20} /></div>
              <h3>{t('settings.appearance.title')}</h3>
              <p className="card-desc">Wybierz motyw. Domyślny Deep Obsidian jest zoptymalizowany pod czytelność i płynność w QtWebEngine.</p>

              <div className="settings-quick-prefs">
                <div className="settings-pref-row">
                  <div>
                    <strong>{t('settings.language.title')}</strong>
                    <p>{t('settings.language.desc')}</p>
                  </div>
                  <div className="settings-lang-toggle" role="group" aria-label={t('settings.language.title')}>
                    <button
                      type="button"
                      className={lang === 'pl' ? 'is-on' : ''}
                      onClick={() => setLang('pl')}
                    >
                      PL
                    </button>
                    <button
                      type="button"
                      className={lang === 'en' ? 'is-on' : ''}
                      onClick={() => setLang('en')}
                    >
                      EN
                    </button>
                  </div>
                </div>

                <label className="settings-toggle">
                  <input
                    type="checkbox"
                    checked={liteMode}
                    onChange={e => setLiteMode(e.target.checked)}
                  />
                  <span className="slider"></span>
                  <span className="label-text">{t('settings.lite.title')}</span>
                </label>
                <p className="settings-hint">{t('settings.lite.desc')}</p>

                <label className="settings-toggle">
                  <input
                    type="checkbox"
                    checked={sidebarCollapsed}
                    onChange={e => setSidebarCollapsed(e.target.checked)}
                  />
                  <span className="slider"></span>
                  <span className="label-text">{t('settings.sidebar.title')}</span>
                </label>
                <p className="settings-hint">{t('settings.sidebar.desc')}</p>
              </div>

              <div className="theme-picker">
                {UI_THEMES.map((theme) => {
                  const active = normalizeUiTheme(settings.ui_theme) === theme.id;
                  const hero = theme.appId
                    ? `https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/${theme.appId}/library_hero.jpg`
                    : '';
                  const sw = theme.colors || {};
                  return (
                    <button
                      key={theme.id}
                      type="button"
                      className={`theme-option ${active ? 'is-active' : ''}`}
                      onClick={() => handleThemeChange(theme.id)}
                    >
                      <span className="theme-preview">
                        {hero ? <img src={hero} alt="" /> : <span className="theme-preview-fill" style={{ background: theme.swatch }} />}
                        <span className="theme-dots">
                          <i style={{ background: sw.bg || '#040710' }} />
                          <i style={{ background: sw.accent || '#38bdf8' }} />
                          <i style={{ background: sw.secondary || '#a78bfa' }} />
                        </span>
                      </span>
                      <span className="theme-copy">
                        <strong>{theme.name}</strong>
                        <span>{theme.blurb}</span>
                      </span>
                    </button>
                  );
                })}
              </div>
            </motion.div>
          )}

          {tab === 'behavior' && (
            <motion.div className="settings-card" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
              <div className="card-icon"><SlidersHorizontal size={20} /></div>
              <h3>Zachowanie aplikacji</h3>
              <p className="card-desc">Powiadomienia, limity pobierania i progi crack packów.</p>

              <label className="settings-toggle">
                <input
                  type="checkbox"
                  checked={settings.play_music === true || settings.play_music === 'true'}
                  onChange={e => handleChange('play_music', e.target.checked)}
                />
                <span className="slider"></span>
                <span className="label-text">Play Background Music</span>
              </label>

              <label className="settings-toggle">
                <input
                  type="checkbox"
                  checked={settings.enable_notifications === true || settings.enable_notifications === 'true'}
                  onChange={e => handleChange('enable_notifications', e.target.checked)}
                />
                <span className="slider"></span>
                <span className="label-text">Desktop Notifications</span>
              </label>

              <label className="settings-toggle">
                <input
                  type="checkbox"
                  checked={settings.use_smokeapi === true || settings.use_smokeapi === 'true'}
                  onChange={e => handleChange('use_smokeapi', e.target.checked)}
                />
                <span className="slider"></span>
                <span className="label-text">Prefer SmokeAPI for extra DLC on games you own</span>
              </label>
              <p className="settings-hint">
                Kraken-unlocked games always use LumaCore + Lua. SmokeAPI only replaces steam_api.dll
                in a game folder when you mark that title as owned in Game Hub.
              </p>

              <label className="settings-toggle">
                <input
                  type="checkbox"
                  checked={settings.auto_check_manifest_updates === true || settings.auto_check_manifest_updates === 'true'}
                  onChange={e => handleChange('auto_check_manifest_updates', e.target.checked)}
                />
                <span className="slider"></span>
                <span className="label-text">Auto-check Manifest Updates on Launch</span>
              </label>

              <div className="settings-field">
                <label>Native download speed limit (KB/s)</label>
                <input
                  type="number"
                  min="0"
                  step="100"
                  value={settings.download_speed_limit || '0'}
                  onChange={e => handleChange('download_speed_limit', e.target.value)}
                  placeholder="0 = unlimited"
                />
                <p className="field-note">Applies to the Python CDN downloader. 0 means no cap. Pause still stops between chunks.</p>
              </div>

              <div className="settings-field">
                <label>Kasuj logi starsze niż (dni)</label>
                <input
                  type="number"
                  min="0"
                  max="90"
                  step="1"
                  value={settings.log_retention_days ?? '3'}
                  onChange={e => handleChange('log_retention_days', e.target.value)}
                />
                <p className="field-note">
                  Wpisy z <code>debug.log</code> starsze niż ten próg znikają przy starcie Krakena i co godzinę.
                  Domyślnie 3 dni. 0 zostawia logi bez limitu czasu.
                </p>
              </div>

              <div className="settings-field">
                <label>Crack pack size warning (MB)</label>
                <input
                  type="number"
                  min="8"
                  step="8"
                  value={settings.crack_max_archive_mb || '80'}
                  onChange={e => handleChange('crack_max_archive_mb', e.target.value)}
                />
                <p className="field-note">
                  Catalog downloads above this size are kept but need confirmation before apply.
                  Scene crack-only packs are usually well under 80 MB.
                </p>
              </div>

              <div className="card-button-row">
                <button
                  type="button"
                  className="btn-check-lc"
                  onClick={() => window.dispatchEvent(new Event('kraken_start_tutorial'))}
                >
                  Replay setup tutorial
                </button>
              </div>
            </motion.div>
          )}

          {tab === 'steam' && (
            <div className="settings-stack">
              <motion.div className="settings-card" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
                <div className="card-icon"><Lock size={20} /></div>
                <h3>Steam Updates Blocker</h3>
                <p className="card-desc">Prevents Steam from auto-updating and wiping LumaCore DLLs.</p>

                <div className="settings-field">
                  <div className="steam-updates-status-wrap">
                    <span className="field-subtitle">Current Status:</span>
                    {steamUpdatesState === 'blocked' ? (
                      <span className="badge badge-success">
                        <CheckCircle size={12} /> Updates Blocked (Safe)
                      </span>
                    ) : steamUpdatesState === 'unblocked' ? (
                      <span className="badge badge-warning">
                        <AlertTriangle size={12} /> Updates Allowed
                      </span>
                    ) : (
                      <span className="badge badge-loading">
                        Not Configured
                      </span>
                    )}
                  </div>
                  <p className="field-note">
                    Writes <code>BootStrapperInhibitAll=Enable</code> into <code>steam.cfg</code> in your Steam directory.
                  </p>
                </div>

                <div className="card-button-row">
                  {steamUpdatesState === 'blocked' ? (
                    <button
                      type="button"
                      className="btn-unblock-updates"
                      onClick={() => handleToggleSteamUpdates(false)}
                      disabled={updatingSteamBlock}
                    >
                      {updatingSteamBlock ? <RefreshCw size={14} className="spin" /> : <Unlock size={14} />}
                      <span>Unblock Steam Updates</span>
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn-block-updates"
                      onClick={() => handleToggleSteamUpdates(true)}
                      disabled={updatingSteamBlock}
                    >
                      {updatingSteamBlock ? <RefreshCw size={14} className="spin" /> : <Lock size={14} />}
                      <span>Block Steam Updates</span>
                    </button>
                  )}
                </div>
              </motion.div>

              <motion.div className="settings-card card-lumacore" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.05 }}>
                <div className="card-icon card-icon-amber"><ShieldAlert size={20} /></div>
                <h3>LumaCore (Auto LC Setup)</h3>
                <p className="card-desc">Hooks Steam to enable manifest games, Lua unlocks, and DLC.</p>

                <div className="settings-field">
                  <div className="steam-updates-status-wrap">
                    <span className="field-subtitle">Installed Build:</span>
                    {lcInfo.installed ? (
                      <span className="badge badge-success">
                        <CheckCircle size={12} /> {lcInfo.installed}
                      </span>
                    ) : (
                      <span className="badge badge-warning">
                        <XCircle size={12} /> Missing / Not Detected
                      </span>
                    )}

                    {lcInfo.latest && (
                      <span className="badge badge-info">
                        Latest: {lcInfo.latest}
                      </span>
                    )}
                  </div>
                  {lcInfo.update_available && (
                    <div className="lc-update-notice">
                      <AlertTriangle size={13} />
                      <span>New LumaCore release is available on GitHub!</span>
                    </div>
                  )}
                </div>

                <div className="card-button-row">
                  <button
                    type="button"
                    className="btn-open-lc-modal"
                    onClick={openLumaCoreModal}
                  >
                    <Download size={14} />
                    <span>Auto LC Setup</span>
                  </button>

                  <button
                    type="button"
                    className="btn-check-lc"
                    onClick={() => fetchLumaCoreStatus(true)}
                    disabled={checkingLc}
                  >
                    <RefreshCw size={14} className={checkingLc ? 'spin' : ''} />
                    <span>Check for updates</span>
                  </button>
                </div>
              </motion.div>
            </div>
          )}

          {tab === 'rin' && (
            <motion.div className="settings-card" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
              <div className="card-icon"><Cookie size={20} /></div>
              <h3>Sesja cs.rin.ru</h3>
              <p className="card-desc">
                Kraken nie loguje Cię w aplikacji. Na cs.rin.ru zaznacz <strong>Log me on automatically</strong>, zaloguj się, potem pobierz ciasteczka. Bez tej opcji forum widzi Cię jako gościa po zamknięciu Chrome. Awaryjnie: wklej nagłówek Cookie z F12 → Network.
              </p>

              <div className="settings-field">
                <div className="steam-updates-status-wrap">
                  <span className="field-subtitle">Status:</span>
                  {rinStatus.ok ? (
                    <span className="badge badge-success">
                      <CheckCircle size={12} /> {rinStatus.user_id ? `User ${rinStatus.user_id}` : 'Zalogowany'}
                    </span>
                  ) : rinStatus.code === 'no_autologin' ? (
                    <span className="badge badge-warning">
                      <AlertTriangle size={12} /> Brak remember me
                    </span>
                  ) : rinStatus.has_cookie ? (
                    <span className="badge badge-warning">
                      <AlertTriangle size={12} /> Sesja niepewna
                    </span>
                  ) : (
                    <span className="badge badge-loading">Brak ciasteczka</span>
                  )}
                </div>
                {rinStatus.msg && <p className="field-note">{rinStatus.msg}</p>}
                {Array.isArray(rinStatus.notes) && rinStatus.notes.length > 0 && (
                  <p className="field-note">{rinStatus.notes.join(' ')}</p>
                )}
              </div>

              <div className="card-button-row">
                <button
                  type="button"
                  className="btn-open-lc-modal"
                  onClick={() => runRinTask('cs_rin_import_browser_cookies')}
                  disabled={rinBusy}
                >
                  {rinBusy ? <RefreshCw size={14} className="spin" /> : <Download size={14} />}
                  <span>Pobierz ciasteczka z przeglądarki</span>
                </button>
                <button
                  type="button"
                  className="btn-check-lc"
                  onClick={() => bridge.call('open_url', 'https://cs.rin.ru/forum/ucp.php?mode=login')}
                >
                  <ExternalLink size={14} />
                  <span>Otwórz logowanie cs.rin.ru</span>
                </button>
                <button
                  type="button"
                  className="btn-check-lc"
                  onClick={() => runRinTask('cs_rin_test_session')}
                  disabled={rinBusy}
                >
                  <RefreshCw size={14} className={rinBusy ? 'spin' : ''} />
                  <span>Sprawdź sesję</span>
                </button>
                <button
                  type="button"
                  className="btn-check-lc"
                  onClick={clearRinCookie}
                  disabled={rinBusy}
                >
                  <Trash2 size={14} />
                  <span>Usuń ciasteczko</span>
                </button>
              </div>

              <div className="settings-field" style={{ marginTop: 18 }}>
                <label>Wklej Cookie header</label>
                <textarea
                  className="settings-cookie-input"
                  rows={5}
                  placeholder="csrinru_phpbb3_u=…; csrinru_phpbb3_sid=…; csrinru_phpbb3_k=…"
                  value={rinCookie}
                  onChange={(e) => setRinCookie(e.target.value)}
                />
                <p className="field-note">
                  W Chrome: F12 → Application → Cookies → cs.rin.ru, albo z DevTools Network skopiuj nagłówek Cookie.
                  Zapis idzie do <code>cs_rin_cookie.txt</code>, nie do Ship-hold.
                </p>
              </div>

              <div className="card-button-row">
                <button
                  type="button"
                  className="settings-save-btn"
                  onClick={() => runRinTask('cs_rin_save_cookie', [rinCookie])}
                  disabled={rinBusy || !rinCookie.trim()}
                >
                  {rinBusy ? <RefreshCw size={16} className="spin" /> : <Save size={16} />}
                  Zapisz wklejone ciasteczko
                </button>
              </div>
            </motion.div>
          )}
        </div>
      </div>
    </div>
  );
}
