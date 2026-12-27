import fs from 'fs';
import path from 'path';
import Database from 'better-sqlite3';

import { STORE_DIR } from '../src/config.js';

export const authDir = path.join(STORE_DIR, 'auth');
export const databasePath = path.join(STORE_DIR, 'messages.db');

export function hasAuth(): boolean {
  return fs.existsSync(authDir) && fs.readdirSync(authDir).length > 0;
}

export function withDatabase<T>(
  readOnly: boolean,
  query: (db: Database.Database) => T,
): T {
  const db = new Database(databasePath, { readonly: readOnly });
  try {
    return query(db);
  } finally {
    db.close();
  }
}

export function countGroups(kind: 'registered' | 'whatsapp'): number {
  const sql =
    kind === 'registered'
      ? 'SELECT COUNT(*) FROM registered_groups'
      : "SELECT COUNT(*) FROM chats WHERE jid LIKE '%@g.us'";
  try {
    return withDatabase(true, (db) => Number(db.prepare(sql).pluck().get()));
  } catch {
    // A fresh install may have no database or no tables yet.
    return 0;
  }
}
