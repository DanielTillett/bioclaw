import { execSync } from 'child_process';
import { logger } from './logger.js';

export const CONTAINER_RUNTIME_BIN = 'docker';
export function readonlyMountArgs(host: string, target: string) {
  return ['-v', host + ':' + target + ':ro'];
}

export function stopContainer(name: string) {
  if (!/^[a-zA-Z0-9][a-zA-Z0-9_.-]*$/.test(name))
    throw new Error('Invalid container name');
  return CONTAINER_RUNTIME_BIN + ' stop ' + name;
}

export function ensureContainerRuntimeRunning() {
  try {
    execSync(CONTAINER_RUNTIME_BIN + ' info', {
      stdio: 'pipe',
      timeout: 10000,
    });
    logger.debug('Container runtime already running');
  } catch (err) {
    logger.error(
      { err },
      'Start Docker and check docker info before restarting BioClaw',
    );
    throw new Error('Container runtime is required but failed to start', {
      cause: err,
    });
  }
}

export function cleanupOrphans() {
  try {
    const output = execSync(
      CONTAINER_RUNTIME_BIN +
        " ps --filter name=nanoclaw- --format '{{.Names}}'",
      { encoding: 'utf8' },
    );
    const names = output
      .split(/\s+/)
      .filter((name) => name.startsWith('nanoclaw-'));
    for (const name of names) {
      try {
        execSync(stopContainer(name), { stdio: 'pipe' });
      } catch (err) {
        logger.debug({ name, err }, 'Container stop did not complete');
      }
    }
    if (names.length)
      logger.info(
        { count: names.length, names },
        'Stopped orphaned containers',
      );
  } catch (err) {
    logger.warn({ err }, 'Failed to clean up orphaned containers');
  }
}
