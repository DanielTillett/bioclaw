import Database from 'better-sqlite3';
import fs from 'fs';
import path from 'path';

import { ASSISTANT_NAME, DATA_DIR, STORE_DIR } from './config.js';
import { isValidGroupFolder } from './group-folder.js';
import { logger } from './logger.js';
import type {
  NewMessage,
  RegisteredGroup,
  ScheduledTask,
  TaskRunLog,
} from './types.js';

let db: Database.Database;

function rows<T>(sql: string, ...params: unknown[]): T[] {
  return db.prepare<unknown[], T>(sql).all(...params);
}

function execute(sql: string, ...params: unknown[]): void {
  db.prepare(sql).run(...params);
}

const schema = `
  CREATE TABLE IF NOT EXISTS chats (
    jid TEXT PRIMARY KEY, name TEXT, last_message_time TEXT,
    channel TEXT, is_group INTEGER DEFAULT 0
  );
  CREATE TABLE IF NOT EXISTS messages (
    id TEXT, chat_jid TEXT, sender TEXT, sender_name TEXT, content TEXT,
    timestamp TEXT, is_from_me INTEGER, is_bot_message INTEGER DEFAULT 0,
    PRIMARY KEY (id, chat_jid), FOREIGN KEY (chat_jid) REFERENCES chats(jid)
  );
  CREATE INDEX IF NOT EXISTS idx_timestamp ON messages(timestamp);

  CREATE TABLE IF NOT EXISTS scheduled_tasks (
    id TEXT PRIMARY KEY, group_folder TEXT NOT NULL, chat_jid TEXT NOT NULL,
    prompt TEXT NOT NULL, schedule_type TEXT NOT NULL, schedule_value TEXT NOT NULL,
    next_run TEXT, last_run TEXT, last_result TEXT, status TEXT DEFAULT 'active',
    created_at TEXT NOT NULL, context_mode TEXT DEFAULT 'isolated'
  );
  CREATE INDEX IF NOT EXISTS idx_next_run ON scheduled_tasks(next_run);
  CREATE INDEX IF NOT EXISTS idx_status ON scheduled_tasks(status);
  CREATE TABLE IF NOT EXISTS task_run_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL, run_at TEXT NOT NULL,
    duration_ms INTEGER NOT NULL, status TEXT NOT NULL, result TEXT, error TEXT,
    FOREIGN KEY (task_id) REFERENCES scheduled_tasks(id)
  );
  CREATE INDEX IF NOT EXISTS idx_task_run_logs ON task_run_logs(task_id, run_at);

  CREATE TABLE IF NOT EXISTS router_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS sessions (group_folder TEXT PRIMARY KEY, session_id TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS registered_groups (
    jid TEXT PRIMARY KEY, name TEXT NOT NULL, folder TEXT NOT NULL UNIQUE,
    trigger_pattern TEXT NOT NULL, added_at TEXT NOT NULL, container_config TEXT,
    requires_trigger INTEGER DEFAULT 1, is_main INTEGER DEFAULT 0
  );
`;

// Only backfill newly added columns. Existing flags may have been set by the user.
function addColumn(table: string, name: string, definition: string): boolean {
  if (
    db
      .prepare('SELECT 1 FROM pragma_table_info(?) WHERE name = ?')
      .get(table, name)
  )
    return false;
  db.exec(`ALTER TABLE ${table} ADD COLUMN ${name} ${definition}`);
  return true;
}

function initialiseSchema(): void {
  db.exec(schema);
  const flag = 'INTEGER DEFAULT 0';
  addColumn('scheduled_tasks', 'context_mode', "TEXT DEFAULT 'isolated'");
  if (addColumn('messages', 'is_bot_message', flag))
    execute(
      'UPDATE messages SET is_bot_message = 1 WHERE content LIKE ?',
      `${ASSISTANT_NAME}:%`,
    );
  if (addColumn('registered_groups', 'is_main', flag))
    execute("UPDATE registered_groups SET is_main = 1 WHERE folder = 'main'");

  const channel = addColumn('chats', 'channel', 'TEXT');
  const group = addColumn('chats', 'is_group', flag);
  if (!channel && !group) return;
  for (const [pattern, service, isGroup] of [
    ['%@g.us', 'whatsapp', 1],
    ['%@s.whatsapp.net', 'whatsapp', 0],
    ['dc:%', 'discord', 1],
    ['tg:%', 'telegram', 1],
  ] as const) {
    if (channel)
      execute(
        'UPDATE chats SET channel = ? WHERE jid LIKE ?',
        service,
        pattern,
      );
    if (group)
      execute(
        'UPDATE chats SET is_group = ? WHERE jid LIKE ?',
        isGroup,
        pattern,
      );
  }
}

