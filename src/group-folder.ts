import path from 'path';
import { DATA_DIR, GROUPS_DIR } from './config.js';

// A group is a single path component. The shared directory is reserved.
export function isValidGroupFolder(folder: string): boolean {
  return (
    typeof folder === 'string' &&
    /^[a-z0-9][a-z0-9_-]{0,63}$/i.test(folder) &&
    folder.toLowerCase() !== 'global'
  );
}

export function assertValidGroupFolder(folder: string) {
  if (!isValidGroupFolder(folder))
    throw new Error(`Invalid group folder "${folder}"`);
}

export function resolveGroupFolderPath(folder: string) {
  assertValidGroupFolder(folder);
  return path.resolve(GROUPS_DIR, folder);
}

export function resolveGroupIpcPath(folder: string) {
  assertValidGroupFolder(folder);
  return path.resolve(DATA_DIR, 'ipc', folder);
}
