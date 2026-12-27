import fs from 'fs';
import path from 'path';
import { parse } from 'yaml';

import { SKILLS_SCHEMA_VERSION } from './constants.js';
import { compareSemver, readState } from './state.js';
import type { SkillManifest } from './types.js';

export function readManifest(skillDir: string): SkillManifest {
  const file = path.join(skillDir, 'manifest.yaml');
  if (!fs.existsSync(file)) throw new Error(`Manifest not found: ${file}`);
  const manifest: SkillManifest = parse(fs.readFileSync(file, 'utf8'));
  for (const field of [
    'skill',
    'version',
    'core_version',
    'adds',
    'modifies',
  ] as const) {
    if (manifest?.[field] == null)
      throw new Error(`Manifest missing required field: ${field}`);
  }
  for (const name of [...manifest.adds, ...manifest.modifies]) {
    if (
      typeof name !== 'string' ||
      !name.trim() ||
      name.includes('..') ||
      path.isAbsolute(name)
    ) {
      throw new Error(
        `Invalid path in manifest: ${name} (must be relative without "..")`,
      );
    }
  }
  // Built-in skills retain the historical file list for older installers.
  // Register and verify them without replacing the running implementation.
  if (manifest.built_in === true) {
    manifest.adds = [];
    manifest.modifies = [];
    manifest.structured = {};
    manifest.file_ops = [];
  }
  return {
    ...manifest,
    conflicts: manifest.conflicts ?? [],
    depends: manifest.depends ?? [],
    file_ops: manifest.file_ops ?? [],
  };
}

export function checkCoreVersion(
  { core_version }: SkillManifest,
  state = readState(),
): { ok: boolean; warning?: string } {
  if (compareSemver(core_version, state.core_version) <= 0) return { ok: true };
  return {
    ok: true,
    warning: `Skill targets core ${core_version} but current core is ${state.core_version}. The merge might still work but there's a compatibility risk.`,
  };
}

export function checkSystemVersion({
  min_skills_system_version: required,
}: SkillManifest): { ok: boolean; error?: string } {
  if (!required || compareSemver(required, SKILLS_SCHEMA_VERSION) <= 0)
    return { ok: true };
  return {
    ok: false,
    error: `Skill requires skills system version ${required} but current is ${SKILLS_SCHEMA_VERSION}. Update your skills engine.`,
  };
}

function appliedNames() {
  return new Set(readState().applied_skills.map((skill) => skill.name));
}

export function checkDependencies(
  { depends }: SkillManifest,
  applied = appliedNames(),
) {
  const missing = depends.filter((name) => !applied.has(name));
  return { ok: !missing.length, missing };
}

export function checkConflicts(
  { conflicts }: SkillManifest,
  applied = appliedNames(),
) {
  const conflicting = conflicts.filter((name) => applied.has(name));
  return { ok: !conflicting.length, conflicting };
}