function openDatabase(filename: string): void {
  db = new Database(filename);
  db.transaction(initialiseSchema)();
}

export function initDatabase(): void {
  fs.mkdirSync(STORE_DIR, { recursive: true });
  openDatabase(path.join(STORE_DIR, 'messages.db'));
  migrateJsonState();
  migrateLegacyIntervals();
}

/** @internal */
export function _initTestDatabase(): void {
  openDatabase(':memory:');
}

export function migrateLegacyIntervals(): void {
  const key = 'normalised_interval_values_v1';
  if (getRouterState(key)) return;
  db.transaction(() => {
    // Older versions accepted a decimal prefix followed by arbitrary text.
    const intervals = rows<Pick<ScheduledTask, 'id' | 'schedule_value'>>(
      "SELECT id, schedule_value FROM scheduled_tasks WHERE schedule_type = 'interval'",
    );
    for (const { id, schedule_value } of intervals) {
      const period = Number.parseInt(schedule_value, 10);
      if (
        period > 0 &&
        Number.isSafeInteger(period) &&
        String(period) !== schedule_value
      )
        updateTask(id, { schedule_value: String(period) });
    }
    setRouterState(key, '1');
  })();
}

export interface ChatInfo {
  jid: string;
  name: string;
  last_message_time: string;
  channel: string;
  is_group: number;
}

export function storeChatMetadata(
  chatJid: string,
  timestamp: string,
  name?: string,
  channel?: string,
  isGroup?: boolean,
): void {
  db.prepare(
    `
    INSERT INTO chats (jid, name, last_message_time, channel, is_group)
    VALUES (@jid, COALESCE(@name, @jid), @timestamp, @channel, @group)
    ON CONFLICT(jid) DO UPDATE SET
      name = COALESCE(@name, chats.name),
      last_message_time = MAX(chats.last_message_time, @timestamp),
      channel = COALESCE(@channel, chats.channel),
      is_group = COALESCE(@group, chats.is_group)
  `,
  ).run({
    jid: chatJid,
    timestamp,
    name: name || null,
    channel: channel ?? null,
    group: isGroup === undefined ? null : Number(isGroup),
  });
}

export function updateChatName(chatJid: string, name: string): void {
  execute(
    `INSERT INTO chats (jid, name, last_message_time) VALUES (?, ?, ?)
    ON CONFLICT(jid) DO UPDATE SET name = excluded.name`,
    chatJid,
    name,
    new Date().toISOString(),
  );
}

export function getAllChats(): ChatInfo[] {
  return rows(
    'SELECT jid, name, last_message_time, channel, is_group FROM chats ORDER BY last_message_time DESC',
  );
}

const syncJid = '__group_sync__';
export function getLastGroupSync(): string | null {
  return (
    rows<ChatInfo>('SELECT * FROM chats WHERE jid = ?', syncJid)[0]
      ?.last_message_time || null
  );
}

export function setLastGroupSync(): void {
  execute(
    'INSERT OR REPLACE INTO chats (jid, name, last_message_time) VALUES (?, ?, ?)',
    syncJid,
    syncJid,
    new Date().toISOString(),
  );
}

// Update in place so replayed IDs retain their delivery position (rowid).
export function storeMessage(msg: NewMessage): void {
  db.prepare(
    `
    INSERT INTO messages (id, chat_jid, sender, sender_name, content, timestamp, is_from_me, is_bot_message)
    VALUES (@id, @chat_jid, @sender, @sender_name, @content, @timestamp, @is_from_me, @is_bot_message)
    ON CONFLICT(id, chat_jid) DO UPDATE SET
      sender = @sender, sender_name = @sender_name, content = @content,
      timestamp = @timestamp, is_from_me = @is_from_me, is_bot_message = @is_bot_message
  `,
  ).run({
    ...msg,
    is_from_me: msg.is_from_me ? 1 : 0,
    is_bot_message: msg.is_bot_message ? 1 : 0,
  });
}

export interface MessageCursor {
  sequence: number;
  legacy?: { timestamp: string; through: number };
}

export function initialMessageCursor(timestamp = ''): MessageCursor {
  const cursor: MessageCursor = { sequence: 0 };
  if (timestamp) {
    const through = db
      .prepare('SELECT COALESCE(MAX(rowid), 0) FROM messages')
      .pluck()
      .get() as number;
    cursor.legacy = { timestamp, through };
  }
  return cursor;
}

const messageFields =
  'id, chat_jid, sender, sender_name, content, timestamp, is_from_me';

