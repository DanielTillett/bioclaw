import fs from 'fs';

import type { GroupMetadata } from '@whiskeysockets/baileys';
import pino from 'pino';

import { logger } from '../src/logger.js';
import { options } from './options.js';
import { probe } from './platform.js';
import { finish } from './status.js';
import {
  authDir,
  countGroups,
  databasePath,
  hasAuth,
  withDatabase,
} from './store.js';

function listGroups(limit: number): void {
  if (!fs.existsSync(databasePath)) {
    console.error('ERROR: database not found');
    process.exitCode = 1;
    return;
  }
  const rows = withDatabase(true, (db) =>
    db
      .prepare<[number], { jid: string; name: string }>(
        `SELECT jid, name FROM chats WHERE jid LIKE '%@g.us' AND name <> jid
     ORDER BY last_message_time DESC LIMIT ?`,
      )
      .all(limit),
  );
  for (const { jid, name } of rows) console.log(`${jid}|${name}`);
}

async function fetchGroups(): Promise<Record<string, GroupMetadata>> {
  const {
    default: connect,
    Browsers,
    useMultiFileAuthState,
    makeCacheableSignalKeyStore,
  } = await import('@whiskeysockets/baileys');
  const { state, saveCreds } = await useMultiFileAuthState(authDir);
  const quiet = pino({ level: 'silent' });
  const socket = connect({
    autoConnect: false,
    reconnect: false,
    auth: {
      creds: state.creds,
      keys: makeCacheableSignalKeyStore(state.keys, quiet),
    },
    logger: quiet,
    browser: Browsers.macOS('Chrome'),
  });
  socket.ev.on('creds.update', saveCreds);
  const timeout = setTimeout(
    () => void socket.destroy(new Error('Group sync timed out')),
    30_000,
  );
  try {
    await socket.connect();
    return await socket.groupFetchAllParticipating();
  } finally {
    clearTimeout(timeout);
    await socket.destroy();
  }
}

function saveGroups(groups: Record<string, GroupMetadata>): void {
  withDatabase(false, (db) => {
    db.pragma('journal_mode = WAL');
    db.exec(
      'CREATE TABLE IF NOT EXISTS chats (jid TEXT PRIMARY KEY, name TEXT, last_message_time TEXT)',
    );
    const save =
      db.prepare(`INSERT INTO chats (jid, name, last_message_time) VALUES (?, ?, ?)
      ON CONFLICT(jid) DO UPDATE SET name = excluded.name`);
    const now = new Date().toISOString();
    db.transaction(() => {
      for (const [jid, { subject }] of Object.entries(groups)) {
        if (subject) save.run(jid, subject, now);
      }
    })();
  });
}

export async function run(args: string[]): Promise<void> {
  const { flags, values } = options(args, '--limit');
  if (flags.has('--list'))
    return listGroups(Number.parseInt(values.get('--limit') || '30', 10));

  // Other channels discover their group names at runtime.
  if (!hasAuth()) {
    return finish('SYNC_GROUPS', {
      BUILD: 'skipped',
      SYNC: 'skipped',
      GROUPS_IN_DB: 0,
      REASON: 'whatsapp_not_configured',
    });
  }
  if (probe('npm', ['run', 'build']) === null) {
    return finish(
      'SYNC_GROUPS',
      {
        BUILD: 'failed',
        SYNC: 'skipped',
        GROUPS_IN_DB: 0,
        ERROR: 'build_failed',
      },
      1,
    );
  }
  let synced = false;
  try {
    saveGroups(await fetchGroups());
    synced = true;
  } catch (err) {
    logger.error({ err }, 'WhatsApp group sync failed');
  }
  finish(
    'SYNC_GROUPS',
    {
      BUILD: 'success',
      SYNC: synced ? 'success' : 'failed',
      GROUPS_IN_DB: countGroups('whatsapp'),
    },
    synced ? 0 : 1,
  );
}
