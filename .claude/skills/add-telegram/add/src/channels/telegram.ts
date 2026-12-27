import { Bot, type Context } from 'grammy';

import { ASSISTANT_NAME, TRIGGER_PATTERN } from '../config.js';
import { readEnvFile } from '../env.js';
import { logger } from '../logger.js';
import type { Channel } from '../types.js';
import { registerChannel, type ChannelOpts } from './registry.js';

export type TelegramChannelOpts = ChannelOpts;
const MAX_LENGTH = 4096;

export class TelegramChannel implements Channel {
  readonly name = 'telegram';
  private bot?: Bot;

  constructor(
    private readonly botToken: string,
    private readonly opts: TelegramChannelOpts,
  ) {}

  private receive(ctx: Context, content: string, media = false): void {
    const { message, chat, from } = ctx;
    if (!message || !chat) return;
    const jid = `tg:${chat.id}`;
    const registered = this.opts.registeredGroups()[jid];
    if (media && !registered) return;

    const sender = from?.id?.toString() || '';
    const name = from?.first_name || from?.username || sender || 'Unknown';
    const timestamp = new Date(message.date * 1000).toISOString();
    const group = chat.type === 'group' || chat.type === 'supergroup';
    const title = chat.type === 'private' ? name : chat.title || jid;
    this.opts.onChatMetadata(
      jid,
      timestamp,
      media ? undefined : title,
      this.name,
      group,
    );
    if (!registered) return;
    if (media && 'caption' in message && message.caption)
      content += ` ${message.caption}`;

    this.opts.onMessage(jid, {
      id: String(message.message_id),
      chat_jid: jid,
      sender,
      sender_name: name,
      content,
      timestamp,
      is_from_me: false,
    });
  }

  async connect(): Promise<void> {
    const bot = new Bot(this.botToken);
    this.bot = bot;
    bot.command('chatid', async (ctx) => {
      const { chat } = ctx;
      const name =
        chat.type === 'private'
          ? ctx.from?.first_name || 'Private'
          : chat.title || 'Unknown';
      await ctx.reply(
        `Chat ID: \`tg:${chat.id}\`\nName: ${name}\nType: ${chat.type}`,
        { parse_mode: 'Markdown' },
      );
    });
    bot.command('ping', async (ctx) => {
      await ctx.reply(`${ASSISTANT_NAME} is online.`);
    });

    bot.on('message:text', (ctx) => {
      const { text, entities } = ctx.message;
      if (text.startsWith('/')) return;
      const username = ctx.me?.username?.toLowerCase();
      const mentioned =
        username &&
        entities?.some(
          ({ type, offset, length }) =>
            type === 'mention' &&
            text.slice(offset, offset + length).toLowerCase() ===
              `@${username}`,
        );
      const trigger = mentioned && !TRIGGER_PATTERN.test(text);
      this.receive(ctx, trigger ? `@${ASSISTANT_NAME} ${text}` : text);
    });
    for (const [event, placeholder] of [
      ['message:photo', '[Photo]'],
      ['message:video', '[Video]'],
      ['message:voice', '[Voice message]'],
      ['message:audio', '[Audio]'],
      ['message:location', '[Location]'],
      ['message:contact', '[Contact]'],
    ] as const) {
      bot.on(event, (ctx) => this.receive(ctx, placeholder, true));
    }
    bot.on('message:document', (ctx) =>
      this.receive(
        ctx,
        `[Document: ${ctx.message.document?.file_name || 'file'}]`,
        true,
      ),
    );
    bot.on('message:sticker', (ctx) =>
      this.receive(ctx, `[Sticker ${ctx.message.sticker?.emoji || ''}]`, true),
    );
    bot.catch((err) =>
      logger.error({ err: err.message }, 'Telegram bot error'),
    );

    // start() runs until polling stops. The host needs only the startup signal.
    return new Promise<void>((resolve, reject) => {
      const polling = bot.start({
        onStart: ({ username, id }) => {
          logger.info({ username, id }, 'Telegram bot connected');
          resolve();
        },
      });
      Promise.resolve(polling).catch((error) => {
        if (this.bot === bot) this.bot = undefined;
        logger.error({ error }, 'Telegram polling stopped');
        reject(error);
      });
    });
  }

  async sendMessage(jid: string, text: string): Promise<void> {
    if (!this.bot) return;
    const chat = jid.replace(/^tg:/, '');
    try {
      let offset = 0;
      do {
        await this.bot.api.sendMessage(
          chat,
          text.slice(offset, offset + MAX_LENGTH),
        );
        offset += MAX_LENGTH;
      } while (offset < text.length);
      logger.info({ jid, length: text.length }, 'Telegram message sent');
    } catch (err) {
      logger.error({ jid, err }, 'Failed to send Telegram message');
    }
  }

  isConnected(): boolean {
    return !!this.bot;
  }
  ownsJid(jid: string): boolean {
    return jid.startsWith('tg:');
  }

  async disconnect(): Promise<void> {
    const bot = this.bot;
    this.bot = undefined;
    await bot?.stop();
  }

  async setTyping(jid: string, isTyping: boolean): Promise<void> {
    if (!this.bot || !isTyping) return;
    try {
      await this.bot.api.sendChatAction(jid.replace(/^tg:/, ''), 'typing');
    } catch (err) {
      logger.debug({ jid, err }, 'Failed to send Telegram typing indicator');
    }
  }
}

registerChannel('telegram', (opts) => {
  const token =
    process.env.TELEGRAM_BOT_TOKEN ||
    readEnvFile(['TELEGRAM_BOT_TOKEN']).TELEGRAM_BOT_TOKEN;
  if (token) return new TelegramChannel(token, opts);
  logger.warn('Telegram: TELEGRAM_BOT_TOKEN not set');
  return null;
});
