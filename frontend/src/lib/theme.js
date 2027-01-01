export const UI_THEMES = [
  {
    id: 'default',
    name: 'Deep Obsidian',
    blurb: 'Neutralny grafit, jeden cyjanowy akcent, cienkie ramki 1px — czysty, szybki i czytelny.',
    appId: null,
    fx: [],
    swatch: 'linear-gradient(135deg, #090c12 0%, #171f2c 55%, #38bdf8 100%)',
    colors: { bg: '#090c12', accent: '#38bdf8', secondary: '#171f2c' },
  },
  {
    id: 'hogwarts',
    name: 'Hogwarts Legacy',
    blurb: 'Burgund, złoto i łagodna atmosfera zamku.',
    appId: '990080',
    fx: ['embers', 'mist'],
    swatch: 'linear-gradient(135deg, #d4af37 0%, #3b1418 45%, #7b2d3b 100%)',
    colors: { bg: '#14080a', accent: '#d4af37', secondary: '#7b2d3b' },
  },
  {
    id: 'cyberpunk',
    name: 'Cyberpunk 2077',
    blurb: 'Wyrazisty kontrast: neonowy żółty + cyjan, deszcz i scanlines.',
    appId: '1091500',
    fx: ['rain', 'scanlines', 'chroma'],
    swatch: 'linear-gradient(135deg, #fcee0a 0%, #050508 46%, #00f0ff 100%)',
    colors: { bg: '#050508', accent: '#fcee0a', secondary: '#00f0ff' },
  },
  {
    id: 'rdr2',
    name: 'Red Dead Redemption 2',
    blurb: 'Ciemna sepia westernu z subtelnym ziarnem filmu.',
    appId: '1174180',
    fx: ['dust', 'grain'],
    swatch: 'linear-gradient(135deg, #d4893a 0%, #1a0e08 48%, #8b3a1f 100%)',
    colors: { bg: '#1a0e08', accent: '#d4893a', secondary: '#8b3a1f' },
  },
  {
    id: 'indiana',
    name: 'Indiana Jones and the Great Circle',
    blurb: 'Piaskowiec i rdza, ciepłe akcenty oraz delikatne światło.',
    appId: '2677660',
    fx: ['sand', 'godrays'],
    swatch: 'linear-gradient(135deg, #c45c26 0%, #1c140c 46%, #c4a574 100%)',
    colors: { bg: '#1c140c', accent: '#c45c26', secondary: '#c4a574' },
  },
];

export const DEFAULT_UI_THEME = 'default';
const STORAGE_KEY = 'kraken_ui_theme';
const LITE_STORAGE_KEY = 'kraken_lite_mode';
const THEME_IDS = new Set(UI_THEMES.map((t) => t.id));

export function getUiTheme(id) {
  return UI_THEMES.find((t) => t.id === id) || UI_THEMES[0];
}

export function normalizeUiTheme(value) {
  return THEME_IDS.has(value) ? value : DEFAULT_UI_THEME;
}

export function readStoredUiTheme() {
  try {
    return normalizeUiTheme(localStorage.getItem(STORAGE_KEY));
  } catch {
    return DEFAULT_UI_THEME;
  }
}

export function applyUiTheme(value) {
  const theme = normalizeUiTheme(value);
  document.documentElement.setAttribute('data-theme', theme);
  try {
    localStorage.setItem(STORAGE_KEY, theme);
  } catch { /* ignore */ }
  return theme;
}

export function readStoredLiteMode() {
  try {
    const raw = localStorage.getItem(LITE_STORAGE_KEY);
    if (raw === null) return true; // default on for crisp QtWebEngine performance
    return raw === '1' || raw === 'true';
  } catch {
    return true;
  }
}

export function applyLiteMode(enabled) {
  const flag = Boolean(enabled);
  document.documentElement.setAttribute('data-lite', flag ? 'true' : 'false');
  try {
    localStorage.setItem(LITE_STORAGE_KEY, flag ? '1' : '0');
  } catch { /* ignore */ }
  return flag;
}

export function themeBackdropUrls(appId) {
  if (!appId) return [];
  return [
    `https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/${appId}/library_hero.jpg`,
    `https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/${appId}/library_hero_2x.jpg`,
    `https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/${appId}/page_bg_generated_v6b.jpg`,
    `https://cdn.cloudflare.steamstatic.com/steam/apps/${appId}/library_hero.jpg`,
  ];
}