function visibleMessages(jids: string[]): string {
  return `chat_jid IN (${jids.map(() => '?').join(',')})
    AND is_bot_message = 0 AND content NOT LIKE ? AND content <> ''`;
}

export function readMessagePage(
  jids: string[],
  cursor: MessageCursor,
  botPrefix: string,
  limit = 200,
) {
  const empty = { messages: [] as NewMessage[], cursor, more: false };
  if (!jids.length || limit === 0) return empty;
  // The timestamp only applies to messages present at the cursor upgrade.
  const { legacy } = cursor;
  const page = rows<NewMessage & { sequence: number }>(
    `
    SELECT rowid AS sequence, ${messageFields} FROM messages
    WHERE rowid > ? AND ${visibleMessages(jids)}
      ${legacy ? 'AND (rowid > ? OR timestamp > ?)' : ''}
    ORDER BY rowid LIMIT ?`,
    cursor.sequence,
    ...jids,
    `${botPrefix}:%`,
    ...(legacy ? [legacy.through, legacy.timestamp] : []),
    limit + 1,
  );
  if (!page.length) return empty;
  const more = page.length > limit;
  if (more) page.pop();
  const next: MessageCursor = { sequence: page[page.length - 1].sequence };
  if (legacy && next.sequence < legacy.through) next.legacy = legacy;
  return { messages: page as NewMessage[], cursor: next, more };
}

export function getNewMessages(
  jids: string[],
  lastTimestamp: string,
  botPrefix: string,
  limit = 200,
): { messages: NewMessage[]; newTimestamp: string } {
  const messages = jids.length
    ? rows<NewMessage>(
        `
    SELECT * FROM (
      SELECT ${messageFields} FROM messages
      WHERE timestamp > ? AND ${visibleMessages(jids)}
      ORDER BY timestamp DESC LIMIT ?
    ) ORDER BY timestamp`,
        lastTimestamp,
        ...jids,
        `${botPrefix}:%`,
        limit,
      )
    : [];
  return {
    messages,
    newTimestamp: messages.at(-1)?.timestamp ?? lastTimestamp,
  };
}

export function getMessagesSince(
  chatJid: string,
  sinceTimestamp: string,
  botPrefix: string,
  limit = 200,
): NewMessage[] {
  return getNewMessages([chatJid], sinceTimestamp, botPrefix, limit).messages;
}

export function createTask(
  task: Omit<ScheduledTask, 'last_run' | 'last_result'>,
): void {
  db.prepare(
    `INSERT INTO scheduled_tasks
    (id, group_folder, chat_jid, prompt, schedule_type, schedule_value, context_mode, next_run, status, created_at)
    VALUES (@id, @group_folder, @chat_jid, @prompt, @schedule_type, @schedule_value, @context_mode, @next_run, @status, @created_at)`,
  ).run({ ...task, context_mode: task.context_mode || 'isolated' });
}

export function getTaskById(id: string): ScheduledTask | undefined {
  return rows<ScheduledTask>(
    'SELECT * FROM scheduled_tasks WHERE id = ?',
    id,
  )[0];
}

export function getAllTasks(): ScheduledTask[] {
  return rows('SELECT * FROM scheduled_tasks ORDER BY created_at DESC');
}

const editable = [
  'prompt',
  'schedule_type',
  'schedule_value',
  'next_run',
  'status',
] as const;
type TaskUpdate = Partial<Pick<ScheduledTask, (typeof editable)[number]>>;

export function updateTask(id: string, updates: TaskUpdate): void {
  const fields = editable.filter((key) => updates[key] !== undefined);
  if (!fields.length) return;
  const assignments = fields.map((key) => `${key} = ?`).join(', ');
  execute(
    `UPDATE scheduled_tasks SET ${assignments} WHERE id = ?`,
    ...fields.map((key) => updates[key]),
    id,
  );
}

export function deleteTask(id: string): void {
  db.transaction(() => {
    execute('DELETE FROM task_run_logs WHERE task_id = ?', id);
    execute('DELETE FROM scheduled_tasks WHERE id = ?', id);
  })();
}

export function getDueTasks(): ScheduledTask[] {
  return rows(
    `SELECT * FROM scheduled_tasks WHERE status = 'active' AND next_run <= ? ORDER BY next_run`,
    new Date().toISOString(),
  );
}

export function updateTaskAfterRun(
  id: string,
  nextRun: string | null,
  lastResult: string,
): void {
  db.prepare(
    `UPDATE scheduled_tasks SET last_result = @lastResult, last_run = @now, next_run = @nextRun,
    status = CASE WHEN @nextRun IS NULL THEN 'completed' ELSE status END WHERE id = @id`,
  ).run({ id, nextRun, lastResult, now: new Date().toISOString() });
}

