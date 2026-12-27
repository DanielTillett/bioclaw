#!/usr/bin/env npx tsx
import { execFileSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { readManifest } from '../skills-engine/manifest.js';
import { mergeFile } from '../skills-engine/merge.js';

function git(...args: string[]) {
  return execFileSync('git', args, { encoding: 'utf8', stdio: 'pipe' });
}

// The common ancestor is the source at the time the overlay last changed.
function update(dir: string, file: string, base: string) {
  const overlay = path.join(dir, 'modify', file);
  if (!fs.existsSync(overlay) || !fs.existsSync(file)) return 'skipped';
  const revision = git('log', '-1', '--format=%H', '--', overlay).trim();
  if (!revision) return 'skipped';
  let previous: string;
  try {
    previous = git('show', revision + ':' + file);
  } catch {
    return 'skipped';
  }
  if (previous === fs.readFileSync(file, 'utf8')) return 'skipped';
  fs.writeFileSync(base, previous);
  return mergeFile(overlay, base, file).clean ? 'fixed' : 'conflict';
}

function output(name: string, value: unknown) {
  const file = process.env.GITHUB_OUTPUT;
  if (!file) return;
  const end = randomUUID();
  fs.appendFileSync(file, name + '<<' + end + '\n' + value + '\n' + end + '\n');
}

const skills = process.argv.slice(2);
if (!skills.length) throw new Error('Specify at least one skill');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'skill-drift-'));
const summary: string[] = [];
const totals = { fixed: 0, conflict: 0, skipped: 0 };
try {
  for (const name of skills) {
    if (!/^[\w-]+$/.test(name)) throw new Error('Invalid skill name');
    const dir = path.join('.claude', 'skills', name);
    const changes: string[] = [];
    for (const file of readManifest(dir).modifies) {
      const status = update(dir, file, path.join(tmp, 'base'));
      totals[status]++;
      console.log(name, status, file);
      if (status !== 'skipped') changes.push('- ' + file + ' (' + status + ')');
    }
    summary.push(
      '### ' + name,
      changes.join('\n') || 'No files needed updating.',
      '',
    );
  }
} finally {
  fs.rmSync(tmp, { recursive: true, force: true });
}
output('has_conflicts', totals.conflict > 0);
output('fixed_count', totals.fixed);
output('conflict_count', totals.conflict);
output('summary', summary.join('\n'));
