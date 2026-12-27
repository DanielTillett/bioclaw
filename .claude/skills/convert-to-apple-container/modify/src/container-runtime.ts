import { execSync } from 'child_process';
import { logger } from './logger.js';

export const CONTAINER_RUNTIME_BIN = 'container';
export function readonlyMountArgs(
  hostPath: string,
  containerPath: string,
): string[] {
  return [
    '--mount',
    `type=bind,source=${hostPath},target=${containerPath},readonly`,
  ];
}

export function stopContainer(name: string) {
  if (!/^[a-zA-Z0-9][a-zA-Z0-9_.-]*$/.test(name))
    throw new Error('Invalid container name');
  return CONTAINER_RUNTIME_BIN + ' stop ' + name;
}

export function ensureContainerRuntimeRunning(): void {
  try {
    execSync(`${CONTAINER_RUNTIME_BIN} system status`, { stdio: 'pipe' });
    logger.debug('Container runtime already running');
  } catch {
    logger.info('Starting container runtime...');
    try {
      execSync(`${CONTAINER_RUNTIME_BIN} system start`, {
        stdio: 'pipe',
        timeout: 30000,
      });
      logger.info('Container runtime started');
    } catch (err) {
      logger.error({ err }, 'Failed to start container runtime');
      console.error(
        '\n╔════════════════════════════════════════════════════════════════╗',
      );
      console.error(
        '║  FATAL: Container runtime failed to start                      ║',
      );
      console.error(
        '║                                                                ║',
      );
      console.error(
        '║  Agents cannot run without a container runtime. To fix:        ║',
      );
      console.error(
        '║  1. Ensure Apple Container is installed                        ║',
      );
      console.error(
        '║  2. Run: container system start                                ║',
      );
      console.error(
        '║  3. Restart NanoClaw                                           ║',
      );
      console.error(
        '╚════════════════════════════════════════════════════════════════╝\n',
      );
      throw new Error('Container runtime is required but failed to start');
    }
  }
}

export function cleanupOrphans() {
  try {
    const output = execSync(CONTAINER_RUNTIME_BIN + ' ls --format json', {
      encoding: 'utf8',
    });
    const containers: Array<{
      status: string;
      configuration?: { id?: string };
    }> = JSON.parse(output || '[]');
    const names = containers.flatMap(({ status, configuration }) => {
      const id = configuration?.id;
      return status === 'running' && id?.startsWith('nanoclaw-') ? [id] : [];
    });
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
