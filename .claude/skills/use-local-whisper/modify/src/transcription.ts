import { execFile } from 'child_process';
import fs from 'fs';
import os from 'os';
import path from 'path';
import { promisify } from 'util';

import {
  downloadMediaMessage,
  type WAMessage,
  type WASocket,
} from '@whiskeysockets/baileys';

import { logger } from './logger.js';

const execFileAsync = promisify(execFile);
const WHISPER_BIN = process.env.WHISPER_BIN || 'whisper-cli';
const WHISPER_MODEL =
  process.env.WHISPER_MODEL || path.resolve('data/models/ggml-base.bin');
const unavailable = '[Voice Message - transcription unavailable]';

export function isVoiceMessage(msg: WAMessage): boolean {
  return msg.message?.audioMessage?.ptt === true;
}

async function transcribeWithWhisperCpp(audio: Buffer): Promise<string> {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'bioclaw-voice-'));
  const input = path.join(dir, 'voice.ogg');
  const output = path.join(dir, 'voice.wav');
  try {
    fs.writeFileSync(input, audio);
    await execFileAsync(
      'ffmpeg',
      ['-i', input, '-ar', '16000', '-ac', '1', '-f', 'wav', output],
      { timeout: 30_000 },
    );
    const { stdout } = await execFileAsync(
      WHISPER_BIN,
      ['-m', WHISPER_MODEL, '-f', output, '--no-timestamps', '-nt'],
      { timeout: 60_000 },
    );
    return stdout.trim() || unavailable;
  } finally {
    for (const file of [input, output]) {
      try {
        fs.unlinkSync(file);
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code !== 'ENOENT') {
          logger.warn('Could not remove temporary voice file');
        }
      }
    }
    try {
      fs.rmdirSync(dir);
    } catch {
      logger.warn('Could not remove temporary voice directory');
    }
  }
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
      { logger, reuploadRequest: sock.updateMediaMessage },
    );
    if (!audio?.length) return unavailable;
    return await transcribeWithWhisperCpp(audio);
  } catch {
    logger.error('Voice message download or whisper.cpp transcription failed');
    return unavailable;
  }
}
