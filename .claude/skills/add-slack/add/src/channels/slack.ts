import { App, LogLevel } from '@slack/bolt';

import { ASSISTANT_NAME, TRIGGER_PATTERN } from '../config.js';
import { updateChatName } from '../db.js';
import { readEnvFile } from '../env.js';
import { logger } from '../logger.js';
import type { Channel } from '../types.js';
import { registerChannel, type ChannelOpts } from './registry.js';

export type SlackChannelOpts = ChannelOpts;
const MAX_MESSAGE_LENGTH = 4000;

function credentials() {
  const { SLACK_BOT_TOKEN: token, SLACK_APP_TOKEN: appToken } = readEnvFile([
    'SLACK_BOT_TOKEN',
    'SLACK_APP_TOKEN',
  ]);
  return token && appToken ? { token, appToken } : null;
}

export class SlackChannel implements Channel {
  readonly name = 'slack';
  private readonly app: App;
  private readonly userNameCache = new Map<string, string>();
  private readonly pending: Array<{ channel: string; text: string }> = [];
  private botUserId?: string;
  private connected = false;

  constructor(opts: SlackChannelOpts, tokens = credentials()) {
    if (!tokens)
      throw new Error(
        'SLACK_BOT_TOKEN and SLACK_APP_TOKEN must be set in .env',
      );
    this.app = new App({
      ...tokens,
      socketMode: true,
      logLevel: LogLevel.ERROR,
    });
    this.app.event('message', async ({ event }) => {
      if (event.subtype && event.subtype !== 'bot_message') return;
      if (!event.text) return;

      // A thread shares its parent channel's registration and reply destination.
      const jid = `slack:${event.channel}`;
      const timestamp = new Date(parseFloat(event.ts) * 1000).toISOString();
      opts.onChatMetadata(
        jid,
        timestamp,
        undefined,
        this.name,
        event.channel_type !== 'im',
      );
      if (!opts.registeredGroups()[jid]) return;
      const user = 'user' in event ? event.user : undefined;
      const bot = 'bot_id' in event ? event.bot_id : undefined;
      const automated = !!bot || (!!user && user === this.botUserId);
      const mentioned =
        !automated &&
        this.botUserId &&
        event.text.includes(`<@${this.botUserId}>`);
      const content =
        mentioned && !TRIGGER_PATTERN.test(event.text)
          ? `@${ASSISTANT_NAME} ${event.text}`
          : event.text;
      opts.onMessage(jid, {
        id: event.ts,
        chat_jid: jid,
        sender: user || bot || '',
        sender_name: automated
          ? ASSISTANT_NAME
          : await this.resolveUserName(user),
        content,
        timestamp,
        is_from_me: automated,
        is_bot_message: automated,
      });
    });
  }

  async connect(): Promise<void> {
    await this.app.start();
    try {
      this.botUserId = (await this.app.client.auth.test()).user_id;
      logger.info({ botUserId: this.botUserId }, 'Connected to Slack');
    } catch (err) {
      logger.warn({ err }, 'Connected to Slack but failed to get bot user ID');
    }
    this.connected = true;
    for (const { channel, text } of this.pending.splice(0)) {
      await this.sendMessage(channel, text);
    }
    await this.syncChannelMetadata();
  }

  async sendMessage(jid: string, text: string): Promise<void> {
    const channel = jid.replace(/^slack:/, '');
    if (!this.connected) {
      this.pending.push({ channel, text });
      return;
    }

    // Retry only the undelivered suffix on reconnect. A failed destination
    // must not prevent delivery to other channels.
    let offset = 0;
    try {
      do {
        await this.app.client.chat.postMessage({
          channel,
          text: text.slice(offset, offset + MAX_MESSAGE_LENGTH),
        });
        offset += MAX_MESSAGE_LENGTH;
      } while (offset < text.length);
    } catch (err) {
      this.pending.push({ channel, text: text.slice(offset) });
      logger.warn(
        { channel, err, queueSize: this.pending.length },
        'Failed to send Slack message, queued',
      );
    }
  }

  isConnected(): boolean {
    return this.connected;
  }
  ownsJid(jid: string): boolean {
    return jid.startsWith('slack:');
  }

  async disconnect(): Promise<void> {
    this.connected = false;
    await this.app.stop();
  }

  // Slack bots have no typing indicator.
  async setTyping(_jid: string, _isTyping: boolean): Promise<void> {}

  async syncChannelMetadata(): Promise<void> {
    let cursor: string | undefined;
    let count = 0;
    try {
      do {
        const page = await this.app.client.conversations.list({
          types: 'public_channel,private_channel',
          exclude_archived: true,
          limit: 200,
          cursor,
        });
        for (const { id, name, is_member } of page.channels ?? []) {
          if (!id || !name || !is_member) continue;
          updateChatName(`slack:${id}`, name);
          count++;
        }
        cursor = page.response_metadata?.next_cursor || undefined;
      } while (cursor);
      logger.info({ count }, 'Slack channel metadata synced');
    } catch (err) {
      logger.error({ err }, 'Failed to sync Slack channel metadata');
    }
  }

  private async resolveUserName(user?: string): Promise<string> {
    if (!user) return 'unknown';
    const cached = this.userNameCache.get(user);
    if (cached) return cached;
    try {
      const profile = (await this.app.client.users.info({ user })).user;
      const name = profile?.real_name || profile?.name;
      if (name) this.userNameCache.set(user, name);
      return name || user;
    } catch (err) {
      logger.debug({ user, err }, 'Failed to resolve Slack user name');
      return user;
    }
  }
}

registerChannel('slack', (opts) => {
  const tokens = credentials();
  if (tokens) return new SlackChannel(opts, tokens);
  logger.warn('Slack: SLACK_BOT_TOKEN or SLACK_APP_TOKEN not set');
  return null;
});
