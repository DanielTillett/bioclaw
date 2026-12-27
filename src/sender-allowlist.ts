import fs from 'fs';

import { SENDER_ALLOWLIST_PATH } from './config.js';
import { logger } from './logger.js';

export interface ChatAllowlistEntry {
  allow: '*' | string[];
  mode: 'trigger' | 'drop';
}

export interface SenderAllowlistConfig {
  default: ChatAllowlistEntry;
  chats: Record<string, ChatAllowlistEntry>;
  logDenied: boolean;
}

function validEntry(value: unknown): value is ChatAllowlistEntry {
  if (!value || typeof value !== 'object') return false;
  const { mode, allow } = value as Partial<ChatAllowlistEntry>;
  if (mode !== 'trigger' && mode !== 'drop') return false;
  return (
    allow === '*' ||
    (Array.isArray(allow) && allow.every((id) => typeof id === 'string'))
  );
}

export function loadSenderAllowlist(
  pathOverride?: string,
): SenderAllowlistConfig {
  const path = pathOverride ?? SENDER_ALLOWLIST_PATH;
  const fallback: SenderAllowlistConfig = {
    default: { mode: 'trigger', allow: '*' },
    chats: {},
    logDenied: true,
  };

  let config: Partial<SenderAllowlistConfig> | null;
  try {
    config = JSON.parse(fs.readFileSync(path, 'utf8'));
  } catch (err) {
    if (err instanceof SyntaxError) {
      logger.warn({ path }, 'sender-allowlist: invalid JSON');
    } else if ((err as NodeJS.ErrnoException).code !== 'ENOENT') {
      logger.warn({ err, path }, 'sender-allowlist: cannot read config');
    }
    return fallback;
  }

  if (!validEntry(config?.default)) {
    logger.warn({ path }, 'sender-allowlist: invalid or missing default entry');
    return fallback;
  }

  const chats =
    config.chats && typeof config.chats === 'object' ? config.chats : {};
  const validChats = Object.entries(chats).filter(([jid, entry]) => {
    if (validEntry(entry)) return true;
    logger.warn({ jid, path }, 'sender-allowlist: skipping invalid chat entry');
    return false;
  });
  return {
    default: config.default,
    chats: Object.fromEntries(validChats),
    logDenied: config.logDenied !== false,
  };
}

function rule(chatJid: string, cfg: SenderAllowlistConfig): ChatAllowlistEntry {
  return Object.hasOwn(cfg.chats, chatJid) ? cfg.chats[chatJid] : cfg.default;
}

export function isSenderAllowed(
  chatJid: string,
  sender: string,
  cfg: SenderAllowlistConfig,
): boolean {
  const { allow } = rule(chatJid, cfg);
  return allow === '*' || allow.includes(sender);
}

export function shouldDropMessage(
  chatJid: string,
  cfg: SenderAllowlistConfig,
): boolean {
  return rule(chatJid, cfg).mode === 'drop';
}

export function isTriggerAllowed(
  chatJid: string,
  sender: string,
  cfg: SenderAllowlistConfig,
): boolean {
  const allowed = isSenderAllowed(chatJid, sender, cfg);
  if (cfg.logDenied && !allowed) {
    logger.debug(
      { chatJid, sender },
      'sender-allowlist: trigger denied for sender',
    );
  }
  return allowed;
}
