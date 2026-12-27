import { spawnSync } from 'child_process';
import fs from 'fs';
import os from 'os';

export type Platform = 'macos' | 'linux' | 'unknown';
export type ServiceManager = 'launchd' | 'systemd' | 'none';

export function getPlatform(): Platform {
  switch (os.platform()) {
    case 'darwin':
      return 'macos';
    case 'linux':
      return 'linux';
    default:
      return 'unknown';
  }
}

function procValue(file: string): string {
  if (getPlatform() !== 'linux') return '';
  try {
    return fs.readFileSync(file, 'utf8').trim();
  } catch {
    return '';
  }
}

export function isWSL(): boolean {
  return /microsoft|wsl/i.test(procValue('/proc/version'));
}

export function isRoot(): boolean {
  return process.getuid?.() === 0;
}

export function isHeadless(): boolean {
  return (
    getPlatform() === 'linux' &&
    !process.env.DISPLAY &&
    !process.env.WAYLAND_DISPLAY
  );
}

export function hasSystemd(): boolean {
  return procValue('/proc/1/comm') === 'systemd';
}

export function getServiceManager(): ServiceManager {
  if (getPlatform() === 'macos') return 'launchd';
  return hasSystemd() ? 'systemd' : 'none';
}

// An empty result means success with no output. Only null indicates failure.
export function probe(
  command: string,
  args: string[],
  timeout?: number,
): string | null {
  const result = spawnSync(command, args, { encoding: 'utf8', timeout });
  return result.status === 0 ? result.stdout.trim() : null;
}

function locate(name: string): string | null {
  return probe('sh', ['-c', 'command -v "$1"', 'setup', name]);
}

export function commandExists(name: string): boolean {
  return Boolean(locate(name));
}

export function getNodePath(): string {
  return locate('node') || process.execPath;
}

export function getNodeVersion(): string | null {
  return probe('node', ['--version'])?.replace(/^v/, '') || null;
}

export function getNodeMajorVersion(): number | null {
  const major = Number.parseInt(getNodeVersion() ?? '', 10);
  return Number.isNaN(major) ? null : major;
}

export function openBrowser(url: string): boolean {
  if (getPlatform() === 'macos') return probe('open', [url]) !== null;
  if (getPlatform() !== 'linux') return false;
  if (probe('xdg-open', [url]) !== null) return true;
  if (!isWSL()) return false;
  return (
    probe('wslview', [url]) !== null ||
    probe('cmd.exe', ['/c', 'start', '', url]) !== null
  );
}
