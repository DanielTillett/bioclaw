import fs from 'fs';
import os from 'os';
import path from 'path';
import { MOUNT_ALLOWLIST_PATH } from './config.js';
import { logger } from './logger.js';
import type { AdditionalMount, MountAllowlist } from './types.js';

const denied = [
  '.ssh',
  '.gnupg',
  '.gpg',
  '.aws',
  '.azure',
  '.gcloud',
  '.kube',
  '.docker',
  'credentials',
  '.env',
  '.netrc',
  '.npmrc',
  '.pypirc',
  'id_rsa',
  'id_ed25519',
  'private_key',
  '.secret',
];
let policy: MountAllowlist | null | undefined;

export function loadMountAllowlist(): MountAllowlist | null {
  if (policy !== undefined) return policy;
  try {
    const rules: MountAllowlist = JSON.parse(
      fs.readFileSync(MOUNT_ALLOWLIST_PATH, 'utf8'),
    );
    if (
      !Array.isArray(rules.allowedRoots) ||
      !rules.allowedRoots.every(
        (root) =>
          typeof root?.path === 'string' &&
          root.path.trim() &&
          (root.allowReadWrite === undefined ||
            typeof root.allowReadWrite === 'boolean'),
      ) ||
      !Array.isArray(rules.blockedPatterns) ||
      !rules.blockedPatterns.every((value) => typeof value === 'string') ||
      typeof rules.nonMainReadOnly !== 'boolean'
    )
      throw new Error('Invalid mount policy');
    policy = {
      ...rules,
      blockedPatterns: [...new Set([...denied, ...rules.blockedPatterns])],
    };
  } catch (err) {
    logger.warn({ err }, 'Additional mounts disabled');
    policy = null;
  }
  return policy;
}

function canonical(file: string) {
  try {
    const home = process.env.HOME || os.homedir();
    return fs.realpathSync(
      file === '~'
        ? home
        : file.startsWith('~/')
          ? path.join(home, file.slice(2))
          : file,
    );
  } catch {
    return undefined;
  }
}

export interface MountValidationResult {
  allowed: boolean;
  reason: string;
  realHostPath?: string;
  resolvedContainerPath?: string;
  effectiveReadonly?: boolean;
}

export function validateMount(
  mount: AdditionalMount,
  isMain: boolean,
): MountValidationResult {
  const deny = (reason: string) => ({ allowed: false, reason });
  const rules = loadMountAllowlist();
  if (!rules) return deny('No mount allowlist configured');
  const target = mount.containerPath || path.basename(mount.hostPath);
  if (
    !target.trim() ||
    path.isAbsolute(target) ||
    target.includes('..') ||
    target.includes(':') ||
    path.normalize(target) === '.'
  )
    return deny('Invalid container path');
  const host = canonical(mount.hostPath);
  if (!host || host.includes(':')) return deny('Invalid host path');
  if (rules.blockedPatterns.some((pattern) => host.includes(pattern)))
    return deny('Blocked host path');

  for (const root of rules.allowedRoots) {
    const base = canonical(root.path);
    if (!base) continue;
    const relative = path.relative(base, host);
    if (relative.startsWith('..') || path.isAbsolute(relative)) continue;
    const writable =
      mount.readonly === false &&
      root.allowReadWrite &&
      (isMain || !rules.nonMainReadOnly);
    return {
      allowed: true,
      reason: 'Allowed under ' + root.path,
      realHostPath: host,
      resolvedContainerPath: target,
      effectiveReadonly: !writable,
    };
  }
  return deny('Host path outside allowed roots');
}

export function validateAdditionalMounts(
  mounts: AdditionalMount[],
  groupName: string,
  isMain: boolean,
) {
  return mounts.flatMap((mount) => {
    const {
      allowed,
      reason,
      realHostPath,
      resolvedContainerPath,
      effectiveReadonly,
    } = validateMount(mount, isMain);
    if (!allowed || !realHostPath || !resolvedContainerPath) {
      logger.warn({ groupName, reason }, 'Additional mount rejected');
      return [];
    }
    return [
      {
        hostPath: realHostPath,
        containerPath: '/workspace/extra/' + resolvedContainerPath,
        readonly: effectiveReadonly ?? true,
      },
    ];
  });
}
