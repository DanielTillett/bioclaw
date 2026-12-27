import crypto from 'crypto';
import fs from 'fs';
import path from 'path';
import { parse, stringify } from 'yaml';

import {
  SKILLS_SCHEMA_VERSION,
  NANOCLAW_DIR,
  STATE_FILE,
} from './constants.js';
import type { AppliedSkill, CustomModification, SkillState } from './types.js';

export const statePath = path.join(NANOCLAW_DIR, STATE_FILE);

export function readState(root = process.cwd()): SkillState {
  const file = path.join(root, statePath);
  if (!fs.existsSync(file))
    throw new Error(
      '.nanoclaw/state.yaml not found. Run initSkillsSystem() first.',
    );
  const state: SkillState = parse(fs.readFileSync(file, 'utf8'));
  if (compareSemver(state.skills_system_version, SKILLS_SCHEMA_VERSION) > 0) {
    throw new Error(
      `state.yaml version ${state.skills_system_version} is newer than tooling version ${SKILLS_SCHEMA_VERSION}. Update your skills engine.`,
    );
  }
  return state;
}

export function writeState(state: SkillState): void {
  fs.mkdirSync(NANOCLAW_DIR, { recursive: true });
  const temporary = statePath + '.tmp';
  fs.writeFileSync(temporary, stringify(state, { sortMapEntries: true }));
  fs.renameSync(temporary, statePath);
}

export function recordSkillApplication(
  name: string,
  version: string,
  file_hashes: Record<string, string>,
  structured_outcomes?: Record<string, unknown>,
): void {
  const state = readState();
  state.applied_skills = state.applied_skills.filter(
    (skill) => skill.name !== name,
  );
  state.applied_skills.push({
    name,
    version,
    applied_at: new Date().toISOString(),
    file_hashes,
    structured_outcomes,
  });
  writeState(state);
}

export function getAppliedSkills(): AppliedSkill[] {
  return readState().applied_skills;
}

export function recordCustomModification(
  description: string,
  files_modified: string[],
  patch_file: string,
): void {
  const state = readState();
  state.custom_modifications ??= [];
  state.custom_modifications.push({
    description,
    applied_at: new Date().toISOString(),
    files_modified,
    patch_file,
  });
  writeState(state);
}

export function getCustomModifications(): CustomModification[] {
  return readState().custom_modifications ?? [];
}

export function computeFileHash(filePath: string): string {
  return crypto
    .createHash('sha256')
    .update(fs.readFileSync(filePath))
    .digest('hex');
}

export function hashFiles(files: string[]): Record<string, string> {
  return Object.fromEntries(
    files
      .filter((file) => fs.existsSync(file))
      .map((file) => [file, computeFileHash(file)]),
  );
}

export function refreshHashes(state: SkillState): void {
  for (const skill of state.applied_skills)
    skill.file_hashes = hashFiles(Object.keys(skill.file_hashes));
}

export function trackedFiles(state: SkillState): string[] {
  return [
    ...state.applied_skills.flatMap((skill) => Object.keys(skill.file_hashes)),
    ...(state.custom_modifications ?? []).flatMap((mod) => mod.files_modified),
  ];
}

export function compareSemver(a: string, b: string): number {
  const left = a.split('.').map(Number);
  const right = b.split('.').map(Number);
  for (let i = 0; i < Math.max(left.length, right.length); i++) {
    const delta = (left[i] || 0) - (right[i] || 0);
    if (delta) return delta;
  }
  return 0;
}
