export function catalogHasPack(entry, game) {
  if (game?.catalog_pack) return true;
  if (entry?.scene_release_exists || entry?.cracked) return true;
  const fixes = entry?.fixes;
  if (Array.isArray(fixes) && fixes.some((item) => item && item.href)) return true;
  return false;
}

export function packChip(entry, game) {
  if (catalogHasPack(entry, game)) {
    const ver = entry?.required_build || game?.crack_buildid || game?.crack_ver || '';
    return { kind: 'pack', label: ver ? `Pack ${ver}` : 'Pack' };
  }
  const raw = String(game?.crack_status || '').toLowerCase();
  const drm = String(game?.drm || entry?.drm || '').toLowerCase();
  if (raw === 'clean' || game?.denuvo_removed || drm === 'none' || drm.includes('drm-free')) {
    return { kind: 'clean', label: 'DRM-Free' };
  }
  return { kind: 'none', label: 'No pack' };
}
