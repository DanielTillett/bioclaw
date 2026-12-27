import fs from 'fs';
import os from 'os';
import path from 'path';

import { logger } from '../src/logger.js';
import {
  getNodePath,
  getPlatform,
  getServiceManager,
  isRoot,
  probe,
} from './platform.js';
import { finish } from './status.js';

const root = process.cwd();
const home = os.homedir();
const node = getNodePath();
const entry = path.join(root, 'dist', 'index.js');
const stdout = path.join(root, 'logs', 'nanoclaw.log');
const stderr = path.join(root, 'logs', 'nanoclaw.error.log');
const searchPath = `/usr/local/bin:/usr/bin:/bin:${home}/.local/bin`;

function install(file: string, contents: string, mode = 0o644): void {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, contents, { mode });
  logger.info({ file }, 'Wrote service configuration');
}

function xml(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;');
}

function launchd() {
  const plist = path.join(home, 'Library/LaunchAgents/com.nanoclaw.plist');
  install(
    plist,
    `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.nanoclaw</string>
  <key>ProgramArguments</key>
  <array><string>${xml(node)}</string><string>${xml(entry)}</string></array>
  <key>WorkingDirectory</key><string>${xml(root)}</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>${xml(searchPath)}</string>
    <key>HOME</key><string>${xml(home)}</string>
  </dict>
  <key>StandardOutPath</key><string>${xml(stdout)}</string>
  <key>StandardErrorPath</key><string>${xml(stderr)}</string>
</dict>
</plist>\n`,
  );
  if (probe('launchctl', ['load', plist]) === null) {
    logger.warn('launchctl load failed. The service may already be loaded.');
  }
  const services = probe('launchctl', ['list']) ?? '';
  return {
    SERVICE_TYPE: 'launchd',
    PLIST_PATH: plist,
    SERVICE_LOADED: /\scom\.nanoclaw$/m.test(services),
  };
}

function shellQuote(value: string): string {
  return "'" + value.replaceAll("'", "'\\''") + "'";
}

function nohup() {
  const wrapper = path.join(root, 'start-nanoclaw.sh');
  install(
    wrapper,
    `#!/bin/bash
set -euo pipefail
cd ${shellQuote(root)}
entry=${shellQuote(entry)}

if [[ -f nanoclaw.pid ]]; then
  old_pid=$(cat nanoclaw.pid)
  if [[ "$old_pid" =~ ^[1-9][0-9]*$ ]] && grep -Fzxq -- "$entry" "/proc/$old_pid/cmdline" 2>/dev/null; then
    echo "Stopping existing NanoClaw (PID $old_pid)..."
    kill "$old_pid" 2>/dev/null || true
    sleep 2
  fi
fi

nohup ${shellQuote(node)} "$entry" >> logs/nanoclaw.log 2>> logs/nanoclaw.error.log &
echo $! > nanoclaw.pid
echo "NanoClaw started (PID $!)"
echo "Logs: tail -f $PWD/logs/nanoclaw.log"
`,
    0o755,
  );
  return {
    SERVICE_TYPE: 'nohup',
    WRAPPER_PATH: wrapper,
    SERVICE_LOADED: false,
    FALLBACK: 'wsl_no_systemd',
  };
}

function systemd() {
  const system = isRoot();
  const control = (...args: string[]) =>
    probe('systemctl', system ? args : ['--user', ...args]);
  if (!system && control('daemon-reload') === null) {
    logger.warn('No systemd user session available');
    return nohup();
  }

  const dir = system
    ? '/etc/systemd/system'
    : path.join(home, '.config/systemd/user');
  const unit = path.join(dir, 'nanoclaw.service');
  const escape = (value: string) => value.replaceAll('%', '%%');
  const argument = (value: string) =>
    JSON.stringify(escape(value).replaceAll('$', () => '$$'));
  install(
    unit,
    `[Unit]
Description=NanoClaw Personal Assistant
After=network.target

[Service]
Type=simple
ExecStart=${argument(node)} ${argument(entry)}
WorkingDirectory=${escape(root)}
Restart=always
RestartSec=5
Environment=${JSON.stringify('HOME=' + escape(home))}
Environment=${JSON.stringify('PATH=' + escape(searchPath))}
StandardOutput=append:${escape(stdout)}
StandardError=append:${escape(stderr)}

[Install]
WantedBy=${system ? 'multi-user.target' : 'default.target'}
`,
  );

  // The systemd user session can lag behind a change to Docker group membership.
  const stale =
    !system &&
    probe(
      'systemd-run',
      ['--user', '--pipe', '--wait', 'docker', 'info'],
      10000,
    ) === null &&
    probe('docker', ['info'], 5000) !== null;

  // Only stop prior instances of this checkout's entry point.
  const literal = entry.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  probe('pkill', ['-f', `(^|[[:space:]])${literal}([[:space:]]|$)`]);
  for (const args of [
    ['daemon-reload'],
    ['enable', 'nanoclaw'],
    ['start', 'nanoclaw'],
  ]) {
    if (control(...args) === null) logger.error({ args }, 'systemctl failed');
  }
  return {
    SERVICE_TYPE: system ? 'systemd-system' : 'systemd-user',
    UNIT_PATH: unit,
    SERVICE_LOADED: control('is-active', 'nanoclaw') !== null,
    ...(stale ? { DOCKER_GROUP_STALE: true } : {}),
  };
}

export async function run(_args: string[]): Promise<void> {
  const paths = { NODE_PATH: node, PROJECT_PATH: root };
  const fail = (error: string) =>
    finish(
      'SETUP_SERVICE',
      {
        SERVICE_TYPE: 'unknown',
        ...paths,
        ERROR: error,
      },
      1,
    );
  if (probe('npm', ['run', 'build']) === null) return fail('build_failed');
  fs.mkdirSync(path.dirname(stdout), { recursive: true });
  const manager = getServiceManager();
  if (manager === 'none' && getPlatform() !== 'linux')
    return fail('unsupported_platform');
  const service = { launchd, systemd, none: nohup }[manager]();
  finish('SETUP_SERVICE', { ...paths, ...service });
}
