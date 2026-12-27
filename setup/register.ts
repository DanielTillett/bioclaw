import fs from 'fs';
import path from 'path';

import { DATA_DIR, GROUPS_DIR, STORE_DIR } from '../src/config.js';
import { isValidGroupFolder } from '../src/group-folder.js';
import { options } from './options.js';
import { finish } from './status.js';
import { withDatabase } from './store.js';

function customiseAssistant(folder: string, name: string): void {
  for (const group of ['global', folder]) {
    const file = path.join(GROUPS_DIR, group, 'CLAUDE.md');
    if (!fs.existsSync(file)) continue;
    const updated = fs
      .readFileSync(file, 'utf8')
      .replace(/^# Andy$/m, () => `# ${name}`)
      .replaceAll('You are Andy', () => `You are ${name}`);
    fs.writeFileSync(file, updated);
  }

  const env = fs.existsSync('.env') ? fs.readFileSync('.env', 'utf8') : '';
  const assignment = `ASSISTANT_NAME="${name}"`;
  const existing = /^ASSISTANT_NAME=.*$/m;
  const updated = existing.test(env)
    ? env.replace(existing, () => assignment)
    : `${env}${env && !env.endsWith('\n') ? '\n' : ''}${assignment}\n`;
  fs.writeFileSync('.env', updated, { mode: 0o600 });
}

export async function run(args: string[]): Promise<void> {
  const { flags, values } = options(
    args,
    '--jid',
    '--name',
    '--folder',
    '--trigger',
    '--channel',
    '--assistant-name',
  );
  const jid = values.get('--jid');
  const name = values.get('--name');
  const folder = values.get('--folder');
  const trigger = values.get('--trigger');
  const channel = values.get('--channel') ?? 'whatsapp';
  const assistant = values.get('--assistant-name') || 'Andy';
  const requiresTrigger = !flags.has('--no-trigger-required');
  const invalid = (error: string) =>
    finish('REGISTER_CHANNEL', { ERROR: error }, 4);
  if (!jid || !name || !folder || !trigger)
    return invalid('missing_required_args');
  if (!isValidGroupFolder(folder)) return invalid('invalid_folder');
  if (/[\r\n]/.test(assistant)) return invalid('invalid_assistant_name');

  fs.mkdirSync(DATA_DIR, { recursive: true });
  fs.mkdirSync(STORE_DIR, { recursive: true });
  withDatabase(false, (db) => {
    db.exec(`CREATE TABLE IF NOT EXISTS registered_groups (
      jid TEXT PRIMARY KEY, name TEXT NOT NULL, folder TEXT NOT NULL UNIQUE,
      trigger_pattern TEXT NOT NULL, added_at TEXT NOT NULL, container_config TEXT,
      requires_trigger INTEGER DEFAULT 1, is_main INTEGER DEFAULT 0
    )`);
    db.prepare(
      `INSERT OR REPLACE INTO registered_groups
      (jid, name, folder, trigger_pattern, added_at, requires_trigger, is_main)
      VALUES (?, ?, ?, ?, ?, ?, ?)`,
    ).run(
      jid,
      name,
      folder,
      trigger,
      new Date().toISOString(),
      Number(requiresTrigger),
      Number(flags.has('--is-main')),
    );
  });

  fs.mkdirSync(path.join(GROUPS_DIR, folder, 'logs'), { recursive: true });
  if (assistant !== 'Andy') customiseAssistant(folder, assistant);

  finish('REGISTER_CHANNEL', {
    JID: jid,
    NAME: name,
    FOLDER: folder,
    CHANNEL: channel.toLowerCase(),
    TRIGGER: trigger,
    REQUIRES_TRIGGER: requiresTrigger,
    ASSISTANT_NAME: assistant,
    NAME_UPDATED: assistant !== 'Andy',
  });
}
