import { exec } from 'child_process';
import fs from 'fs';
import path from 'path';

import makeWASocket, {
  Browsers,
  DisconnectReason,
  downloadMediaMessage,
  normalizeMessageContent,
  WASocket,
  fetchLatestWaWebVersion,
  makeCacheableSignalKeyStore,
  useMultiFileAuthState,
} from '@whiskeysockets/baileys';

import {
  ASSISTANT_HAS_OWN_NUMBER,
  ASSISTANT_NAME,
  GROUPS_DIR,
  STORE_DIR,
} from '../config.js';
import {
  getRouterState,
  setRouterState,
  getLastGroupSync,
  setLastGroupSync,
  updateChatName,
} from '../db.js';
import { isImageMessage, processImage } from '../image.js';
import { logger } from '../logger.js';
import { isVoiceMessage, transcribeAudioMessage } from '../transcription.js';
import {
  Channel,
  OnInboundMessage,
  OnChatMetadata,
  RegisteredGroup,
} from '../types.js';
import { registerChannel, ChannelOpts } from './registry.js';

const GROUP_SYNC_INTERVAL_MS = 24 * 60 * 60 * 1000; // 24 hours

export interface WhatsAppChannelOpts {
  onMessage: OnInboundMessage;
  onChatMetadata: OnChatMetadata;
  registeredGroups: () => Record<string, RegisteredGroup>;
}

interface ConnectionSession {
  waiters: Array<{ resolve: () => void; reject: (err: Error) => void }>;
  retry?: ReturnType<typeof setTimeout>;
  groupSync?: ReturnType<typeof setInterval>;
}

export class WhatsAppChannel implements Channel {
  name = 'whatsapp';

  private sock!: WASocket;
  private connected = false;
  private lidToPhoneMap: Record<string, string> = {};
  private outgoingQueue: Array<{ jid: string; text: string }> = [];
  private flushing = false;
  private sentHead?: (typeof this.outgoingQueue)[number];
  private outboxKey?: string;
  private sendRetry?: ReturnType<typeof setTimeout>;
  private retryDelayMs = 5000;
  private session?: ConnectionSession;

  private opts: WhatsAppChannelOpts;

  constructor(opts: WhatsAppChannelOpts) {
    this.opts = opts;
  }

  async connect(): Promise<void> {
    if (this.connected) return;
    return new Promise<void>((resolve, reject) => {
      // The session outlives individual sockets, including a failed first handshake.
      if (this.session) {
        this.session.waiters.push({ resolve, reject });
        return;
      }
      const session: ConnectionSession = { waiters: [{ resolve, reject }] };
      this.session = session;
      this.connectInternal(session).catch((err) => {
        if (this.session !== session) return;
        this.session = undefined;
        for (const waiter of session.waiters.splice(0)) waiter.reject(err);
      });
    });
  }

