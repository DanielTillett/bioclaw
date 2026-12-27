import fs from 'fs';
import path from 'path';

import { message } from './fs-utils.js';
import { readManifest } from './manifest.js';
import { loadPathRemap } from './path-remap.js';
import { applyFiles, planFiles, resetFiles } from './skill-files.js';
import { readState } from './state.js';
import { applyStructured } from './structured.js';

export interface ReplayOptions {
  skills: string[];
  skillDirs: Record<string, string>;
  projectRoot?: string;
}

export interface ReplayResult {
  success: boolean;
  perSkill: Record<string, { success: boolean; error?: string }>;
  mergeConflicts?: string[];
  error?: string;
}

export function findSkillDir(
  skillName: string,
  projectRoot = process.cwd(),
): string | null {
  const root = path.join(projectRoot, '.claude', 'skills');
  if (!fs.existsSync(root)) return null;
  for (const entry of fs.readdirSync(root, { withFileTypes: true })) {
    if (!entry.isDirectory()) continue;
    const dir = path.join(root, entry.name);
    try {
      if (readManifest(dir).skill === skillName) return dir;
    } catch {
      // Other packages may be missing a manifest.
    }
  }
  return null;
}

export async function replaySkills({
  skills,
  skillDirs,
  projectRoot: root = process.cwd(),
}: ReplayOptions): Promise<ReplayResult> {
  const remap = loadPathRemap(readState(root), root);
  const plans = [];
  for (const name of skills) {
    const dir = skillDirs[name];
    if (!dir) {
      return {
        success: false,
        perSkill: {
          [name]: {
            success: false,
            error: `Skill directory not found for: ${name}`,
          },
        },
        error: `Missing skill directory for: ${name}`,
      };
    }
    plans.push({ name, plan: planFiles(readManifest(dir), dir, root, remap) });
  }
  return replayPlans(plans, root);
}

export interface ReplayPlan {
  name: string;
  plan: ReturnType<typeof planFiles>;
}

export function replayPlans(plans: ReplayPlan[], root: string): ReplayResult {
  const perSkill: ReplayResult['perSkill'] = {};
  resetFiles(
    plans.flatMap(({ plan }) => plan.files),
    root,
  );
  for (const { name, plan } of plans) {
    try {
      const { error, conflicts } = applyFiles(plan, true);
      if (error) {
        perSkill[name] = { success: false, error };
        return {
          success: false,
          perSkill,
          error: `File ops failed for ${name}`,
        };
      }
      if (conflicts.length) {
        const list = conflicts.join(', ');
        perSkill[name] = { success: false, error: `Merge conflicts: ${list}` };
        return {
          success: false,
          perSkill,
          mergeConflicts: conflicts,
          error: `Unresolved merge conflicts: ${list}`,
        };
      }
      perSkill[name] = { success: true };
    } catch (err) {
      const error = message(err);
      perSkill[name] = { success: false, error };
      return {
        success: false,
        perSkill,
        error: `Replay failed for ${name}: ${error}`,
      };
    }
  }

  applyStructured(
    plans.map(({ plan }) => plan.manifest),
    root,
    true,
  );
  return { success: true, perSkill };
}
