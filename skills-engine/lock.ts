import fs from 'fs';
import path from 'path';

import { LOCK_FILE } from './constants.js';

interface LockInfo {
  pid: number;
  timestamp: number;
}

function readLock(file: string): LockInfo | undefined {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    return undefined;
  }
}

function active(lock: LockInfo | undefined): lock is LockInfo {
  if (
    !lock ||
    !Number.isInteger(lock.pid) ||
    lock.pid <= 0 ||
    !Number.isFinite(lock.timestamp) ||
    Date.now() - lock.timestamp > 300_000
  )
    return false;
  try {
    process.kill(lock.pid, 0);
    return true;
  } catch (error) {
    return (error as NodeJS.ErrnoException).code === 'EPERM';
  }
}

export function acquireLock(): () => void {
  const file = path.resolve(LOCK_FILE);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const info = { pid: process.pid, timestamp: Date.now() };
  const create = () =>
    fs.writeFileSync(file, JSON.stringify(info), { flag: 'wx' });
  try {
    create();
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== 'EEXIST') throw error;
    const owner = readLock(file);
    if (active(owner)) {
      throw new Error(
        `Operation in progress (pid ${owner.pid}, started ${new Date(owner.timestamp).toISOString()}). If this is stale, delete ${LOCK_FILE}`,
      );
    }
    fs.rmSync(file, { force: true });
    try {
      create();
    } catch {
      throw new Error(
        'Lock contention: another process acquired the lock. Retry.',
      );
    }
  }
  return () => {
    const owner = readLock(file);
    if (owner?.pid === info.pid && owner.timestamp === info.timestamp)
      fs.rmSync(file, { force: true });
  };
}

export function releaseLock(): void {
  const owner = readLock(LOCK_FILE);
  if (!owner || owner.pid === process.pid)
    fs.rmSync(LOCK_FILE, { force: true });
}

export function isLocked(): boolean {
  return active(readLock(LOCK_FILE));
}

export async function withLock<T>(action: () => Promise<T>): Promise<T> {
  const release = acquireLock();
  try {
    return await action();
  } finally {
    release();
  }
}
