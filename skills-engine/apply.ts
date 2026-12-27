import { execSync } from 'child_process';
import fs from 'fs';

import { withBackup } from './backup.js';
import { isCustomizeActive } from './customize.js';
import { message } from './fs-utils.js';
import { initNanoclawDir } from './init.js';
import { withLock } from './lock.js';
import {
  checkConflicts,
  checkCoreVersion,
  checkDependencies,
  checkSystemVersion,
  readManifest,
} from './manifest.js';
import { loadPathRemap } from './path-remap.js';
import { applyFiles, backupFiles, planFiles } from './skill-files.js';
import {
  computeFileHash,
  hashFiles,
  readState,
  recordSkillApplication,
  statePath,
} from './state.js';
import { applyStructured, structuredFiles } from './structured.js';
import type { ApplyResult, SkillManifest, SkillState } from './types.js';

function preflight(
  manifest: SkillManifest,
  state: SkillState,
): string | undefined {
  const { error } = checkSystemVersion(manifest);
  if (error) return error;
  const { warning } = checkCoreVersion(manifest, state);
  if (warning) console.log(`Warning: ${warning}`);
  if (isCustomizeActive())
    return 'A customize session is active. Run commitCustomize() or abortCustomize() first.';

  const names = new Set(state.applied_skills.map((skill) => skill.name));
  const { missing } = checkDependencies(manifest, names);
  if (missing.length) return `Missing dependencies: ${missing.join(', ')}`;
  const { conflicting } = checkConflicts(manifest, names);
  if (conflicting.length)
    return `Conflicting skills: ${conflicting.join(', ')}`;
}

export async function applySkill(skillDir: string): Promise<ApplyResult> {
  const manifest = readManifest(skillDir);
  const { skill, version, test } = manifest;
  const fail = (error: string): ApplyResult => ({
    success: false,
    skill,
    version,
    error,
  });

  return withLock<ApplyResult>(async () => {
    if (!fs.existsSync(statePath)) initNanoclawDir();
    const state = readState();
    const error = preflight(manifest, state);
    if (error) return fail(error);

    const root = process.cwd();
    const plan = planFiles(manifest, skillDir, root, loadPathRemap(state));
    const drift = plan.modifies
      .filter(
        ({ current, base }) =>
          fs.existsSync(current) &&
          fs.existsSync(base) &&
          computeFileHash(current) !== computeFileHash(base),
      )
      .map((file) => file.name);
    const untrackedChanges = drift.length ? drift : undefined;
    if (untrackedChanges) {
      console.log(`Drift detected in: ${drift.join(', ')}`);
      console.log('Three-way merge will be used to reconcile changes.');
    }

    let files: string[];
    try {
      files = backupFiles(plan);
    } catch (err) {
      return fail(`File operations failed: ${message(err)}`);
    }
    return withBackup<ApplyResult>([...files, ...structuredFiles], () => {
      const { conflicts, error } = applyFiles(plan, false);
      if (error) return fail(error);
      if (conflicts.length) {
        return {
          ...fail(
            `Merge conflicts in: ${conflicts.join(', ')}. Resolve manually then run recordSkillApplication(). Call clearBackup() after resolution or restoreBackup() + clearBackup() to abort.`,
          ),
          mergeConflicts: conflicts,
          backupPending: true,
          untrackedChanges,
        };
      }

      applyStructured([manifest], root, false);
      for (const command of manifest.post_apply ?? []) {
        try {
          execSync(command, { stdio: 'pipe', cwd: root, timeout: 120_000 });
        } catch (err) {
          return fail(
            `post_apply command failed: ${command} — ${message(err)}`,
          );
        }
      }
      const outcomes = test
        ? { ...manifest.structured, test }
        : manifest.structured;
      recordSkillApplication(
        skill,
        version,
        hashFiles(plan.files),
        outcomes && Object.keys(outcomes).length ? outcomes : undefined,
      );
      if (test) {
        try {
          execSync(test, { stdio: 'pipe', cwd: root, timeout: 120_000 });
        } catch (err) {
          return fail(`Tests failed: ${message(err)}`);
        }
      }
      return { success: true, skill, version, untrackedChanges };
    });
  });
}