  private async connectInternal(session: ConnectionSession): Promise<void> {
    const authDir = path.join(STORE_DIR, 'auth');
    fs.mkdirSync(authDir, { recursive: true });

    const { state, saveCreds } = await useMultiFileAuthState(authDir);

    const { version } = await fetchLatestWaWebVersion({}).catch((err) => {
      logger.warn(
        { err },
        'Failed to fetch latest WA Web version, using default',
      );
      return { version: undefined };
    });
    if (this.session !== session) return;
    const sock = makeWASocket({
      version,
      auth: {
        creds: state.creds,
        keys: makeCacheableSignalKeyStore(state.keys, logger),
      },
      printQRInTerminal: false,
      logger,
      browser: Browsers.macOS('Chrome'),
    });

    this.sock = sock;
    let closed = false;
    sock.ev.on('connection.update', (update) => {
      if (closed || this.session !== session || this.sock !== sock) return;
      const { connection, lastDisconnect, qr } = update;

      if (qr) {
        const msg =
          'WhatsApp authentication required. Run /setup in Claude Code.';
        logger.error(msg);
        exec(
          `osascript -e 'display notification "${msg}" with title "NanoClaw" sound name "Basso"'`,
        );
        setTimeout(() => process.exit(1), 1000);
      }

      if (connection === 'close') {
        closed = true;
        this.clearSendRetry();
        this.connected = false;
        const reason = (
          lastDisconnect?.error as { output?: { statusCode?: number } }
        )?.output?.statusCode;
        const shouldReconnect = reason !== DisconnectReason.loggedOut;
        logger.info(
          {
            reason,
            shouldReconnect,
            queuedMessages: this.outgoingQueue.length,
          },
          'Connection closed',
        );

        if (shouldReconnect) {
          this.scheduleReconnect(session, 1);
        } else {
          logger.info('Logged out. Run /setup to re-authenticate.');
          process.exit(0);
        }
      } else if (connection === 'open') {
        this.restoreOutgoingQueue();
        this.connected = true;
        logger.info('Connected to WhatsApp');

        // Announce availability so WhatsApp relays subsequent presence updates (typing indicators)
        this.sock.sendPresenceUpdate('available').catch((err) => {
          logger.warn({ err }, 'Failed to send presence update');
        });

        // Build LID to phone mapping from auth state for self-chat translation
        if (this.sock.user) {
          const phoneUser = this.sock.user.id.split(':')[0];
          const lidUser = this.sock.user.lid?.split(':')[0];
          if (lidUser && phoneUser) {
            this.lidToPhoneMap[lidUser] = `${phoneUser}@s.whatsapp.net`;
            logger.debug({ lidUser, phoneUser }, 'LID to phone mapping set');
          }
        }

        // Flush any messages queued while disconnected
        this.flushOutgoingQueue().catch((err) =>
          logger.error({ err }, 'Failed to flush outgoing queue'),
        );

        // Sync group metadata on startup (respects 24h cache)
        this.syncGroupMetadata().catch((err) =>
          logger.error({ err }, 'Initial group sync failed'),
        );
        // Set up daily sync timer (only once)
        if (!session.groupSync) {
          session.groupSync = setInterval(() => {
            this.syncGroupMetadata().catch((err) =>
              logger.error({ err }, 'Periodic group sync failed'),
            );
          }, GROUP_SYNC_INTERVAL_MS);
        }

        for (const waiter of session.waiters.splice(0)) waiter.resolve();
      }
    });

    sock.ev.on('creds.update', saveCreds);

    sock.ev.on('messages.upsert', async ({ messages }) => {
      if (closed || this.session !== session || this.sock !== sock) return;
      for (const msg of messages) {
        try {
          if (!msg.message) continue;
          // Unwrap container types (viewOnceMessageV2, ephemeralMessage,
          // editedMessage, etc.) so that conversation, extendedTextMessage,
          // imageMessage, etc. are accessible at the top level.
          const normalized = normalizeMessageContent(msg.message);
          if (!normalized) continue;
          const rawJid = msg.key.remoteJid;
          if (!rawJid || rawJid === 'status@broadcast') continue;

          // Translate LID JID to phone JID if applicable
          const chatJid = await this.translateJid(rawJid);

          const timestamp = new Date(
            Number(msg.messageTimestamp) * 1000,
          ).toISOString();

          // Always notify about chat metadata for group discovery
          const isGroup = chatJid.endsWith('@g.us');
          this.opts.onChatMetadata(
            chatJid,
            timestamp,
            undefined,
            'whatsapp',
            isGroup,
          );

          // Only deliver full message for registered groups
          const groups = this.opts.registeredGroups();
          if (groups[chatJid]) {
            let content =
              normalized.conversation ||
              normalized.extendedTextMessage?.text ||
              normalized.imageMessage?.caption ||
              normalized.videoMessage?.caption ||
              '';

            // Image attachment handling
            if (isImageMessage(msg)) {
              try {
                const buffer = await downloadMediaMessage(msg, 'buffer', {});
                const groupDir = path.join(GROUPS_DIR, groups[chatJid].folder);
                const caption = normalized?.imageMessage?.caption ?? '';
                const result = await processImage(
                  buffer as Buffer,
                  groupDir,
                  caption,
                );
                if (result) {
                  content = result.content;
                }
              } catch (err) {
                logger.warn({ err, jid: chatJid }, 'Image - download failed');
              }
            }

            // PDF attachment handling
            if (normalized?.documentMessage?.mimetype === 'application/pdf') {
              try {
                const buffer = await downloadMediaMessage(msg, 'buffer', {});
                const groupDir = path.join(GROUPS_DIR, groups[chatJid].folder);
                const attachDir = path.join(groupDir, 'attachments');
                fs.mkdirSync(attachDir, { recursive: true });
                const filename = path.basename(
                  normalized.documentMessage.fileName ||
                    `doc-${Date.now()}.pdf`,
                );
                const filePath = path.join(attachDir, filename);
                fs.writeFileSync(filePath, buffer as Buffer);
                const sizeKB = Math.round((buffer as Buffer).length / 1024);
                const pdfRef = `[PDF: attachments/${filename} (${sizeKB}KB)]\nUse: pdf-reader extract attachments/${filename}`;
                const caption = normalized.documentMessage.caption || '';
                content = caption ? `${caption}\n\n${pdfRef}` : pdfRef;
                logger.info(
                  { jid: chatJid, filename },
                  'Downloaded PDF attachment',
                );
              } catch (err) {
                logger.warn(
                  { err, jid: chatJid },
                  'Failed to download PDF attachment',
                );
              }
            }

            // Skip protocol messages with no text content (encryption keys, read receipts, etc.)
            // but allow voice messages through for transcription
            if (!content && !isVoiceMessage(msg)) continue;

            const sender = msg.key.participant || msg.key.remoteJid || '';
            const senderName = msg.pushName || sender.split('@')[0];

            const fromMe = msg.key.fromMe || false;
            // Detect bot messages: with own number, fromMe is reliable
            // since only the bot sends from that number.
            // With shared number, bot messages carry the assistant name prefix
            // (even in DMs/self-chat) so we check for that.
            const isBotMessage = ASSISTANT_HAS_OWN_NUMBER
              ? fromMe
              : content.startsWith(`${ASSISTANT_NAME}:`);

            // Transcribe voice messages before storing
            let finalContent = content;
            if (isVoiceMessage(msg)) {
              try {
                const transcript = await transcribeAudioMessage(msg, this.sock);
                if (transcript) {
                  finalContent = `[Voice: ${transcript}]`;
                  logger.info(
                    { chatJid, length: transcript.length },
                    'Transcribed voice message',
                  );
                } else {
                  finalContent = '[Voice Message - transcription unavailable]';
                }
              } catch (err) {
                logger.error({ err }, 'Voice transcription error');
                finalContent = '[Voice Message - transcription failed]';
              }
            }

            this.opts.onMessage(chatJid, {
              id: msg.key.id || '',
              chat_jid: chatJid,
              sender,
              sender_name: senderName,
              content: finalContent,
              timestamp,
              is_from_me: fromMe,
              is_bot_message: isBotMessage,
            });
          }
        } catch (err) {
          logger.error({ err, msgId: msg.key?.id }, 'Error processing message');
        }
      }
    });
  }

