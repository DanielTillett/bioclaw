import fs from 'fs';
import path from 'path';
import { randomUUID } from 'node:crypto';
import { logger } from './logger.js';

function files(dir: string): string[] {
  if (!fs.existsSync(dir)) return [];
  return fs
    .readdirSync(dir)
    .filter((name) => name.endsWith('.json'))
    .sort();
}

export function hasChatInput(dir: string): boolean {
  return files(dir).length > 0 || files(path.join(dir, 'recovery')).length > 0;
}

// Move old messages out of the runner's inbox. They predate the saved cursor,
// so retain them across a failed retry until the channel accepts output.
export function recoverChatInput(dir: string) {
  const recovery = path.join(dir, 'recovery');
  for (const name of files(dir)) {
    fs.mkdirSync(recovery, { recursive: true });
    fs.renameSync(path.join(dir, name), path.join(recovery, name));
  }
  const paths = files(recovery).map((name) => path.join(recovery, name));
  const messages: string[] = [];
  for (const file of paths) {
    const raw = fs.readFileSync(file, 'utf8');
    try {
      const item = JSON.parse(raw);
      if (
        item?.type === 'message' &&
        typeof item.text === 'string' &&
        item.text
      ) {
        messages.push(item.text);
        continue;
      }
    } catch {
      // Keep malformed records for inspection without logging chat content.
    }
    const quarantine = randomUUID() + '.bad';
    fs.renameSync(file, path.join(recovery, quarantine));
    logger.warn({ quarantine }, 'Set aside an invalid chat input record');
  }
  return {
    messages,
    accept() {
      for (const file of paths) fs.rmSync(file, { force: true });
    },
    rollback() {
      // The restored cursor already covers new files from this run.
      for (const name of files(dir))
        fs.rmSync(path.join(dir, name), { force: true });
    },
  };
}
