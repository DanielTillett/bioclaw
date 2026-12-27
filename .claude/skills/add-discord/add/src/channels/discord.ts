import { Client, Events, GatewayIntentBits, type Message } from 'discord.js';

import { ASSISTANT_NAME, TRIGGER_PATTERN } from '../config.js';
import { readEnvFile } from '../env.js';
import { logger } from '../logger.js';
import type { Channel } from '../types.js';
import { registerChannel, type ChannelOpts } from './registry.js';

export type DiscordChannelOpts = ChannelOpts;
const MAX_LENGTH = 2000;

function displayName({ member, author }: Message): string {
  return member?.displayName || author.displayName || author.username;
}

async function messageText(message: Message, botId?: string): Promise<string> {
  let text = message.content;
  if (botId) {
    const mention = new RegExp(`<@!?${botId}>`, 'g');
    if (message.mentions.users.has(botId) || mention.test(text)) {
      text = text.replace(mention, '').trim();
      if (!TRIGGER_PATTERN.test(text)) text = `@${ASSISTANT_NAME} ${text}`;
    }
  }

  const parts = text ? [text] : [];
  for (const attachment of message.attachments.values()) {
    const kind = attachment.contentType?.split('/')[0];
    const label =
      kind === 'image' || kind === 'video' || kind === 'audio' ? kind : 'file';
    parts.push(
      `[${label[0].toUpperCase() + label.slice(1)}: ${attachment.name || label}]`,
    );
  }
  const content = parts.join('\n');
  const reply = message.reference?.messageId;
  if (!reply) return content;
  try {
    const original = await message.channel.messages.fetch(reply);
    return `[Reply to ${displayName(original)}] ${content}`;
  } catch {
    // Discord may have removed the referenced message.
    return content;
  }
}

export class DiscordChannel implements Channel {
  readonly name = 'discord';
  private client?: Client;

  constructor(
    private readonly botToken: string,
    private readonly opts: DiscordChannelOpts,
  ) {}

  async connect(): Promise<void> {
    const client = new Client({
      intents: [
        GatewayIntentBits.Guilds,
        GatewayIntentBits.GuildMessages,
        GatewayIntentBits.MessageContent,
        GatewayIntentBits.DirectMessages,
      ],
    });
    this.client = client;
    client.on(Events.Error, (err) =>
      logger.error({ err: err.message }, 'Discord client error'),
    );
    client.on(Events.MessageCreate, async (message) => {
      if (message.author.bot) return;
      const jid = `dc:${message.channelId}`;
      const timestamp = message.createdAt.toISOString();
      const sender = displayName(message);
      const chat =
        message.guild && 'name' in message.channel
          ? `${message.guild.name} #${message.channel.name}`
          : sender;
      this.opts.onChatMetadata(
        jid,
        timestamp,
        chat,
        this.name,
        !!message.guild,
      );
      if (!this.opts.registeredGroups()[jid]) return;

      this.opts.onMessage(jid, {
        id: message.id,
        chat_jid: jid,
        sender: message.author.id,
        sender_name: sender,
        content: await messageText(message, client.user?.id),
        timestamp,
        is_from_me: false,
      });
    });

    const ready = new Promise<void>((resolve) => {
      client.once(Events.ClientReady, ({ user }) => {
        logger.info(
          { username: user.tag, id: user.id },
          'Discord bot connected',
        );
        resolve();
      });
    });
    try {
      await client.login(this.botToken);
      await ready;
    } catch (error) {
      await this.disconnect();
      throw error;
    }
  }

  async sendMessage(jid: string, text: string): Promise<void> {
    if (!this.client) return;
    try {
      const channel = await this.client.channels.fetch(jid.replace(/^dc:/, ''));
      if (!channel || !('send' in channel)) {
        logger.warn({ jid }, 'Discord channel not found or not text-based');
        return;
      }
      let offset = 0;
      do {
        await channel.send(text.slice(offset, offset + MAX_LENGTH));
        offset += MAX_LENGTH;
      } while (offset < text.length);
      logger.info({ jid, length: text.length }, 'Discord message sent');
    } catch (err) {
      logger.error({ jid, err }, 'Failed to send Discord message');
    }
  }

  isConnected(): boolean {
    return this.client?.isReady() ?? false;
  }
  ownsJid(jid: string): boolean {
    return jid.startsWith('dc:');
  }

  async disconnect(): Promise<void> {
    const client = this.client;
    this.client = undefined;
    await client?.destroy();
  }

  async setTyping(jid: string, isTyping: boolean): Promise<void> {
    if (!this.client || !isTyping) return;
    try {
      const channel = await this.client.channels.fetch(jid.replace(/^dc:/, ''));
      if (channel && 'sendTyping' in channel) await channel.sendTyping();
    } catch (err) {
      logger.debug({ jid, err }, 'Failed to send Discord typing indicator');
    }
  }
}

registerChannel('discord', (opts) => {
  const token =
    process.env.DISCORD_BOT_TOKEN ||
    readEnvFile(['DISCORD_BOT_TOKEN']).DISCORD_BOT_TOKEN;
  if (token) return new DiscordChannel(token, opts);
  logger.warn('Discord: DISCORD_BOT_TOKEN not set');
  return null;
});
