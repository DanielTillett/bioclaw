import {
  downloadMediaMessage,
  type WAMessage,
  type WASocket,
} from '@whiskeysockets/baileys';

import { readEnvFile } from './env.js';
import { logger } from './logger.js';

const unavailable = '[Voice Message - transcription unavailable]';

export function isVoiceMessage(msg: WAMessage): boolean {
  return msg.message?.audioMessage?.ptt === true;
}

export async function transcribeAudioMessage(
  msg: WAMessage,
  sock: WASocket,
): Promise<string | null> {
  try {
    const audio = await downloadMediaMessage(
      msg,
      'buffer',
      {},
      {
        logger,
        reuploadRequest: sock.updateMediaMessage,
      },
    );
    if (!audio?.length) return unavailable;

    const { OPENAI_API_KEY: apiKey } = readEnvFile(['OPENAI_API_KEY']);
    if (!apiKey) {
      logger.warn('OPENAI_API_KEY not set in .env');
      return unavailable;
    }

    const { default: OpenAI, toFile } = await import('openai');
    const client = new OpenAI({ apiKey });
    const file = await toFile(audio, 'voice.ogg', { type: 'audio/ogg' });
    const text = await client.audio.transcriptions.create({
      model: 'whisper-1',
      response_format: 'text',
      file,
    });
    return text ? text.trim() : unavailable;
  } catch {
    // Provider errors can contain request data.
    logger.error('Voice message download or transcription failed');
    return unavailable;
  }
}
