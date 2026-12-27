import { exec } from 'child_process';
import fs from 'fs';
import path from 'path';

import makeWASocket, {
  Browsers,
  DisconnectReason,
  downloadMediaMessage,
  fetchLatestWaWebVersion,
  makeCacheableSignalKeyStore,
  normalizeMessageContent,
  useMultiFileAuthState,
  type WAMessage,
  type WASocket,
} from '@whiskeysockets/baileys';

import {
  ASSISTANT_HAS_OWN_NUMBER,
  ASSISTANT_NAME,
  GROUPS_DIR,
  STORE_DIR,
} from '../config.js';
import {
  getLastGroupSync,
  getRouterState,
  setLastGroupSync,
  setRouterState,
  updateChatName,
} from '../db.js';
import { isImageMessage, processImage } from '../image.js';
import { logger } from '../logger.js';
import { isVoiceMessage, transcribeAudioMessage } from '../transcription.js';
import type { Channel } from '../types.js';
import { registerChannel, type ChannelOpts } from './registry.js';

const authDir = path.join(STORE_DIR, 'auth');
const DAY_MS = 24 * 60 * 60 * 1000;
const INITIAL_RETRY_MS = 5000;

export interface WhatsAppChannelOpts extends ChannelOpts {}

interface Session {
  socket?: WASocket;
  waiters: Array<{ resolve(): void; reject(error: Error): void }>;
  reconnect?: NodeJS.Timeout;
  sync?: NodeJS.Timeout;
  exit?: NodeJS.Timeout;
}

interface Outgoing {
  jid: string;
  text: string;
}

// Each account owns its queue and acknowledgement state, even during a send.
class Outbox {
  pending: Outgoing[];
  delivered = false;
  delay = INITIAL_RETRY_MS;

  constructor(
    readonly key?: string,
    offline: Outgoing[] = [],
  ) {
    this.pending = key ? JSON.parse(getRouterState(key) ?? '[]') : [];
    if (offline.length) this.save([...this.pending, ...offline]);
  }

  save(queue: Outgoing[]): void {
    if (this.key) setRouterState(this.key, JSON.stringify(queue));
    this.pending = queue;
  }
}

function userId(jid: string): string {
  return jid.split(/[:@]/, 1)[0];
}

async function voiceContent(msg: WAMessage, socket: WASocket): Promise<string> {
  try {
    const text = await transcribeAudioMessage(msg, socket);
    return text
      ? `[Voice: ${text}]`
      : '[Voice Message - transcription unavailable]';
  } catch {
    logger.error('Voice transcription error');
    return '[Voice Message - transcription failed]';
  }
}

async function messageContent(
  msg: WAMessage,
  body: NonNullable<WAMessage['message']>,
  folder: string,
): Promise<string> {
  const imageCaption = body.imageMessage?.caption ?? '';
  const fallback =
    body.conversation ||
    body.extendedTextMessage?.text ||
    imageCaption ||
    body.videoMessage?.caption ||
    '';
  const doc = body.documentMessage;
  const pdf = doc?.mimetype === 'application/pdf';
  if (!pdf && !isImageMessage(msg)) return fallback;

  try {
    const buffer = await downloadMediaMessage(msg, 'buffer', {});
    const groupDir = path.join(GROUPS_DIR, folder);
    if (!pdf) {
      const image = await processImage(buffer, groupDir, imageCaption);
      return image?.content ?? fallback;
    }

    const name = path.basename(doc.fileName || `doc-${Date.now()}.pdf`);
    const relativePath = `attachments/${name}`;
    fs.mkdirSync(path.join(groupDir, 'attachments'), { recursive: true });
    fs.writeFileSync(path.join(groupDir, relativePath), buffer);
    const size = Math.round(buffer.length / 1024);
    const ref = `[PDF: ${relativePath} (${size}KB)]\nUse: pdf-reader extract ${relativePath}`;
    return doc.caption ? `${doc.caption}\n\n${ref}` : ref;
  } catch (err) {
    logger.warn(
      { err },
      pdf ? 'Failed to download PDF attachment' : 'Image - download failed',
    );
    return fallback;
  }
}

export class WhatsAppChannel implements Channel {
  name = 'whatsapp';
  private connected = false;
  private session?: Session;
  private readonly phones = new Map<string, string>();
  private outbox = new Outbox();
  private readonly inFlight = new Map<string | undefined, Outbox>();
  private sendRetry?: NodeJS.Timeout;

  constructor(private readonly opts: WhatsAppChannelOpts) {}

  ownsJid(jid: string): boolean {
    return jid.endsWith('@g.us') || jid.endsWith('@s.whatsapp.net');
  }

  isConnected(): boolean {
    return this.connected;
  }

