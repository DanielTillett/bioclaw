import { execFile } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import pino from 'pino';

const logger = pino({ level: process.env.LOG_LEVEL || 'info' });
const actions = {
  x_post: ['content'],
  x_like: ['tweetUrl'],
  x_reply: ['tweetUrl', 'content'],
  x_retweet: ['tweetUrl'],
  x_quote: ['tweetUrl', 'comment'],
} as const;

interface Result {
  success: boolean;
  message: string;
  data?: unknown;
}

function run(
  type: keyof typeof actions,
  data: Record<string, unknown>,
): Promise<Result> {
  const fields = actions[type];
  if (!fields.every((key) => typeof data[key] === 'string' && data[key])) {
    return Promise.resolve({
      success: false,
      message: 'Missing ' + fields.join(' or '),
    });
  }

  const script = path.resolve(
    '.claude',
    'skills',
    'x-integration',
    'scripts',
    type.slice(2) + '.ts',
  );
  const args = Object.fromEntries(fields.map((key) => [key, data[key]]));
  return new Promise((resolve) => {
    const child = execFile(
      process.execPath,
      ['--import', 'tsx', script],
      {
        env: { ...process.env, NANOCLAW_ROOT: process.cwd() },
        timeout: 120000,
        encoding: 'utf8',
      },
      (error, stdout) => {
        if (error) {
          const message = error.killed
            ? 'Script timed out (120s)'
            : 'Script exited with code: ' + error.code;
          return resolve({ success: false, message });
        }
        try {
          resolve(JSON.parse(stdout.trim().split('\n').at(-1)!));
        } catch {
          resolve({ success: false, message: 'Failed to parse script output' });
        }
      },
    );
    child.stdin?.on('error', () =>
      resolve({ success: false, message: 'Could not send script input' }),
    );
    child.stdin?.end(JSON.stringify(args));
  });
}

export async function handleXIpc(
  data: Record<string, unknown>,
  sourceGroup: string,
  isMain: boolean,
  dataDir: string,
): Promise<boolean> {
  const { type, requestId } = data;
  if (typeof type !== 'string' || !type.startsWith('x_')) return false;
  if (!isMain || typeof requestId !== 'string' || !/^[\w-]+$/.test(requestId)) {
    logger.warn({ sourceGroup, type }, 'X request rejected');
    return true;
  }
  if (!Object.hasOwn(actions, type)) return false;

  const result = await run(type as keyof typeof actions, data);
  const dir = path.join(dataDir, 'ipc', sourceGroup, 'x_results');
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, requestId + '.json');
  fs.writeFileSync(file + '.tmp', JSON.stringify(result));
  fs.renameSync(file + '.tmp', file);
  logger.info(
    { type, requestId, success: result.success },
    'X request completed',
  );
  return true;
}
