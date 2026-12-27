#!/usr/bin/env tsx
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { compareSemver } from '../skills-engine/state.js';

const [from, to, core] = process.argv.slice(2);
if (!from || !to || !core)
  throw new Error(
    'Usage: tsx scripts/run-migrations.ts <from-version> <to-version> <new-core-path>',
  );
const dir = path.resolve(core, 'migrations');
const versions = fs.existsSync(dir)
  ? fs
      .readdirSync(dir, { withFileTypes: true })
      .filter(
        (entry) => entry.isDirectory() && /^\d+\.\d+\.\d+$/.test(entry.name),
      )
      .map((entry) => entry.name)
      .filter((v) => compareSemver(v, from) > 0 && compareSemver(v, to) <= 0)
      .sort(compareSemver)
  : [];

const results = versions.map((version) => {
  const file = path.join(dir, version, 'index.ts');
  try {
    if (!fs.existsSync(file))
      throw new Error('Migration ' + version + '/index.ts not found');
    execFileSync(
      process.execPath,
      ['--import', import.meta.resolve('tsx'), file, process.cwd()],
      { timeout: 120000, stdio: 'pipe' },
    );
    return { version, success: true };
  } catch (err) {
    return {
      version,
      success: false,
      error: err instanceof Error ? err.message : String(err),
    };
  }
});
console.log(
  JSON.stringify({ migrationsRun: results.length, results }, null, 2),
);
if (results.some((result) => !result.success)) process.exitCode = 1;
