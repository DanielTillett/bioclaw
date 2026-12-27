import { formatLocalTime } from './timezone.js';
import type { Channel, NewMessage } from './types.js';

const entities: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
};

export function escapeXml(text: string): string {
  return (text || '').replace(/[&<>"]/g, (char) => entities[char]);
}

export function formatMessages(
  messages: NewMessage[],
  timezone: string,
): string {
  const body = messages.map(({ sender_name, timestamp, content }) => {
    const sender = escapeXml(sender_name);
    const time = escapeXml(formatLocalTime(timestamp, timezone));
    return `<message sender="${sender}" time="${time}">${escapeXml(content)}</message>`;
  });
  return [
    `<context timezone="${escapeXml(timezone)}" />`,
    '<messages>',
    body.join('\n'),
    '</messages>',
  ].join('\n');
}

export function stripInternalTags(text: string): string {
  return text.replace(/<internal>.*?<\/internal>/gs, '').trim();
}

export function formatOutbound(rawText: string): string {
  return stripInternalTags(rawText);
}

export function findChannel(
  channels: Channel[],
  jid: string,
): Channel | undefined {
  return channels.find((channel) => channel.ownsJid(jid));
}
