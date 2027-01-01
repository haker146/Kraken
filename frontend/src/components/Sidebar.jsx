import React from 'react';
import {
  Home, Wrench, Store, BookOpen,
  Settings, FileText, Cloud, Zap, ChevronRight, Terminal, Sparkles,
  PanelLeftClose, PanelLeftOpen,
} from 'lucide-react';
import { useAppStore } from '../store/useAppStore';
import { useT } from '../lib/i18n';
import krakenLogo from '../assets/kraken.png';
import './Sidebar.css';

const NAV_ITEMS = [
  { id: 'home',       labelKey: 'nav.home',       icon: Home,     group: 'main' },
  { id: 'store',      labelKey: 'nav.store',      icon: Store,    group: 'main' },
  { id: 'library',    labelKey: 'nav.library',    icon: BookOpen, group: 'main' },
  { id: 'assistant',  labelKey: 'nav.assistant',  icon: Sparkles, group: 'main' },
  { id: 'fixgame',    labelKey: 'nav.fixgame',    icon: Zap,      group: 'tools' },
  { id: 'cloudsaves', labelKey: 'nav.cloudsaves', icon: Cloud,    group: 'tools' },
  { id: 'tools',      labelKey: 'nav.tools',      icon: Wrench,   group: 'tools' },
  { id: 'settings',   labelKey: 'nav.settings',   icon: Settings, group: 'bottom' },
  { id: 'logs',       labelKey: 'nav.logs',       icon: FileText, group: 'bottom' },
];

export default function Sidebar() {
  const t = useT();
  const activePage = useAppStore(s => s.activePage);
  const setActivePage = useAppStore(s => s.setActivePage);
  const steamStatus = useAppStore(s => s.steamStatus);
  const lumaCore = useAppStore(s => s.lumaCore);
  const collapsed = useAppStore(s => s.sidebarCollapsed);
  const toggleSidebar = useAppStore(s => s.toggleSidebar);
  const [avatarError, setAvatarError] = React.useState(false);

  React.useEffect(() => {
    setAvatarError(false);
  }, [steamStatus?.avatar_url, steamStatus?.running]);

  const isSteamRunning = Boolean(steamStatus.running);
  const showSteamAvatar = Boolean(isSteamRunning && steamStatus.avatar_url && !avatarError);
  const avatarSrc = showSteamAvatar ? steamStatus.avatar_url : krakenLogo;

  const groups = {
    main:   NAV_ITEMS.filter(i => i.group === 'main'),
    tools:  NAV_ITEMS.filter(i => i.group === 'tools'),
    bottom: NAV_ITEMS.filter(i => i.group === 'bottom'),
  };

  return (
    <aside className={`sidebar ${collapsed ? 'is-collapsed' : ''}`}>
      {/* Logo / User Profile */}
      <div className="sidebar-logo">
        <div className={`sidebar-logo-icon ${showSteamAvatar ? 'steam-avatar' : 'kraken-logo'}`}>
          <img
            key={showSteamAvatar ? (steamStatus.avatar_url || 'steam-avatar') : 'kraken-logo'}
            src={avatarSrc}
            alt="Kraken"
            onError={() => {
              if (showSteamAvatar) setAvatarError(true);
            }}
            draggable={false}
          />
        </div>
        {!collapsed && (
          <div className="sidebar-logo-info">
            <span className="sidebar-logo-text" title={isSteamRunning ? (steamStatus.persona_name || 'Kraken') : 'Kraken'}>
              {isSteamRunning ? (steamStatus.persona_name || 'Kraken') : 'Kraken'}
            </span>
            <span className="sidebar-logo-sub">
              {isSteamRunning ? t('sidebar.steamConnected') : t('sidebar.steamOffline')}
            </span>
            <span className={`sidebar-luma ${lumaCore?.missing ? 'is-missing' : lumaCore?.update_available ? 'is-update' : ''}`}>
              {lumaCore?.missing
                ? t('sidebar.lumaMissing')
                : lumaCore?.installed
                  ? `LumaCore ${lumaCore.installed}`
                  : 'LumaCore'}
            </span>
          </div>
        )}
        <button
          type="button"
          className="sidebar-collapse-btn"
          onClick={toggleSidebar}
          title={collapsed ? t('nav.expand') : t('nav.collapse')}
          aria-label={collapsed ? t('nav.expand') : t('nav.collapse')}
        >
          {collapsed ? <PanelLeftOpen size={15} /> : <PanelLeftClose size={15} />}
        </button>
      </div>

      {/* Nav Main */}
      <nav className="sidebar-nav">
        <NavGroup items={groups.main} active={activePage} onSelect={setActivePage} collapsed={collapsed} t={t} />

        {!collapsed && (
          <div className="sidebar-separator">
            <span>{t('nav.group.tools')}</span>
          </div>
        )}
        {collapsed && <div className="sidebar-divider" />}

        <NavGroup items={groups.tools} active={activePage} onSelect={setActivePage} collapsed={collapsed} t={t} />
      </nav>

      {/* Bottom */}
      <div className="sidebar-bottom">
        <button
          type="button"
          className={`steam-pill ${steamStatus.connected ? 'connected' : 'disconnected'}`}
          onClick={() => setActivePage('settings')}
          title={steamStatus.label || (isSteamRunning ? t('sidebar.steamConnected') : t('sidebar.steamOffline'))}
        >
          <span className="steam-dot" />
          {!collapsed && <span className="steam-label">{steamStatus.label}</span>}
        </button>
        {!collapsed && (lumaCore?.missing || lumaCore?.update_available) && (
          <button
            type="button"
            className="luma-pill"
            onClick={() => window.dispatchEvent(new Event('open_lumacore_modal'))}
          >
            {lumaCore.missing ? t('sidebar.lumaSetup') : t('sidebar.lumaUpdate')}
          </button>
        )}
        {!collapsed && lumaCore?.restart_needed && (
          <button
            type="button"
            className="luma-pill is-restart"
            onClick={() => window.Bridge?.restart_steam?.()}
          >
            {t('sidebar.restartSteam')}
          </button>
        )}

        <NavGroup items={groups.bottom} active={activePage} onSelect={setActivePage} collapsed={collapsed} t={t} />

        <div className="sidebar-op-console">
          <button
            type="button"
            className="op-console-btn"
            onClick={() => window.dispatchEvent(new CustomEvent('open_dev_console'))}
            title={`${t('nav.console')} (Ctrl+~)`}
          >
            <Terminal size={14} className="op-console-icon" />
            {!collapsed && <span className="op-console-label">{t('nav.console')}</span>}
          </button>
        </div>
      </div>
    </aside>
  );
}

function NavGroup({ items, active, onSelect, collapsed, t }) {
  return (
    <ul className="nav-list">
      {items.map(item => (
        <NavItem
          key={item.id}
          item={item}
          label={t(item.labelKey)}
          active={active === item.id}
          onSelect={onSelect}
          collapsed={collapsed}
        />
      ))}
    </ul>
  );
}

function NavItem({ item, label, active, onSelect, collapsed }) {
  const Icon = item.icon;
  return (
    <li>
      <button
        type="button"
        className={`nav-item ${active ? 'active' : ''}`}
        onClick={() => onSelect(item.id)}
        title={label}
        aria-current={active ? 'page' : undefined}
      >
        {active && <span className="nav-indicator" />}
        <Icon size={16} className="nav-icon" />
        {!collapsed && <span className="nav-label">{label}</span>}
        {!collapsed && active && <ChevronRight size={13} className="nav-chevron" />}
      </button>
    </li>
  );
}
