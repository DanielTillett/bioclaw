import fs from 'fs';
import path from 'path';

import { MOUNT_ALLOWLIST_PATH } from '../src/config.js';
import { logger } from '../src/logger.js';
import { options } from './options.js';
import { isRoot } from './platform.js';
import { finish } from './status.js';

export async function run(args: string[]): Promise<void> {
  const { flags, values } = options(args, '--json');
  const file = MOUNT_ALLOWLIST_PATH;
  if (isRoot())
    logger.warn('Writing the mount allowlist in the root home directory');

  let config: {
    allowedRoots?: unknown[];
    nonMainReadOnly?: boolean;
    blockedPatterns?: unknown[];
  };
  if (flags.has('--empty')) {
    config = { allowedRoots: [], blockedPatterns: [], nonMainReadOnly: true };
  } else {
    const input = values.get('--json') ?? fs.readFileSync(0, 'utf8');
    try {
      config = JSON.parse(input);
      if (!config || typeof config !== 'object' || Array.isArray(config)) {
        throw new Error('Expected an allowlist object');
      }
    } catch {
      return finish(
        'CONFIGURE_MOUNTS',
        {
          PATH: file,
          ALLOWED_ROOTS: 0,
          NON_MAIN_READ_ONLY: 'unknown',
          ERROR: 'invalid_json',
        },
        4,
      );
    }
  }

  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(config, null, 2) + '\n', {
    mode: 0o600,
  });
  finish('CONFIGURE_MOUNTS', {
    PATH: file,
    ALLOWED_ROOTS: Array.isArray(config.allowedRoots)
      ? config.allowedRoots.length
      : 0,
    NON_MAIN_READ_ONLY: config.nonMainReadOnly !== false,
  });
}
