export const GAME_ACTION = {
  MANIFEST: 'manifest',
  DOWNLOAD_GAME: 'download_game',
  PLAY: 'play',
};

export function gamePrimaryAction(game) {
  if (!game) return GAME_ACTION.MANIFEST;
  if (game.installed) return GAME_ACTION.PLAY;
  if (game.manifest_only || game.steamidra_managed || game.in_library) {
    return GAME_ACTION.DOWNLOAD_GAME;
  }
  return GAME_ACTION.MANIFEST;
}

export function gameNeedsDownload(game) {
  return gamePrimaryAction(game) === GAME_ACTION.DOWNLOAD_GAME;
}

export function installViaSteam(appId) {
  const id = String(appId || '').trim();
  if (!id) return;
  if (window.Bridge?.install_game) window.Bridge.install_game(id);
  else if (window.Bridge?.open_url) window.Bridge.open_url(`steam://install/${id}`);
}

export function playViaSteam(appId) {
  const id = String(appId || '').trim();
  if (!id) return;
  if (window.Bridge?.launch_game) window.Bridge.launch_game(id);
  else if (window.Bridge?.open_url) window.Bridge.open_url(`steam://run/${id}`);
}

export function playOrInstall(game, { onDownloadManifest } = {}) {
  if (!game) return;
  const action = gamePrimaryAction(game);
  if (action === GAME_ACTION.DOWNLOAD_GAME) installViaSteam(game.app_id);
  else if (action === GAME_ACTION.PLAY) playViaSteam(game.app_id);
  else onDownloadManifest?.(game);
}
