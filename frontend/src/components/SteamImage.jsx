import { useEffect, useMemo, useState } from 'react';

function pushUrl(urls, url) {
  if (!url || typeof url !== 'string') return;
  const trimmed = url.trim();
  if (!trimmed || urls.includes(trimmed)) return;
  urls.push(trimmed);
}

const LOW_RES_STEAM_ART = /capsule_sm_120|capsule_231x87|capsule_184x69|capsule_177x101/i;
const HASHED_ART = /\/apps\/\d+\/[0-9a-f]{12,}\//i;
const STEAM_HOSTS = [
  'https://shared.akamai.steamstatic.com/store_item_assets/steam/apps',
  'https://cdn.cloudflare.steamstatic.com/steam/apps',
  'https://cdn.akamai.steamstatic.com/steam/apps',
  'https://steamcdn-a.akamaihd.net/steam/apps',
];

function addAsset(urls, id, file, hostLimit = 2) {
  if (!id) return;
  for (const host of STEAM_HOSTS.slice(0, hostLimit)) {
    pushUrl(urls, `${host}/${id}/${file}`);
  }
}

export function steamImageChain(appId, { src, kind = 'header' } = {}) {
  const id = String(appId || '').trim();
  const urls = [];
  const srcTrim = typeof src === 'string' ? src.trim() : '';
  const hashed = Boolean(srcTrim && HASHED_ART.test(srcTrim));
  const srcIsLow = Boolean(srcTrim && LOW_RES_STEAM_ART.test(srcTrim));

  // Hashed Steam folders are per-asset. Do not probe sibling filenames in the
  // same hash directory — library_600x900.jpg is not next to header.jpg.
  if (hashed || (srcTrim && !srcIsLow)) {
    pushUrl(urls, srcTrim);
  }
  if (!id) {
    if (srcTrim) pushUrl(urls, srcTrim);
    return urls;
  }
  if (kind === 'cover') {
    addAsset(urls, id, 'library_capsule.jpg');
    addAsset(urls, id, 'library_600x900.jpg');
    addAsset(urls, id, 'library_600x900_2x.jpg', 1);
    addAsset(urls, id, 'hero_capsule.jpg');
    addAsset(urls, id, 'header.jpg');
    addAsset(urls, id, 'capsule_616x353.jpg');
    addAsset(urls, id, 'library_hero.jpg', 1);
    addAsset(urls, id, 'capsule_231x87.jpg');
  } else if (kind === 'hero') {
    addAsset(urls, id, 'library_hero.jpg');
    addAsset(urls, id, 'library_hero_2x.jpg');
    addAsset(urls, id, 'page_bg_generated_v6b.jpg');
    addAsset(urls, id, 'page_bg_generated.jpg', 1);
    addAsset(urls, id, 'hero_capsule.jpg');
    addAsset(urls, id, 'header.jpg');
    addAsset(urls, id, 'capsule_616x353.jpg');
    addAsset(urls, id, 'library_600x900.jpg');
  } else if (kind === 'wide') {
    addAsset(urls, id, 'capsule_616x353.jpg');
    addAsset(urls, id, 'header.jpg');
    addAsset(urls, id, 'hero_capsule.jpg');
    addAsset(urls, id, 'library_hero.jpg', 1);
    addAsset(urls, id, 'library_600x900.jpg', 1);
    addAsset(urls, id, 'capsule_231x87.jpg');
  } else if (kind === 'logo') {
    addAsset(urls, id, 'logo.png');
    addAsset(urls, id, 'logo_2x.png');
    addAsset(urls, id, 'library_logo.png');
    addAsset(urls, id, 'library_logo_2x.png', 1);
  } else {
    addAsset(urls, id, 'capsule_231x87.jpg');
    addAsset(urls, id, 'header.jpg');
    addAsset(urls, id, 'capsule_616x353.jpg');
  }
  if (srcTrim) pushUrl(urls, srcTrim);
  return urls;
}

export default function SteamImage({
  appId,
  alt = '',
  className = '',
  src,
  kind = 'header',
  onReady,
  loading = 'lazy',
  ...rest
}) {
  const chain = useMemo(
    () => steamImageChain(appId, { src, kind }),
    [appId, src, kind],
  );
  const [idx, setIdx] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [dead, setDead] = useState(false);
  const letter = (alt || '').trim().charAt(0) || '?';

  useEffect(() => {
    setIdx(0);
    setLoaded(false);
    setDead(false);
  }, [appId, src, kind]);

  return (
    <div className={`steam-img-wrap ${className}`.trim()} {...rest}>
      <div className="steam-img-fallback" aria-hidden="true">
        <span>{letter}</span>
      </div>
      {!dead && chain[idx] ? (
        <img
          key={`${appId}-${kind}-${idx}`}
          className={loaded ? 'is-loaded' : 'is-loading'}
          src={chain[idx]}
          alt={alt}
          draggable={false}
          decoding="async"
          loading={loading}
          referrerPolicy="no-referrer"
          onLoad={(e) => {
            const img = e.currentTarget;
            if (img.naturalWidth < 32 || img.naturalHeight < 32) {
              setLoaded(false);
              setIdx((i) => {
                if (i + 1 < chain.length) return i + 1;
                setDead(true);
                return i;
              });
              return;
            }
            setLoaded(true);
            onReady?.();
          }}
          onError={() => {
            setLoaded(false);
            setIdx((i) => {
              if (i + 1 < chain.length) return i + 1;
              setDead(true);
              return i;
            });
          }}
        />
      ) : null}
    </div>
  );
}

export function SteamLogo({ appId, name = '', src = '', className = '', titleClassName = '' }) {
  const chain = useMemo(
    () => steamImageChain(appId, { src, kind: 'logo' }),
    [appId, src],
  );
  const [idx, setIdx] = useState(0);
  const [dead, setDead] = useState(false);

  useEffect(() => {
    setIdx(0);
    setDead(false);
  }, [appId, src]);

  if (dead || !chain[idx]) {
    return name ? <h1 className={titleClassName || className}>{name}</h1> : null;
  }

  return (
    <img
      key={`${appId}-${idx}-${chain[idx]}`}
      className={className}
      src={chain[idx]}
      alt={name}
      draggable={false}
      decoding="async"
      referrerPolicy="no-referrer"
      onError={() => {
        if (idx + 1 < chain.length) setIdx(idx + 1);
        else setDead(true);
      }}
    />
  );
}
