#!/usr/bin/env npx tsx
// Validate each indexed skill in isolation, leaving the caller's checkout intact.
import { execFileSync } from 'child_process';
import fs from 'fs';
import os from 'os';
import path from 'path';

import { readManifest } from '../skills-engine/manifest.js';

type Step = 'apply' | 'typecheck' | 'test';
interface Result {
  name: string;
  success: boolean;
  failedStep?: Step;
  error?: string;
}

const skillsRoot = path.join('.claude', 'skills');

function discover(filter: string[]): string[] {
  if (!fs.existsSync(skillsRoot)) return [];
  return fs
    .readdirSync(skillsRoot, { withFileTypes: true })
    .filter(
      (entry) =>
        entry.isDirectory() && (!filter.length || filter.includes(entry.name)),
    )
    .map((entry) => entry.name)
    .filter((name) =>
      fs.existsSync(path.join(skillsRoot, name, 'manifest.yaml')),
    );
}

function installationOrder(root: string, target: string) {
  const dirs = new Map<string, string>();
  for (const entry of fs.readdirSync(root)) {
    const dir = path.join(root, entry);
    if (fs.existsSync(path.join(dir, 'manifest.yaml')))
      dirs.set(readManifest(dir).skill, dir);
  }
  const order = new Set<string>();
  const pending = new Set<string>();
  function visit(dir: string) {
    if (order.has(dir)) return;
    if (pending.has(dir)) throw new Error('Circular skill dependency: ' + dir);
    pending.add(dir);
    for (const name of readManifest(dir).depends) {
      const dependency = dirs.get(name);
      if (!dependency) throw new Error('Missing skill dependency: ' + name);
      visit(dependency);
    }
    pending.delete(dir);
    order.add(dir);
  }
  visit(path.join(root, target));
  return order;
}

function describeFailure(step: Step, error: unknown): string {
  const { stdout, stderr, message } = error as {
    stdout?: string;
    stderr?: string;
    message?: string;
  };
  if (step === 'apply' && stdout) {
    try {
      // npm may have printed installation progress before the result.
      const start = stdout.lastIndexOf('\n{') + 1;
      return JSON.parse(stdout.slice(start)).error || 'Apply failed';
    } catch {
      // A failed launch may provide only stderr.
    }
  }
  return (
    (step === 'apply' && stderr) || stdout || stderr || message || String(error)
  );
}

function validate(name: string): Result {
  console.log(`--- ${name} ---`);
  const cwd = fs.mkdtempSync(path.join(os.tmpdir(), 'bioclaw-skill-'));
  const options = {
    cwd,
    encoding: 'utf8',
    stdio: 'pipe',
    timeout: 120_000,
  } as const;
  let step: Step = 'apply';
  try {
    execFileSync('git', [
      'checkout-index',
      '--all',
      `--prefix=${cwd}${path.sep}`,
    ]);
    if (fs.existsSync('node_modules')) {
      fs.cpSync(
        fs.realpathSync('node_modules'),
        path.join(cwd, 'node_modules'),
        {
          recursive: true,
          verbatimSymlinks: true,
          mode: fs.constants.COPYFILE_FICLONE,
        },
      );
    }
    // apply-skill runs the manifest test before committing its state.
    const apply = ['--import', 'tsx', 'scripts/apply-skill.ts'];
    execFileSync(process.execPath, [...apply, '--init'], options);
    for (const dir of installationOrder(path.join(cwd, skillsRoot), name))
      execFileSync(process.execPath, [...apply, dir], {
        ...options,
        timeout: 300_000,
      });
    console.log('  apply and tests: OK');

    step = 'typecheck';
    execFileSync('npx', ['tsc', '--noEmit'], options);
    console.log('  typecheck: OK');
    console.log('  PASS');
    return { name, success: true };
  } catch (cause) {
    const error = describeFailure(step, cause);
    if (error.includes('Tests failed:')) step = 'test';
    console.log(
      `  FAIL (${step}): ${error.length > 300 ? error.slice(0, 300) + '...' : error}`,
    );
    return { name, success: false, failedStep: step, error };
  } finally {
    fs.rmSync(cwd, { recursive: true, force: true });
  }
}

function main(): void {
  const skills = discover(process.argv.slice(2));
  if (skills.length)
    console.log(`Validating ${skills.length} skill(s): ${skills.join(', ')}\n`);
  else console.log('No skills found to validate.');

  const results = skills.map(validate);
  const failed = results
    .filter((result) => !result.success)
    .map((result) => result.name);
  if (results.length) {
    console.log('\n=== Summary ===');
    for (const { success, name, failedStep } of results) {
      const detail = failedStep ? ` (${failedStep})` : '';
      console.log(`  ${success ? 'PASS' : 'FAIL'} ${name}${detail}`);
    }
    console.log(
      `\n${results.length - failed.length} passed, ${failed.length} failed`,
    );
  }

  if (process.env.GITHUB_OUTPUT) {
    const outputs = {
      drifted: failed.length > 0,
      drifted_skills: failed,
      results,
    };
    for (const [key, value] of Object.entries(outputs)) {
      fs.appendFileSync(
        process.env.GITHUB_OUTPUT,
        `${key}=${JSON.stringify(value)}\n`,
      );
    }
  }
  if (failed.length) process.exitCode = 1;
}

try {
  main();
} catch (error) {
  console.error('Fatal error:', error);
  process.exitCode = 1;
}
