import { execFileSync } from 'child_process';

import { logger } from '../src/logger.js';
import { options } from './options.js';
import { commandExists, probe } from './platform.js';
import { finish } from './status.js';

const image = 'nanoclaw-agent:latest';

export async function run(args: string[]): Promise<void> {
  const runtime = options(args, '--runtime').values.get('--runtime');
  const result = {
    RUNTIME: runtime || 'unknown',
    IMAGE: image,
    BUILD_OK: false,
    TEST_OK: false,
  };
  const fail = (error: string, code: number) =>
    finish('SETUP_CONTAINER', { ...result, ERROR: error }, code);

  if (!runtime) return fail('missing_runtime_flag', 4);
  if (runtime !== 'apple-container' && runtime !== 'docker')
    return fail('unknown_runtime', 4);
  const command = runtime === 'docker' ? 'docker' : 'container';
  if (
    !commandExists(command) ||
    (command === 'docker' && probe(command, ['info']) === null)
  ) {
    return fail('runtime_not_available', 2);
  }

  try {
    execFileSync(command, ['build', '-t', image, '.'], {
      cwd: 'container',
      stdio: 'pipe',
    });
    result.BUILD_OK = true;
    const output = execFileSync(
      command,
      ['run', '-i', '--rm', '--entrypoint', '/bin/echo', image, 'Container OK'],
      { input: '{}\n', encoding: 'utf8', stdio: 'pipe' },
    );
    result.TEST_OK = output.includes('Container OK');
  } catch (err) {
    logger.error(
      { err, runtime },
      result.BUILD_OK ? 'Container test failed' : 'Container build failed',
    );
  }
  finish('SETUP_CONTAINER', result, result.TEST_OK ? 0 : 1);
}