  async sendMessage(jid: string, text: string): Promise<void> {
    // Prefix bot messages with assistant name so users know who's speaking.
    // On a shared number, prefix is also needed in DMs (including self-chat)
    // to distinguish bot output from user messages.
    // Skip only when the assistant has its own dedicated phone number.
    const prefixed = ASSISTANT_HAS_OWN_NUMBER
      ? text
      : `${ASSISTANT_NAME}: ${text}`;

    // A resolved call means the channel accepted the message, including offline.
    this.replaceOutgoingQueue([...this.outgoingQueue, { jid, text: prefixed }]);
    if (!this.sendRetry) await this.flushOutgoingQueue();
  }

  isConnected(): boolean {
    return this.connected;
  }

  ownsJid(jid: string): boolean {
    return jid.endsWith('@g.us') || jid.endsWith('@s.whatsapp.net');
  }

  async disconnect(): Promise<void> {
    this.clearSendRetry();
    const session = this.session;
    if (!session) return;
    // Invalidate callbacks before end() emits its own close event.
    this.session = undefined;
    this.connected = false;
    clearTimeout(session.retry);
    clearInterval(session.groupSync);
    for (const waiter of session.waiters.splice(0)) {
      waiter.reject(new Error('WhatsApp connection cancelled'));
    }
    this.sock?.end(undefined);
  }

  async setTyping(jid: string, isTyping: boolean): Promise<void> {
    try {
      const status = isTyping ? 'composing' : 'paused';
      logger.debug({ jid, status }, 'Sending presence update');
      await this.sock.sendPresenceUpdate(status, jid);
    } catch (err) {
      logger.debug({ jid, err }, 'Failed to update typing status');
    }
  }

  /**
   * Sync group metadata from WhatsApp.
   * Fetches all participating groups and stores their names in the database.
   * Called on startup, daily, and on-demand via IPC.
   */
  async syncGroupMetadata(force = false): Promise<void> {
    if (!force) {
      const lastSync = getLastGroupSync();
      if (lastSync) {
        const lastSyncTime = new Date(lastSync).getTime();
        if (Date.now() - lastSyncTime < GROUP_SYNC_INTERVAL_MS) {
          logger.debug({ lastSync }, 'Skipping group sync - synced recently');
          return;
        }
      }
    }

    try {
      logger.info('Syncing group metadata from WhatsApp...');
      const groups = await this.sock.groupFetchAllParticipating();

      let count = 0;
      for (const [jid, metadata] of Object.entries(groups)) {
        if (metadata.subject) {
          updateChatName(jid, metadata.subject);
          count++;
        }
      }

      setLastGroupSync();
      logger.info({ count }, 'Group metadata synced');
    } catch (err) {
      logger.error({ err }, 'Failed to sync group metadata');
    }
  }

