import { spawnSync } from 'child_process';
import fs from 'fs';
import path from 'path';

import {
  BACKUP_DIR,
  BASE_DIR,
  BASE_INCLUDES,
  SKILLS_SCHEMA_VERSION,
} from './constants.js';
import { copyDir } from './fs-utils.js';
import { isGitRepo } from './merge.js';
import { writeState } from './state.js';

const excluded = new Set([
  'node_modules',
  '.nanoclaw',
  '.git',
  'dist',
  'data',
  'groups',
  'store',
  'logs',
]);

function coreVersion(): string {
  try {
    return (
      JSON.parse(fs.readFileSync('package.json', 'utf8')).version || '0.0.0'
    );
  } catch {
    return '0.0.0';
  }
}

export function initNanoclawDir(): void {
  fs.mkdirSync(BACKUP_DIR, { recursive: true });
  fs.rmSync(BASE_DIR, { recursive: true, force: true });
  fs.mkdirSync(BASE_DIR, { recursive: true });
  for (const source of BASE_INCLUDES) {
    if (!fs.existsSync(source)) continue;
    copyDir(source, path.join(BASE_DIR, source), excluded);
  }
  writeState({
    skills_system_version: SKILLS_SCHEMA_VERSION,
    core_version: coreVersion(),
    applied_skills: [],
  });
  if (isGitRepo())
    spawnSync('git', ['config', '--local', 'rerere.enabled', 'true']);
}
