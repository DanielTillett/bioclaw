import fs from 'fs';

import { MOUNT_ALLOWLIST_PATH } from '../src/config.js';
import { readEnvFile } from '../src/env.js';
import { commandExists, getServiceManager, isRoot, probe } from './platform.js';
import { finish } from './status.js';
import { countGroups, hasAuth } from './store.js';

function serviceStatus(): string {
  switch (getServiceManager()) {
    case 'launchd': {
      const line = probe('launchctl', ['list'])
        ?.split('\n')
        .find((row) => /\scom\.nanoclaw$/.test(row));
      if (!line) return 'not_found';
      return /^\d+\s/.test(line.trim()) ? 'running' : 'stopped';
    }
    case 'systemd': {
      const scope = isRoot() ? [] : ['--user'];
      if (probe('systemctl', [...scope, 'is-active', 'nanoclaw']) !== null)
        return 'running';
      const units = probe('systemctl', [...scope, 'list-unit-files']);
      return units?.includes('nanoclaw.service') ? 'stopped' : 'not_found';
    }
    case 'none': {
      if (!fs.existsSync('nanoclaw.pid')) return 'not_found';
      try {
        const pid = Number(fs.readFileSync('nanoclaw.pid', 'utf8'));
        if (!Number.isInteger(pid) || pid <= 0) return 'not_found';
        process.kill(pid, 0);
        return 'running';
      } catch {
        return 'stopped';
      }
    }
  }
}

function channelAuth(): Record<string, string> {
  const tokens = {
    telegram: ['TELEGRAM_BOT_TOKEN'],
    slack: ['SLACK_BOT_TOKEN', 'SLACK_APP_TOKEN'],
    discord: ['DISCORD_BOT_TOKEN'],
  };
  const file = readEnvFile(Object.values(tokens).flat());
  const channels: Record<string, string> = {};
  if (hasAuth()) channels.whatsapp = 'authenticated';
  for (const [name, keys] of Object.entries(tokens)) {
    if (keys.every((key) => process.env[key] || file[key]))
      channels[name] = 'configured';
  }
  return channels;
}

function runtime(): string {
  if (commandExists('container')) return 'apple-container';
  return probe('docker', ['info']) === null ? 'none' : 'docker';
}

export async function run(_args: string[]): Promise<void> {
  const service = serviceStatus();
  const credentials =
    fs.existsSync('.env') &&
    /^(CLAUDE_CODE_OAUTH_TOKEN|ANTHROPIC_API_KEY)=/m.test(
      fs.readFileSync('.env', 'utf8'),
    );
  const auth = channelAuth();
  const channels = Object.keys(auth);
  const groups = countGroups('registered');
  const ready =
    service === 'running' && credentials && channels.length > 0 && groups > 0;
  finish(
    'VERIFY',
    {
      SERVICE: service,
      CONTAINER_RUNTIME: runtime(),
      CREDENTIALS: credentials ? 'configured' : 'missing',
      CONFIGURED_CHANNELS: channels.join(','),
      CHANNEL_AUTH: JSON.stringify(auth),
      REGISTERED_GROUPS: groups,
      MOUNT_ALLOWLIST: fs.existsSync(MOUNT_ALLOWLIST_PATH)
        ? 'configured'
        : 'missing',
    },
    ready ? 0 : 1,
  );
}
