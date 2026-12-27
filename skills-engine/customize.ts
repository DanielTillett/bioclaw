import fs from 'fs';
import path from 'path';
import { parse, stringify } from 'yaml';

import { CUSTOM_DIR } from './constants.js';
import { diffFromBase } from './merge.js';
import {
  computeFileHash,
  readState,
  recordCustomModification,
} from './state.js';

const pendingFile = path.join(CUSTOM_DIR, 'pending.yaml');

interface PendingCustomize {
  description: string;
  started_at: string;
  file_hashes: Record<string, string>;
}

export function isCustomizeActive(): boolean {
  return fs.existsSync(pendingFile);
}

export function startCustomize(description: string): void {
  if (isCustomizeActive())
    throw new Error(
      'A customize session is already active. Commit or abort it first.',
    );
  const pending: PendingCustomize = {
    description,
    started_at: new Date().toISOString(),
    file_hashes: Object.assign(
      {},
      ...readState().applied_skills.map((skill) => skill.file_hashes),
    ),
  };
  fs.mkdirSync(CUSTOM_DIR, { recursive: true });
  fs.writeFileSync(pendingFile, stringify(pending), { flag: 'wx' });
}

export function commitCustomize(): void {
  if (!isCustomizeActive())
    throw new Error('No active customize session. Run startCustomize() first.');
  const pending: PendingCustomize = parse(fs.readFileSync(pendingFile, 'utf8'));
  const changed = Object.entries(pending.file_hashes)
    .filter(
      ([file, hash]) => !fs.existsSync(file) || computeFileHash(file) !== hash,
    )
    .map(([file]) => file);
  const patch = changed.map(diffFromBase).join('');
  if (!changed.length) {
    console.log(
      'No files changed during customize session. Nothing to commit.',
    );
  } else if (!patch.trim()) {
    console.log('Diff was empty despite hash changes. Nothing to commit.');
  } else {
    const count = readState().custom_modifications?.length ?? 0;
    const number = String(count + 1).padStart(3, '0');
    const slug = pending.description
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-|-$/g, '');
    const file = path.join(CUSTOM_DIR, `${number}-${slug}.patch`);
    fs.writeFileSync(file, patch);
    recordCustomModification(pending.description, changed, file);
  }
  abortCustomize();
}

export function abortCustomize(): void {
  fs.rmSync(pendingFile, { force: true });
}
