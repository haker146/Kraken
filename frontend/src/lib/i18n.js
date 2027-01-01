import { useAppStore } from '../store/useAppStore';

export const LANG_STORAGE_KEY = 'kraken_lang';
export const DEFAULT_LANG = 'pl';

export function normalizeLang(value) {
  return value === 'en' ? 'en' : 'pl';
}

export function readStoredLang() {
  try {
    return normalizeLang(localStorage.getItem(LANG_STORAGE_KEY));
  } catch {
    return DEFAULT_LANG;
  }
}

export function persistLang(value) {
  const lang = normalizeLang(value);
  try {
    localStorage.setItem(LANG_STORAGE_KEY, lang);
  } catch { /* ignore */ }
  document.documentElement.setAttribute('lang', lang);
  return lang;
}

const DICT = {
  pl: {
    // Sidebar
    'nav.group.main': 'Przegląd',
    'nav.group.tools': 'Narzędzia',
    'nav.group.system': 'System',
    'nav.home': 'Start',
    'nav.store': 'Sklep',
    'nav.library': 'Biblioteka',
    'nav.assistant': 'Asystent',
    'nav.fixgame': 'Fix Game',
    'nav.cloudsaves': 'Zapisy w chmurze',
    'nav.tools': 'Narzędzia',
    'nav.settings': 'Ustawienia',
    'nav.logs': 'Logi',
    'nav.console': 'Konsola',
    'nav.collapse': 'Zwiń panel boczny',
    'nav.expand': 'Rozwiń panel boczny',
    'sidebar.steamConnected': 'Steam połączony',
    'sidebar.steamOffline': 'Steam offline',
    'sidebar.lumaMissing': 'LumaCore: brak',
    'sidebar.lumaSetup': 'Skonfiguruj LumaCore',
    'sidebar.lumaUpdate': 'Aktualizuj LumaCore',
    'sidebar.restartSteam': 'Restartuj Steam',

    // Common
    'common.loading': 'Ładowanie…',
    'common.retry': 'Spróbuj ponownie',
    'common.home': 'Wróć do Start',
    'common.save': 'Zapisz zmiany',
    'common.saved': 'Zapisano',
    'common.cancel': 'Anuluj',
    'common.revert': 'Cofnij',
    'common.close': 'Zamknij',
    'common.search': 'Szukaj…',
    'common.refresh': 'Odśwież',
    'common.unsaved': 'Masz niezapisane zmiany',
    'common.errorLoad': 'Nie udało się wczytać tej strony.',
    'common.noResults': 'Brak wyników dla wybranych kryteriów.',
    'common.clearFilters': 'Wyczyść filtry',
    'common.grid': 'Siatka',
    'common.list': 'Lista',
    'common.on': 'Wł.',
    'common.off': 'Wył.',

    // Download drawer
    'dl.title': 'Kolejka zadań',
    'dl.downloading': 'Pobieranie',
    'dl.queued': 'W kolejce',
    'dl.paused': 'Wstrzymano',
    'dl.inQueue': 'w kolejce',
    'dl.pause': 'Wstrzymaj',
    'dl.resume': 'Wznów',
    'dl.remove': 'Usuń z kolejki',
    'dl.empty': 'Brak aktywnych zadań.',
    'dl.details': 'Szczegóły',

    // Library
    'lib.title': 'Biblioteka',
    'lib.searchPlaceholder': 'Szukaj w bibliotece…',
    'lib.scan': 'Skanuj',
    'lib.scanning': 'Skanowanie…',
    'lib.emptyTitle': 'Brak gier w tym widoku',
    'lib.emptyDesc': 'Zmień filtr albo przeskanuj folder Steam, aby odświeżyć listę.',
    'lib.col.game': 'Gra',
    'lib.col.appId': 'App ID',
    'lib.col.build': 'Build',
    'lib.col.status': 'Status',
    'lib.col.sync': 'Sync',
    'lib.col.size': 'Rozmiar',
    'lib.filter.all': 'Wszystkie',
    'lib.filter.playable_now': 'Gotowe',
    'lib.filter.kraken_unlock': 'Kraken unlock',
    'lib.filter.owned': 'Posiadane',
    'lib.filter.crack_for_your_build': 'Na mój build',
    'lib.filter.crack_stale': 'Nieaktualne',
    'lib.filter.denuvo_removed': 'Bez Denuvo',
    'lib.filter.watchlist': 'Obserwowane',

    // Settings
    'settings.title': 'Ustawienia',
    'settings.subtitle': 'Klucze API, kolejność źródeł, ścieżki, wygląd i integracja ze Steam.',
    'settings.searchPlaceholder': 'Szukaj opcji…',
    'settings.appearance.title': 'Wygląd i język',
    'settings.language.title': 'Język interfejsu',
    'settings.language.desc': 'Przełącza język nawigacji, biblioteki, ustawień i komunikatów.',
    'settings.lite.title': 'Tryb lekki (mniej animacji i blura)',
    'settings.lite.desc': 'Wyłącza ciężkie efekty SVG i ogranicza backdrop-filter w QtWebEngine.',
    'settings.sidebar.title': 'Domyślnie zwinięty panel boczny',
    'settings.sidebar.desc': 'Daje więcej miejsca na zawartość przy mniejszym oknie (960×700).',

    // Command Palette
    'cmd.placeholder': 'Szukaj gier, stron lub wpisz App ID…',
    'cmd.empty': 'Nie znaleziono pasujących pozycji.',
    'cmd.pages': 'Strony',

    // Cloud Saves
    'cloud.emptyTitle': 'Google Drive nie jest połączony',
    'cloud.emptyDesc': 'Połącz konto, aby automatycznie synchronizować zapisy gier.',

    // App Self-Update
    'update.title': 'Dostępna nowa wersja Kraken',
    'update.noNotes': 'Brak opisu zmian dla tej wersji.',
    'update.silentHint': 'Instalacja przebiegnie w tle bez dodatkowego kreatora. Kraken zrestartuje się automatycznie.',
    'update.manualHint': 'Automatyczna instalacja działa w zbudowanej wersji Windows (.exe). Możesz pobrać wydanie z GitHuba.',
    'update.stageChecking': 'Sprawdzanie paczki aktualizacji…',
    'update.stageDownloading': 'Pobieranie aktualizacji…',
    'update.stageInstalling': 'Instalowanie i restartowanie Kraken…',
    'update.stageRestarting': 'Kraken uruchomi się ponownie za chwilę…',
    'update.skip': 'Pomiń tę wersję',
    'update.later': 'Później',
    'update.installNow': 'Zainstaluj teraz',
    'update.installingBtn': 'Aktualizowanie…',
    'update.openRelease': 'Otwórz wydanie',
    'update.errorGeneric': 'Aktualizacja nie powiodła się.',
  },
  en: {
    // Sidebar
    'nav.group.main': 'Browse',
    'nav.group.tools': 'Tools',
    'nav.group.system': 'System',
    'nav.home': 'Home',
    'nav.store': 'Store',
    'nav.library': 'Library',
    'nav.assistant': 'Assistant',
    'nav.fixgame': 'Fix Game',
    'nav.cloudsaves': 'Cloud Saves',
    'nav.tools': 'Tools',
    'nav.settings': 'Settings',
    'nav.logs': 'Logs',
    'nav.console': 'Console',
    'nav.collapse': 'Collapse sidebar',
    'nav.expand': 'Expand sidebar',
    'sidebar.steamConnected': 'Steam Connected',
    'sidebar.steamOffline': 'Steam Offline',
    'sidebar.lumaMissing': 'LumaCore: missing',
    'sidebar.lumaSetup': 'Setup LumaCore',
    'sidebar.lumaUpdate': 'Update LumaCore',
    'sidebar.restartSteam': 'Restart Steam',

    // Common
    'common.loading': 'Loading…',
    'common.retry': 'Retry',
    'common.home': 'Back to Home',
    'common.save': 'Save changes',
    'common.saved': 'Saved',
    'common.cancel': 'Cancel',
    'common.revert': 'Revert',
    'common.close': 'Close',
    'common.search': 'Search…',
    'common.refresh': 'Refresh',
    'common.unsaved': 'You have unsaved changes',
    'common.errorLoad': 'This page failed to load.',
    'common.noResults': 'No results match your criteria.',
    'common.clearFilters': 'Clear filters',
    'common.grid': 'Grid',
    'common.list': 'List',
    'common.on': 'On',
    'common.off': 'Off',

    // Download drawer
    'dl.title': 'Task Queue',
    'dl.downloading': 'Downloading',
    'dl.queued': 'Queued',
    'dl.paused': 'Paused',
    'dl.inQueue': 'in queue',
    'dl.pause': 'Pause',
    'dl.resume': 'Resume',
    'dl.remove': 'Remove from queue',
    'dl.empty': 'No active tasks.',
    'dl.details': 'Details',

    // Library
    'lib.title': 'Library',
    'lib.searchPlaceholder': 'Search library…',
    'lib.scan': 'Scan',
    'lib.scanning': 'Scanning…',
    'lib.emptyTitle': 'No games in this view',
    'lib.emptyDesc': 'Adjust your filter or rescan your Steam library.',
    'lib.col.game': 'Game',
    'lib.col.appId': 'App ID',
    'lib.col.build': 'Build',
    'lib.col.status': 'Status',
    'lib.col.sync': 'Sync',
    'lib.col.size': 'Size',
    'lib.filter.all': 'All',
    'lib.filter.playable_now': 'Ready',
    'lib.filter.kraken_unlock': 'Kraken unlock',
    'lib.filter.owned': 'Owned',
    'lib.filter.crack_for_your_build': 'Pack for my build',
    'lib.filter.crack_stale': 'Stale',
    'lib.filter.denuvo_removed': 'Denuvo removed',
    'lib.filter.watchlist': 'Watchlist',

    // Settings
    'settings.title': 'Settings',
    'settings.subtitle': 'API keys, manifest sources, paths, appearance, and Steam integration.',
    'settings.searchPlaceholder': 'Filter options…',
    'settings.appearance.title': 'Appearance & Language',
    'settings.language.title': 'Interface language',
    'settings.language.desc': 'Switches language across navigation, library, settings, and prompts.',
    'settings.lite.title': 'Lite mode (reduced motion & blur)',
    'settings.lite.desc': 'Disables heavy SVG scenes and limits backdrop-filter in QtWebEngine.',
    'settings.sidebar.title': 'Collapse sidebar by default',
    'settings.sidebar.desc': 'Gives more content space on smaller windows (960×700).',

    // Command Palette
    'cmd.placeholder': 'Search games, pages, or enter App ID…',
    'cmd.empty': 'No matching items found.',
    'cmd.pages': 'Pages',

    // Cloud Saves
    'cloud.emptyTitle': 'Google Drive is not connected',
    'cloud.emptyDesc': 'Connect your account to sync game saves automatically.',

    // App Self-Update
    'update.title': 'New Kraken Version Available',
    'update.noNotes': 'No release notes provided for this version.',
    'update.silentHint': 'The update installs silently in the background with no wizard. Kraken will restart automatically.',
    'update.manualHint': 'Automatic in-app install is available in the packaged Windows build. Download the release from GitHub.',
    'update.stageChecking': 'Checking update package…',
    'update.stageDownloading': 'Downloading update…',
    'update.stageInstalling': 'Installing and restarting Kraken…',
    'update.stageRestarting': 'Kraken will relaunch in a moment…',
    'update.skip': 'Skip this version',
    'update.later': 'Later',
    'update.installNow': 'Install now',
    'update.installingBtn': 'Updating…',
    'update.openRelease': 'Open release',
    'update.errorGeneric': 'Update failed.',
  },
};

export function translate(lang, key, fallback) {
  const table = DICT[normalizeLang(lang)] || DICT[DEFAULT_LANG];
  return table[key] ?? DICT.en[key] ?? fallback ?? key;
}

export function useT() {
  const lang = useAppStore((s) => s.lang);
  return (key, fallback) => translate(lang, key, fallback);
}
