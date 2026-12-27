import fs from 'fs';
import path from 'path';

import { withBackup } from './backup.js';
import { BACKUP_DIR, BASE_DIR, NANOCLAW_DIR } from './constants.js';
import { copyDir, copyFile, filesUnder, syncFile } from './fs-utils.js';
import { withLock } from './lock.js';
import { diffFromBase, mergeFile } from './merge.js';
import { readState, refreshHashes, trackedFiles, writeState } from './state.js';
import type { RebaseResult } from './types.js';

function replaceBase(source: string, tracked: Set<string>): string[] {
  fs.rmSync(BASE_DIR, { recursive: true, force: true });
  copyDir(source, BASE_DIR);
  copyDir(source, process.cwd());

  // The backup already holds both sides of the old working tree.
  const conflicts: string[] = [];
  for (const file of tracked) {
    const saved = path.join(BACKUP_DIR, file);
    const ancestor = path.join(BACKUP_DIR, BASE_DIR, file);
    if (!fs.existsSync(saved) || !fs.existsSync(path.join(BASE_DIR, file)))
      continue;
    if (fs.readFileSync(saved).equals(fs.readFileSync(file))) continue;
    if (!fs.existsSync(ancestor)) copyFile(saved, file);
    else if (!mergeFile(file, ancestor, saved).clean) conflicts.push(file);
  }
  return conflicts;
}

export async function rebase(newBasePath?: string): Promise<RebaseResult> {
  return withLock<RebaseResult>(async () => {
    const state = readState();
    if (!state.applied_skills.length) {
      return {
        success: false,
        filesInPatch: 0,
        error: 'No skills applied. Nothing to rebase.',
      };
    }

    const tracked = new Set([...trackedFiles(state), ...filesUnder(BASE_DIR)]);
    const incoming = newBasePath ? filesUnder(newBasePath) : [];
    const patchFile = path.resolve(NANOCLAW_DIR, 'combined.patch');
    const files = [...tracked, ...incoming].flatMap((file) => [
      file,
      path.join(BASE_DIR, file),
    ]);
    return withBackup<RebaseResult>([...files, patchFile], () => {
      const patches = [...tracked].map(diffFromBase).filter(Boolean);
      fs.writeFileSync(patchFile, patches.join(''));
      const filesInPatch = patches.length;

      if (newBasePath) {
        const mergeConflicts = replaceBase(path.resolve(newBasePath), tracked);
        if (mergeConflicts.length) {
          return {
            success: false,
            patchFile,
            filesInPatch,
            mergeConflicts,
            backupPending: true,
            error: `Merge conflicts in: ${mergeConflicts.join(', ')}. Resolve manually then call clearBackup(), or restoreBackup() + clearBackup() to abort.`,
          };
        }
      } else {
        for (const file of tracked) syncFile(file, path.join(BASE_DIR, file));
      }

      refreshHashes(state);
      delete state.custom_modifications;
      state.rebased_at = new Date().toISOString();
      writeState(state);
      return {
        success: true,
        patchFile,
        filesInPatch,
        rebased_at: state.rebased_at,
      };
    });
  });
}
