import { spawnSync } from 'child_process';
import fs from 'fs';
import path from 'path';

import { BASE_DIR } from './constants.js';
import type { MergeResult } from './types.js';

export function isGitRepo(): boolean {
  return (
    spawnSync('git', ['rev-parse', '--git-dir'], { stdio: 'ignore' }).status ===
    0
  );
}

// git writes the merged file in place and reports up to 127 conflicts.
export function mergeFile(
  currentPath: string,
  basePath: string,
  skillPath: string,
): MergeResult {
  const { status, error, stderr } = spawnSync(
    'git',
    ['merge-file', '--', currentPath, basePath, skillPath],
    { encoding: 'utf8' },
  );
  if (error || status === null || status < 0 || status > 127) {
    throw new Error(`git merge-file failed: ${error?.message ?? stderr}`);
  }
  return { clean: status === 0, exitCode: status };
}

export function diffFromBase(name: string): string {
  const existing = (file: string) => (fs.existsSync(file) ? file : '/dev/null');
  const before = existing(path.resolve(BASE_DIR, name));
  const after = existing(path.resolve(name));
  if (before === after) return '';
  const { status, error, stdout, stderr } = spawnSync(
    'diff',
    ['-ruN', before, after],
    {
      encoding: 'utf8',
      maxBuffer: 10 * 1024 * 1024,
    },
  );
  if (error || (status !== 0 && status !== 1)) {
    throw new Error(`diff error for ${name}: ${error?.message ?? stderr}`);
  }
  return stdout;
}
