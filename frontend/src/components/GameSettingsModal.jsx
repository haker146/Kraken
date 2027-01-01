import React, { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  X, RefreshCw, HardDrive, Download, Trash2
} from 'lucide-react';
import './GameSettingsModal.css';

const TABS = [
  { id: 'version',  label: 'Version',       icon: RefreshCw},
  { id: 'advanced', label: 'Advanced',      icon: HardDrive},
];

const MOCK_BUILDS = [
  { build: '9999999', date: '2024-01-10', label: 'Latest (Current)' },
  { build: '9986585', date: '2023-12-01', label: 'Crack Compatible ⚡' },
  { build: '9800000', date: '2023-10-15', label: '' },
  { build: '9500000', date: '2023-07-02', label: '' },
];

function Toggle({ checked, onChange }) {
  return (
    <button className={`modal-toggle ${checked ? 'on' : ''}`} onClick={() => onChange(!checked)}>
      <div className="modal-toggle-thumb" />
    </button>
  );
}

// ── Tabs ──────────────────────────────────────────────────
function VersionTab({ game, onAutoUpdateChange }) {
  const [selectedBuild, setSelectedBuild] = useState(game.buildid || MOCK_BUILDS[0].build);
  const [autoUpdate, setAutoUpdate] = useState(Boolean(game.auto_update));
  const [checking, setChecking] = useState(false);

  const handleToggleAutoUpdate = (val) => {
    setAutoUpdate(val);
    if (window.Bridge?.set_game_auto_update) {
      window.Bridge.set_game_auto_update(String(game.app_id), val);
    }
    if (onAutoUpdateChange) onAutoUpdateChange(game.app_id, val);
  };

  const handleCheckUpdate = () => {
    setChecking(true);
    if (window.Bridge?.check_game_update) {
      window.Bridge.check_game_update(String(game.app_id));
    }
    setTimeout(() => setChecking(false), 2000);
  };

  return (
    <div className="modal-tab-content">
      <div className="modal-section">
        <h4 className="modal-section-title">Installed Version</h4>
        <div className="modal-info-grid">
          <InfoRow label="Build ID" value={game.buildid || selectedBuild} mono />
          <InfoRow label="Target Build" value={game.target_buildid || 'Up to date'} mono accent={Boolean(game.has_update)} />
          <InfoRow label="Branch" value="public" />
          <InfoRow label="Install Path" value={game.path || 'Auto-detected'} mono />
        </div>
      </div>

      <div className="modal-section">
        <h4 className="modal-section-title">Manifest Updates</h4>
        <div className="modal-toggle-rows">
          <div className="modal-toggle-row">
            <div>
              <div className="modal-toggle-label">
                Automatic Manifest Updates
                <span className={`modal-au-badge ${autoUpdate ? 'on' : 'off'}`}>
                  {autoUpdate ? 'ON' : 'OFF'}
                </span>
              </div>
              <div className="modal-toggle-desc">
                {autoUpdate
                  ? 'Kraken automatically fetches latest manifests on launch and updates depots'
                  : 'Disabled — suppresses Steam "Update Required" error so game launches cleanly'}
              </div>
            </div>
            <Toggle checked={autoUpdate} onChange={handleToggleAutoUpdate} />
          </div>
        </div>
        <div style={{ marginTop: 12 }}>
          <button
            className="modal-btn-primary"
            onClick={handleCheckUpdate}
            disabled={checking}
            style={{ width: '100%', justifyContent: 'center' }}
          >
            <RefreshCw size={14} className={checking ? 'spin' : ''} />
            {checking ? 'Checking & Updating...' : 'Check & Update Manifest Now'}
          </button>
        </div>
      </div>

      <div className="modal-section">
        <div className="modal-section-header">
          <h4 className="modal-section-title">Available Builds</h4>
          <span className="modal-hint">Crack-compatible build is recommended</span>
        </div>
        <div className="modal-builds-list">
          {MOCK_BUILDS.map(b => (
            <button
              key={b.build}
              className={`modal-build-row ${selectedBuild === b.build ? 'selected' : ''}`}
              onClick={() => setSelectedBuild(b.build)}
            >
              <div className="modal-build-info">
                <span className="modal-build-id">Build {b.build}</span>
                {b.label && <span className="modal-build-label">{b.label}</span>}
              </div>
              <span className="modal-build-date">{b.date}</span>
            </button>
          ))}
        </div>
        <button
          className="modal-btn-primary"
          disabled={selectedBuild === (game.buildid || MOCK_BUILDS[0].build)}
        >
          <Download size={14} /> Downgrade to Build {selectedBuild}
        </button>
      </div>
    </div>
  );
}

