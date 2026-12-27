import fs from 'fs';
import path from 'path';

import { CUSTOM_DIR } from './constants.js';
import { initNanoclawDir } from './init.js';
import { diffFromBase } from './merge.js';
import { recordCustomModification } from './state.js';

export function initSkillsSystem(): void {
  initNanoclawDir();
  console.log('Skills system initialized. .nanoclaw/ directory created.');
}

export function migrateExisting(): void {
  initNanoclawDir();
  try {
    const patch = diffFromBase('src');
    if (patch.trim()) {
      const file = path.join(CUSTOM_DIR, 'migration.patch');
      fs.mkdirSync(CUSTOM_DIR, { recursive: true });
      fs.writeFileSync(file, patch);
      const files = [...patch.matchAll(/^diff -ruN .+ (.+)$/gm)]
        .map((match) => path.relative(process.cwd(), match[1]))
        .filter((name) => !name.startsWith('.nanoclaw'));
      recordCustomModification('Pre-skills migration', files, file);
      console.log(
        'Custom modifications captured in .nanoclaw/custom/migration.patch',
      );
    } else {
      console.log('No custom modifications detected.');
    }
  } catch {
    console.log('Could not generate diff. Continuing with clean base.');
  }
  console.log('Migration complete. Skills system ready.');
}
