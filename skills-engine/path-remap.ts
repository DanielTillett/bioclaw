import { projectPath } from './fs-utils.js';
import { readState, writeState } from './state.js';

type Remap = Record<string, string>;

export function resolvePathRemap(
  name: string,
  remap: Remap,
  root = process.cwd(),
): string {
  const original = projectPath(name, root);
  const target = remap[original] ?? remap[name];
  if (target === undefined) return original;
  try {
    return projectPath(target, root);
  } catch {
    return original;
  }
}

export function loadPathRemap(
  state = readState(),
  root = process.cwd(),
): Remap {
  const entries: [string, string][] = [];
  for (const [from, to] of Object.entries(state.path_remap ?? {})) {
    try {
      entries.push([projectPath(from, root), projectPath(to, root)]);
    } catch {
      // Older state files can contain paths that are no longer valid.
    }
  }
  return Object.fromEntries(entries);
}

export function recordPathRemap(remap: Remap): void {
  const state = readState();
  const updates = Object.entries(remap).map(([from, to]) => [
    projectPath(from),
    projectPath(to),
  ]);
  state.path_remap = {
    ...loadPathRemap(state),
    ...Object.fromEntries(updates),
  };
  writeState(state);
}