  async connect(): Promise<void> {
    if (this.connected) return;
    return new Promise((resolve, reject) => {
      const waiter = { resolve, reject };
      if (this.session) {
        this.session.waiters.push(waiter);
        return;
      }

      // Wait for an open event, even if the first socket needs replacing.
      const session: Session = { waiters: [waiter] };
      this.session = session;
      this.startSocket(session).catch((err) => {
        if (this.session !== session) return;
        this.session = undefined;
        for (const pending of session.waiters) pending.reject(err);
      });
    });
  }

  async disconnect(): Promise<void> {
    const session = this.session;
    if (!session) return;
    this.session = undefined;
    this.connected = false;
    this.cancelSendRetry();
    clearTimeout(session.reconnect);
    clearTimeout(session.exit);
    clearInterval(session.sync);
    for (const pending of session.waiters) {
      pending.reject(new Error('WhatsApp connection cancelled'));
    }
    session.socket?.end(undefined);
  }

  private async startSocket(session: Session): Promise<void> {
    fs.mkdirSync(authDir, { recursive: true });
    const { state, saveCreds } = await useMultiFileAuthState(authDir);
    if (this.session !== session) return;
    const latest = await fetchLatestWaWebVersion({}).catch((err) => {
      logger.warn(
        { err },
        'Failed to fetch latest WA Web version, using default',
      );
    });
    if (this.session !== session) return;

    const socket = makeWASocket({
      version: latest?.version,
      browser: Browsers.macOS('Chrome'),
      printQRInTerminal: false,
      logger,
      auth: {
        creds: state.creds,
        keys: makeCacheableSignalKeyStore(state.keys, logger),
      },
    });
    session.socket = socket;
    const current = () => this.session === session && session.socket === socket;

    socket.ev.on('creds.update', () => {
      if (current()) return saveCreds();
    });
    socket.ev.on('messages.upsert', async ({ messages }) => {
      for (const msg of messages) {
        if (!current()) return;
        try {
          await this.receive(socket, msg);
        } catch (err) {
          logger.error({ err, msgId: msg.key?.id }, 'Error processing message');
        }
      }
    });
    socket.ev.on('connection.update', ({ connection, lastDisconnect, qr }) => {
      if (!current()) return;
      if (qr && !session.exit) {
        const message =
          'WhatsApp authentication required. Run /setup in Claude Code.';
        logger.error(message);
        exec(
          `osascript -e 'display notification "${message}" with title "NanoClaw" sound name "Basso"'`,
        );
        session.exit = setTimeout(() => process.exit(1), 1000);
      }
      if (connection === 'open') this.opened(session, socket);
      if (connection !== 'close') return;

      session.socket = undefined;
      this.connected = false;
      this.cancelSendRetry();
      const error = lastDisconnect?.error as
        { output?: { statusCode?: number } } | undefined;
      const reason = error?.output?.statusCode;
      logger.info(
        { reason, queuedMessages: this.outbox.pending.length },
        'Connection closed',
      );
      if (reason === DisconnectReason.loggedOut) {
        logger.info('Logged out. Run /setup to re-authenticate.');
        process.exit(0);
      } else {
        this.reconnect(session, INITIAL_RETRY_MS);
      }
    });
  }

  private reconnect(session: Session, delayMs: number): void {
    logger.info({ delayMs }, 'Reconnecting...');
    session.reconnect = setTimeout(() => {
      if (this.session !== session) return;
      this.startSocket(session).catch((err) => {
        if (this.session !== session) return;
        logger.error({ err }, 'Reconnection attempt failed');
        this.reconnect(session, Math.min(300_000, delayMs * 2));
      });
    }, delayMs);
  }

  private opened(session: Session, socket: WASocket): void {
    const account = socket.user && userId(socket.user.id);
    if (account) {
      const key = `whatsapp_outbox:${account}`;
      if (this.outbox.key !== key) {
        const offline = this.outbox.key ? [] : this.outbox.pending;
        // A previous send on this account may still be awaiting its receipt.
        this.outbox = this.inFlight.get(key) ?? new Outbox(key, offline);
        this.phones.clear();
      }
      if (socket.user?.lid) {
        this.phones.set(userId(socket.user.lid), `${account}@s.whatsapp.net`);
      }
    }

    this.connected = true;
    logger.info('Connected to WhatsApp');
    socket.sendPresenceUpdate('available').catch((err) => {
      logger.warn({ err }, 'Failed to send presence update');
    });
    this.cancelSendRetry();
    void this.flushOutgoingQueue();
    void this.syncGroupMetadata();
    session.sync ??= setInterval(() => void this.syncGroupMetadata(), DAY_MS);
    for (const waiter of session.waiters.splice(0)) waiter.resolve();
  }

