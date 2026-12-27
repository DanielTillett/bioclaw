import fs from 'fs';
import path from 'path';

import { BASE_DIR } from './constants.js';
import { executeFileOps } from './file-ops.js';
import { copyFile, projectPath, syncFile } from './fs-utils.js';
import { mergeFile } from './merge.js';
import { resolvePathRemap } from './path-remap.js';
import type { SkillManifest } from './types.js';

export function planFiles(
  manifest: SkillManifest,
  dir: string,
  root: string,
  remap: Record<string, string>,
) {
  function file(name: string, folder: string) {
    const relative = resolvePathRemap(name, remap, root);
    return {
      name,
      relative,
      source: path.join(dir, folder, name),
      current: path.join(root, relative),
      base: path.join(root, BASE_DIR, relative),
    };
  }
  const adds = manifest.adds.map((name) => file(name, 'add'));
  const modifies = manifest.modifies.map((name) => file(name, 'modify'));
  const files = [...adds, ...modifies].map((item) => item.relative);
  return { root, manifest, adds, modifies, files };
}

type Plan = ReturnType<typeof planFiles>;

export function backupFiles(plan: Plan): string[] {
  const operations = plan.manifest.file_ops ?? [];
  const paths = operations.flatMap((op) =>
    op.type === 'delete' ? [op.path] : [op.from, op.to],
  );
  return [
    ...plan.files,
    ...plan.modifies
      .filter((file) => !fs.existsSync(file.base))
      .map((file) => file.base),
    ...paths
      .filter((name): name is string => !!name)
      .map((name) => projectPath(name, plan.root)),
  ];
}

export function resetFiles(files: Iterable<string>, root: string): void {
  for (const file of new Set(files)) {
    syncFile(path.join(root, BASE_DIR, file), path.join(root, file));
  }
}

export function applyFiles(plan: Plan, replay: boolean) {
  const ops = executeFileOps(plan.manifest.file_ops ?? [], plan.root);
  const conflicts: string[] = [];
  if (!ops.success)
    return {
      conflicts,
      error: `File operations failed: ${ops.errors.join('; ')}`,
    };

  for (const { source, current } of plan.adds) {
    if (fs.existsSync(source)) copyFile(source, current);
  }
  for (const { name, relative, source, current, base } of plan.modifies) {
    if (!fs.existsSync(source)) {
      if (!replay) throw new Error(`Skill modified file not found: ${source}`);
      conflicts.push(name);
    } else if (!fs.existsSync(current)) {
      copyFile(source, current);
    } else {
      if (!fs.existsSync(base)) copyFile(current, base);
      if (!mergeFile(current, base, source).clean)
        conflicts.push(replay ? relative : name);
    }
  }
  return { conflicts };
}
