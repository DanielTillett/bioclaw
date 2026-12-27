import fs from 'fs';
import path from 'path';

import { BACKUP_DIR, NANOCLAW_DIR, STATE_FILE } from './constants.js';
import { copyFile, filesUnder, projectPath } from './fs-utils.js';

const tombstone = '.tombstone';

export function createBackup(filePaths: string[]): void {
  fs.mkdirSync(BACKUP_DIR, { recursive: true });
  for (const file of new Set(filePaths)) {
    const relative = projectPath(file);
    const destination = path.join(BACKUP_DIR, relative);
    if (fs.existsSync(relative)) copyFile(relative, destination);
    else {
      fs.mkdirSync(path.dirname(destination), { recursive: true });
      fs.writeFileSync(destination + tombstone, '');
    }
  }
}

export function restoreBackup(): void {
  for (const file of filesUnder(BACKUP_DIR)) {
    if (file.endsWith(tombstone)) {
      fs.rmSync(projectPath(file.slice(0, -tombstone.length)), { force: true });
    } else {
      copyFile(path.join(BACKUP_DIR, file), projectPath(file));
    }
  }
}

export function clearBackup(): void {
  fs.rmSync(BACKUP_DIR, { recursive: true, force: true });
}

// An unresolved merge leaves both the conflict markers and the backup intact.
export async function withBackup<
  T extends { success: boolean; backupPending?: boolean },
>(files: string[], action: () => T | Promise<T>): Promise<T> {
  if (filesUnder(BACKUP_DIR).length)
    throw new Error('Backup pending. Resolve or restore it before continuing.');
  try {
    createBackup([...files, path.join(NANOCLAW_DIR, STATE_FILE)]);
  } catch (error) {
    clearBackup();
    throw error;
  }
  let result: T | undefined;
  try {
    result = await action();
    return result;
  } finally {
    if (!result?.backupPending) {
      if (!result?.success) restoreBackup();
      clearBackup();
    }
  }
}
