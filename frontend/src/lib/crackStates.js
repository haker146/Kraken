/** Labels for the backend crack-status contract. Do not invent a fourth meaning of "cracked". */

export const BADGE_META = {
  unlocked: { label: 'Ready', cls: 'unlocked', tone: 'green' },
  crack_stale: { label: 'Crack stale', cls: 'stale', tone: 'yellow' },
  build_mismatch: { label: 'Build mismatch', cls: 'mismatch', tone: 'red' },
  crack_for_build: { label: 'Crack for this build', cls: 'for-build', tone: 'green' },
  denuvo_removed: { label: 'Denuvo removed', cls: 'clean', tone: 'green' },
  drm_free: { label: 'DRM-Free', cls: 'clean', tone: 'green' },
  scene_exists: { label: 'Scene release', cls: 'cracked', tone: 'yellow' },
  locked: { label: 'Not playable', cls: 'locked', tone: 'red' },
  unknown: { label: 'Unknown', cls: 'locked', tone: 'yellow' },
};

export function badgeOf(info) {
  const id = info?.badge || (
    info?.playable_now ? 'unlocked'
      : info?.crack_stale ? 'crack_stale'
        : info?.denuvo_removed ? 'denuvo_removed'
          : info?.crack_for_your_build ? 'crack_for_build'
            : info?.scene_release_exists ? 'scene_exists'
              : 'unknown'
  );
  return { id, ...(BADGE_META[id] || BADGE_META.unknown) };
}

export function sceneReleaseExists(info) {
  return Boolean(info?.scene_release_exists || info?.catalog_found || info?.can_install);
}
