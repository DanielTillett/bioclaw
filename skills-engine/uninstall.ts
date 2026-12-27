import { execFileSync, execSync } from 'child_process';
import fs from 'fs';
import path from 'path';

import { withBackup } from './backup.js';
import { message, projectPath } from './fs-utils.js';
import { withLock } from './lock.js';
import { readManifest } from './manifest.js';
import { loadPathRemap, resolvePathRemap } from './path-remap.js';
import { findSkillDir, replayPlans, type ReplayPlan } from './replay.js';
import { backupFiles, planFiles, resetFiles } from './skill-files.js';
import { readState, refreshHashes, trackedFiles, writeState } from './state.js';
import { structuredFiles } from './structured.js';
import type { AppliedSkill, UninstallResult } from './types.js';

function runTests(skills: AppliedSkill[]) {
  const results: Record<string, boolean> = {};
  for (const { name, structured_outcomes } of skills) {
    const test = structured_outcomes?.test;
    if (!test) continue;
    try {
      execSync(test as string, { stdio: 'pipe', timeout: 120_000 });
      results[name] = true;
    } catch {
      results[name] = false;
    }
  }
  return results;
}

export async function uninstallSkill(skill: string): Promise<UninstallResult> {
  const fail = (error: string): UninstallResult => ({
    success: false,
    skill,
    error,
  });
  return withLock<UninstallResult>(async () => {
    const root = process.cwd();
    const state = readState();
    if (state.rebased_at)
      return fail(
        'Cannot uninstall individual skills after rebase. The base includes all skill modifications. To remove a skill, start from a clean core and re-apply the skills you want.',
      );
    const removed = state.applied_skills.find((item) => item.name === skill);
    if (!removed) return fail(`Skill "${skill}" is not applied.`);
    if (removed.custom_patch) {
      return {
        success: false,
        skill,
        customPatchWarning: `Skill "${skill}" has a custom patch (${removed.custom_patch_description ?? 'no description'}). Uninstalling will lose these customizations. Re-run with confirmation to proceed.`,
      };
    }

    try {
      const remaining = state.applied_skills.filter(
        (item) => item.name !== skill,
      );
      const plans: ReplayPlan[] = [];
      const remap = loadPathRemap(state);
      const files = [...trackedFiles(state), ...structuredFiles];
      for (const { name } of remaining) {
        const dir = findSkillDir(name, root);
        if (!dir)
          return fail(
            `Cannot find skill package for "${name}" in .claude/skills/. All remaining skills must be available for replay.`,
          );
        const plan = planFiles(readManifest(dir), dir, root, remap);
        plans.push({ name, plan });
        files.push(...backupFiles(plan));
      }

      const shared = new Set(
        remaining.flatMap((item) => Object.keys(item.file_hashes)),
      );
      const exclusive = Object.keys(removed.file_hashes)
        .filter((file) => !shared.has(file))
        .map((file) => resolvePathRemap(file, remap));
      return await withBackup<UninstallResult>([...files, ...exclusive], () => {
        resetFiles(exclusive, root);
        const replay = replayPlans(plans, root);
        if (!replay.success) return fail(`Replay failed: ${replay.error}`);

        for (const mod of state.custom_modifications ?? []) {
          const patch = path.resolve(projectPath(mod.patch_file));
          if (!fs.existsSync(patch)) continue;
          try {
            execFileSync('git', ['apply', '--3way', patch], {
              stdio: 'pipe',
            });
          } catch {
            // Standalone custom patches are best effort.
          }
        }
        const replayResults = runTests(remaining);
        const tests = Object.keys(replayResults);
        const failed = tests.filter((name) => !replayResults[name]);
        if (failed.length)
          return {
            ...fail(`Tests failed after uninstall: ${failed.join(', ')}`),
            replayResults,
          };

        state.applied_skills = remaining;
        refreshHashes(state);
        writeState(state);
        return {
          success: true,
          skill,
          replayResults: tests.length ? replayResults : undefined,
        };
      });
    } catch (err) {
      return fail(message(err));
    }
  });
}