  private async translateJid(socket: WASocket, jid: string): Promise<string> {
    if (!jid.endsWith('@lid')) return jid;
    const id = userId(jid);
    const known = this.phones.get(id);
    if (known) return known;
    try {
      const phone = await socket.signalRepository?.lidMapping?.getPNForLID(jid);
      if (phone && this.session?.socket === socket) {
        const resolved = `${userId(phone)}@s.whatsapp.net`;
        this.phones.set(id, resolved);
        return resolved;
      }
    } catch (err) {
      logger.debug({ err, jid }, 'Failed to resolve LID via signalRepository');
    }
    return jid;
  }

  private async receive(socket: WASocket, msg: WAMessage): Promise<void> {
    const { key, message } = msg;
    const remote = key.remoteJid;
    if (!message || !remote || remote === 'status@broadcast') return;
    const body = normalizeMessageContent(message);
    if (!body) return;

    const jid = await this.translateJid(socket, remote);
    if (this.session?.socket !== socket) return;
    const timestamp = new Date(
      Number(msg.messageTimestamp) * 1000,
    ).toISOString();
    this.opts.onChatMetadata(
      jid,
      timestamp,
      undefined,
      this.name,
      jid.endsWith('@g.us'),
    );

    // Only registered chats can store content or request media processing.
    const groups = this.opts.registeredGroups();
    if (!Object.hasOwn(groups, jid) || !groups[jid]) return;
    const text = await messageContent(msg, body, groups[jid].folder);
    const voice = isVoiceMessage(msg);
    if (!text && !voice) return;
    const sender = key.participant || remote;
    const fromMe = key.fromMe || false;
    const content = voice ? await voiceContent(msg, socket) : text;
    this.opts.onMessage(jid, {
      id: key.id || '',
      chat_jid: jid,
      sender,
      sender_name: msg.pushName || sender.split('@')[0],
      content,
      timestamp,
      is_from_me: fromMe,
      is_bot_message: ASSISTANT_HAS_OWN_NUMBER
        ? fromMe
        : text.startsWith(`${ASSISTANT_NAME}:`),
    });
  }

  async setTyping(jid: string, isTyping: boolean): Promise<void> {
    try {
      await this.session?.socket?.sendPresenceUpdate(
        isTyping ? 'composing' : 'paused',
        jid,
      );
    } catch (err) {
      logger.debug({ jid, err }, 'Failed to update typing status');
    }
  }

  async syncGroupMetadata(force = false): Promise<void> {
    const socket = this.session?.socket;
    if (!socket) return;
    try {
      const last = !force && getLastGroupSync();
      if (last && Date.now() - Date.parse(last) < DAY_MS) return;

      const groups = await socket.groupFetchAllParticipating();
      if (this.session?.socket !== socket) return;
      let count = 0;
      for (const [jid, { subject }] of Object.entries(groups)) {
        if (!subject) continue;
        updateChatName(jid, subject);
        count++;
      }
      setLastGroupSync();
      logger.info({ count }, 'Group metadata synced');
    } catch (err) {
      logger.error({ err }, 'Failed to sync group metadata');
    }
  }

  async sendMessage(jid: string, text: string): Promise<void> {
    const message = ASSISTANT_HAS_OWN_NUMBER
      ? text
      : `${ASSISTANT_NAME}: ${text}`;
    this.outbox.save([...this.outbox.pending, { jid, text: message }]);
    if (!this.sendRetry) await this.flushOutgoingQueue();
  }

  private cancelSendRetry(): void {
    clearTimeout(this.sendRetry);
    this.sendRetry = undefined;
  }

  private async flushOutgoingQueue(): Promise<void> {
    const box = this.outbox;
    if (!this.connected || !box.pending.length || this.inFlight.has(box.key))
      return;
    this.inFlight.set(box.key, box);
    try {
      while (this.connected && this.outbox === box && box.pending.length) {
        const socket = this.session?.socket;
        if (!socket) break;
        const { jid, text } = box.pending[0];
        // A failed acknowledgement must only retry the database write.
        if (!box.delivered) {
          await socket.sendMessage(jid, { text });
          box.delivered = true;
        }
        box.save(box.pending.slice(1));
        box.delivered = false;
        box.delay = INITIAL_RETRY_MS;
        logger.info({ jid, length: text.length }, 'Message sent');
      }
    } catch (err) {
      logger.warn(
        { err, queueSize: box.pending.length },
        'WhatsApp outbox flush failed, keeping pending messages',
      );
      if (!this.connected || this.outbox !== box) return;
      this.sendRetry = setTimeout(() => {
        this.sendRetry = undefined;
        void this.flushOutgoingQueue();
      }, box.delay);
      this.sendRetry.unref();
      box.delay = Math.min(60_000, box.delay * 2);
    } finally {
      this.inFlight.delete(box.key);
    }
  }
}

registerChannel('whatsapp', (opts) => {
  if (fs.existsSync(path.join(authDir, 'creds.json'))) {
    return new WhatsAppChannel(opts);
  }
  logger.warn(
    'WhatsApp: credentials not found. Run /add-whatsapp to authenticate.',
  );
  return null;
});