  private scheduleReconnect(session: ConnectionSession, attempt: number): void {
    const delayMs = Math.min(5000 * Math.pow(2, attempt - 1), 300000);
    logger.info({ attempt, delayMs }, 'Reconnecting...');
    session.retry = setTimeout(() => {
      if (this.session !== session) return;
      this.connectInternal(session).catch((err) => {
        if (this.session !== session) return;
        logger.error({ err, attempt }, 'Reconnection attempt failed');
        this.scheduleReconnect(session, attempt + 1);
      });
    }, delayMs);
  }

  private async translateJid(jid: string): Promise<string> {
    if (!jid.endsWith('@lid')) return jid;
    const lidUser = jid.split('@')[0].split(':')[0];

    // Check local cache first
    const cached = this.lidToPhoneMap[lidUser];
    if (cached) {
      logger.debug(
        { lidJid: jid, phoneJid: cached },
        'Translated LID to phone JID (cached)',
      );
      return cached;
    }

    // Query Baileys' signal repository for the mapping
    try {
      const pn = await this.sock.signalRepository?.lidMapping?.getPNForLID(jid);
      if (pn) {
        const phoneJid = `${pn.split('@')[0].split(':')[0]}@s.whatsapp.net`;
        this.lidToPhoneMap[lidUser] = phoneJid;
        logger.info(
          { lidJid: jid, phoneJid },
          'Translated LID to phone JID (signalRepository)',
        );
        return phoneJid;
      }
    } catch (err) {
      logger.debug({ err, jid }, 'Failed to resolve LID via signalRepository');
    }

    return jid;
  }

  private clearSendRetry(): void {
    clearTimeout(this.sendRetry);
    this.sendRetry = undefined;
  }

  private restoreOutgoingQueue(): void {
    const account = this.sock.user?.id.split(/[:@]/)[0];
    if (!account) return;
    const key = `whatsapp_outbox:${account}`;
    if (this.outboxKey === key) return;

    // Before the first connection, messages have no account key yet.
    const pending = this.outboxKey ? [] : this.outgoingQueue;
    const stored = JSON.parse(getRouterState(key) ?? '[]');
    const queue = [...stored, ...pending];
    if (pending.length) setRouterState(key, JSON.stringify(queue));
    this.clearSendRetry();
    this.sentHead = undefined;
    this.retryDelayMs = 5000;
    this.outboxKey = key;
    this.outgoingQueue = queue;
  }

  private replaceOutgoingQueue(queue: typeof this.outgoingQueue): void {
    if (this.outboxKey) setRouterState(this.outboxKey, JSON.stringify(queue));
    this.outgoingQueue = queue;
  }

  private async flushOutgoingQueue(): Promise<void> {
    if (!this.connected || this.flushing || !this.outgoingQueue.length) return;
    this.clearSendRetry();
    this.flushing = true;
    try {
      while (this.connected && this.outgoingQueue.length) {
        const item = this.outgoingQueue[0];
        // If the database write fails after delivery, retry just the write.
        if (this.sentHead !== item) {
          await this.sock.sendMessage(item.jid, { text: item.text });
          this.sentHead = item;
        }
        // Another account may have connected while the send was in flight.
        if (this.outgoingQueue[0] === item) {
          this.replaceOutgoingQueue(this.outgoingQueue.slice(1));
        }
        this.sentHead = undefined;
        this.retryDelayMs = 5000;
        logger.info(
          { jid: item.jid, length: item.text.length },
          'Message sent',
        );
      }
    } catch (err) {
      logger.warn(
        { err, queueSize: this.outgoingQueue.length },
        'WhatsApp outbox flush failed, keeping pending messages',
      );
      if (this.connected) {
        this.sendRetry = setTimeout(() => {
          void this.flushOutgoingQueue();
        }, this.retryDelayMs);
        this.sendRetry.unref();
        this.retryDelayMs = Math.min(60000, this.retryDelayMs * 2);
      }
    } finally {
      this.flushing = false;
    }
  }
}

registerChannel('whatsapp', (opts: ChannelOpts) => {
  const authDir = path.join(STORE_DIR, 'auth');
  if (!fs.existsSync(path.join(authDir, 'creds.json'))) {
    logger.warn(
      'WhatsApp: credentials not found. Run /add-whatsapp to authenticate.',
    );
    return null;
  }
  return new WhatsAppChannel(opts);
});