function AdvancedTab({ game, onRemoveLibrary, onUninstall }) {
  const hasManifest = Boolean(game?.in_library || game?.manifest_only || game?.installed);
  const isInstalled = Boolean(game?.installed);
  return (
    <div className="modal-tab-content">
      <div className="modal-section">
        <h4 className="modal-section-title">Launch Options</h4>
        <input className="modal-input" placeholder="-dx12 --skip-launcher" />
        <p className="modal-hint">These arguments are passed to the game executable on launch.</p>
      </div>
      <div className="modal-section">
        <h4 className="modal-section-title">Steam Integration</h4>
        <div className="modal-toggle-rows">
          <ToggleRow label="Block Steam auto-updates" desc="Pins current build, prevents updates" defaultOn />
          <ToggleRow label="Steam overlay" desc="Enable/disable Steam overlay" defaultOn />
          <ToggleRow label="Family Share bypass" desc="Requires LumaCore" />
        </div>
      </div>
      {hasManifest && (
        <div className="modal-section">
          <h4 className="modal-section-title">Danger Zone</h4>
          <div className="modal-actions-list">
            <ActionRow
              icon={Trash2}
              title="Remove from Library"
              desc="Removes manifest, keeps files on disk"
              color="red"
              onClick={onRemoveLibrary}
            />
            {isInstalled && (
              <ActionRow
                icon={HardDrive}
                title="Uninstall Game"
                desc="Permanently deletes all game files and removes manifest"
                color="red"
                onClick={onUninstall}
              />
            )}
          </div>
        </div>
      )}
    </div>
  );
}

// ── Shared helpers ────────────────────────────────────────
function InfoRow({ label, value, accent, mono }) {
  return (
    <div className="modal-info-row">
      <span className="modal-info-label">{label}</span>
      <span className={`modal-info-value ${accent ? 'accent' : ''} ${mono ? 'mono' : ''}`}>{value}</span>
    </div>
  );
}

function ToggleRow({ label, desc, defaultOn = false }) {
  const [on, setOn] = useState(defaultOn);
  return (
    <div className="modal-toggle-row">
      <div>
        <div className="modal-toggle-label">{label}</div>
        {desc && <div className="modal-toggle-desc">{desc}</div>}
      </div>
      <Toggle checked={on} onChange={setOn} />
    </div>
  );
}

function ActionRow({ icon: Icon, title, desc, color = 'accent', active = false, onClick }) {
  return (
    <button className={`modal-action-row color-${color} ${active ? 'active' : ''}`} onClick={onClick}>
      <div className={`modal-action-icon color-${color}`}><Icon size={15} /></div>
      <div className="modal-action-text">
        <span className="modal-action-title">{title}</span>
        <span className="modal-action-desc">{desc}</span>
      </div>
    </button>
  );
}

// ── Modal ─────────────────────────────────────────────────
export default function GameSettingsModal({ game, onClose, onRemoveLibrary, onUninstall, onAutoUpdateChange }) {
  const [activeTab, setActiveTab] = useState('version');

  const TAB_CONTENT = {
    version:  <VersionTab game={game} onAutoUpdateChange={onAutoUpdateChange} />,
    advanced: <AdvancedTab game={game} onRemoveLibrary={onRemoveLibrary} onUninstall={onUninstall} />,
  };

  return (
    <div className="modal-backdrop" onClick={e => e.target === e.currentTarget && onClose()}>
      <motion.div
        className="modal-window"
        initial={{ opacity: 0, scale: 0.95, y: 20 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        exit={{ opacity: 0, scale: 0.95, y: 20 }}
        transition={{ duration: 0.2, ease: 'easeOut' }}
      >
        {/* Header */}
        <div className="modal-header">
          <img
            src={`https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/${game.app_id}/capsule_sm_120.jpg`}
            className="modal-header-thumb"
            alt=""
            onError={e => e.target.style.display = 'none'}
          />
          <div className="modal-header-text">
            <h2 className="modal-title">{game.name}</h2>
            <p className="modal-subtitle">Game Settings</p>
          </div>
          <button className="modal-close-btn" onClick={onClose}><X size={18} /></button>
        </div>

        {/* Tabs */}
        <div className="modal-tabs">
          {TABS.map(tab => {
            const Icon = tab.icon;
            return (
              <button
                key={tab.id}
                className={`modal-tab ${activeTab === tab.id ? 'active' : ''}`}
                onClick={() => setActiveTab(tab.id)}
              >
                <Icon size={13} />
                {tab.label}
                {activeTab === tab.id && (
                  <motion.div className="modal-tab-bar" layoutId="modal-tab-bar" />
                )}
              </button>
            );
          })}
        </div>

        {/* Content */}
        <div className="modal-body">
          <AnimatePresence mode="wait">
            <motion.div
              key={activeTab}
              initial={{ opacity: 0, x: 10 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: -10 }}
              transition={{ duration: 0.15 }}
            >
              {TAB_CONTENT[activeTab]}
            </motion.div>
          </AnimatePresence>
        </div>
      </motion.div>
    </div>
  );
}