export function logTaskRun(log: TaskRunLog): void {
  db.prepare(
    `INSERT INTO task_run_logs (task_id, run_at, duration_ms, status, result, error)
    VALUES (@task_id, @run_at, @duration_ms, @status, @result, @error)`,
  ).run(log);
}

export function getRouterState(key: string): string | undefined {
  return db
    .prepare('SELECT value FROM router_state WHERE key = ?')
    .pluck()
    .get(key) as string | undefined;
}

export function setRouterState(key: string, value: string): void {
  execute(
    'INSERT OR REPLACE INTO router_state (key, value) VALUES (?, ?)',
    key,
    value,
  );
}

export function setSession(groupFolder: string, sessionId: string): void {
  execute(
    'INSERT OR REPLACE INTO sessions (group_folder, session_id) VALUES (?, ?)',
    groupFolder,
    sessionId,
  );
}

export function getAllSessions(): Record<string, string> {
  const sessions = db
    .prepare('SELECT group_folder, session_id FROM sessions')
    .raw()
    .all() as [string, string][];
  return Object.fromEntries(sessions);
}

interface GroupRow {
  jid: string;
  name: string;
  folder: string;
  trigger_pattern: string;
  added_at: string;
  container_config: string | null;
  requires_trigger: number | null;
  is_main: number | null;
}

function decodeGroup(row: GroupRow): RegisteredGroup | undefined {
  const {
    jid,
    name,
    folder,
    added_at,
    trigger_pattern,
    container_config,
    requires_trigger,
    is_main,
  } = row;
  if (!isValidGroupFolder(folder)) {
    logger.warn(
      { jid, folder },
      'Skipping registered group with invalid folder',
    );
    return;
  }
  return {
    name,
    folder,
    added_at,
    trigger: trigger_pattern,
    containerConfig: container_config
      ? JSON.parse(container_config)
      : undefined,
    requiresTrigger:
      requires_trigger === null ? undefined : requires_trigger === 1,
    isMain: is_main === 1 || undefined,
  };
}

export function getRegisteredGroup(
  jid: string,
): (RegisteredGroup & { jid: string }) | undefined {
  const [row] = rows<GroupRow>(
    'SELECT * FROM registered_groups WHERE jid = ?',
    jid,
  );
  const group = row && decodeGroup(row);
  if (group) return { jid, ...group };
}

export function setRegisteredGroup(jid: string, group: RegisteredGroup): void {
  if (!isValidGroupFolder(group.folder))
    throw new Error(`Invalid group folder "${group.folder}" for JID ${jid}`);
  execute(
    `INSERT OR REPLACE INTO registered_groups
    (jid, name, folder, trigger_pattern, added_at, container_config, requires_trigger, is_main)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
    jid,
    group.name,
    group.folder,
    group.trigger,
    group.added_at,
    group.containerConfig ? JSON.stringify(group.containerConfig) : null,
    group.requiresTrigger === false ? 0 : 1,
    group.isMain ? 1 : 0,
  );
}

export function getAllRegisteredGroups(): Record<string, RegisteredGroup> {
  const groups: Record<string, RegisteredGroup> = {};
  for (const row of rows<GroupRow>('SELECT * FROM registered_groups')) {
    const group = decodeGroup(row);
    if (group) groups[row.jid] = group;
  }
  return groups;
}

function readLegacy<T>(file: string): T | undefined {
  const filename = path.join(DATA_DIR, file);
  try {
    const data = JSON.parse(fs.readFileSync(filename, 'utf8'));
    fs.renameSync(filename, `${filename}.migrated`);
    return data;
  } catch {
    return undefined;
  }
}

function migrateJsonState(): void {
  const router = readLegacy<{
    last_timestamp?: string;
    last_agent_timestamp?: Record<string, string>;
  }>('router_state.json');
  if (router?.last_timestamp)
    setRouterState('last_timestamp', router.last_timestamp);
  if (router?.last_agent_timestamp)
    setRouterState(
      'last_agent_timestamp',
      JSON.stringify(router.last_agent_timestamp),
    );

  const sessions = readLegacy<Record<string, string>>('sessions.json');
  for (const [folder, id] of Object.entries(sessions ?? {}))
    setSession(folder, id);

  const groups = readLegacy<Record<string, RegisteredGroup>>(
    'registered_groups.json',
  );
  for (const [jid, group] of Object.entries(groups ?? {})) {
    try {
      setRegisteredGroup(jid, group);
    } catch (err) {
      logger.warn(
        { jid, folder: group?.folder, err },
        'Skipping migrated registered group with invalid folder',
      );
    }
  }
}
