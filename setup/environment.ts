import fs from 'fs';

import {
  commandExists,
  getPlatform,
  isHeadless,
  isWSL,
  probe,
} from './platform.js';
import { finish } from './status.js';
import { countGroups, hasAuth } from './store.js';

function dockerStatus(): string {
  if (!commandExists('docker')) return 'not_found';
  return probe('docker', ['info']) === null
    ? 'installed_not_running'
    : 'running';
}

export async function run(_args: string[]): Promise<void> {
  finish('CHECK_ENVIRONMENT', {
    PLATFORM: getPlatform(),
    IS_WSL: isWSL(),
    IS_HEADLESS: isHeadless(),
    APPLE_CONTAINER: commandExists('container') ? 'installed' : 'not_found',
    DOCKER: dockerStatus(),
    HAS_ENV: fs.existsSync('.env'),
    HAS_AUTH: hasAuth(),
    HAS_REGISTERED_GROUPS:
      fs.existsSync('data/registered_groups.json') ||
      countGroups('registered') > 0,
  });
}
