import { randomUUID } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { logger } from './logger.js';

function pending(dir: string) {
  if (!fs.existsSync(dir)) return [];
  return fs
    .readdirSync(dir)
    .filter((name) => name.endsWith('.json'))
    .sort()
    .map((name) => path.join(dir, name));
}

export function hasChatInput(dir: string): boolean {
  return (
    pending(dir).length > 0 || pending(path.join(dir, 'recovery')).length > 0
  );
}

function readMessage(file: string): string | undefined {
  const raw = fs.readFileSync(file, 'utf8');
  try {
    const item = JSON.parse(raw);
    if (item?.type === 'message' && typeof item.text === 'string' && item.text)
      return item.text;
  } catch {
    // Malformed input must not block later messages.
  }
  const quarantine = randomUUID() + '.bad';
  fs.renameSync(file, path.join(path.dirname(file), quarantine));
  logger.warn({ quarantine }, 'Set aside an invalid chat input record');
}

export function recoverChatInput(dir: string) {
  const recovery = path.join(dir, 'recovery');
  const files = pending(recovery);
  const incoming = pending(dir);
  if (incoming.length) fs.mkdirSync(recovery, { recursive: true });
  for (const file of incoming) {
    let target = path.join(recovery, path.basename(file));
    if (fs.existsSync(target)) target += '.' + randomUUID() + '.json';
    fs.renameSync(file, target);
    files.push(target);
  }

  // Files reserved before the run survive a retry. The restored database
  // cursor covers only the messages received while the runner was active.
  return {
    messages: files.map(readMessage).filter((text) => text !== undefined),
    accept() {
      for (const file of files) fs.rmSync(file, { force: true });
    },
    rollback() {
      for (const file of pending(dir)) fs.rmSync(file, { force: true });
    },
  };
}
