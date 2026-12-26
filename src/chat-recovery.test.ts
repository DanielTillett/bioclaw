import fs from 'fs';
import os from 'os';
import path from 'path';
import { expect, it } from 'vitest';
import { hasChatInput, recoverChatInput } from './chat-recovery.js';

it('retries stranded chat once and leaves new messages to cursor rollback', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'chat-'));
  const send = (text: string) =>
    fs.writeFileSync(
      path.join(dir, text + '.json'),
      JSON.stringify({ type: 'message', text }),
    );
  try {
    send('first');
    const run = recoverChatInput(dir);
    expect(run.messages).toEqual(['first']);
    send('second');
    run.rollback();
    expect(hasChatInput(dir)).toBe(true);
    const retry = recoverChatInput(dir);
    expect(retry.messages).toEqual(['first']);
    retry.accept();
    expect(hasChatInput(dir)).toBe(false);
  } finally {
    fs.rmSync(dir, { recursive: true });
  }
});

it('sets broken records aside without blocking later messages', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'chat-'));
  try {
    fs.writeFileSync(path.join(dir, '1.json'), '{');
    fs.writeFileSync(path.join(dir, '2.json'), 'null');
    fs.writeFileSync(
      path.join(dir, '3.json'),
      JSON.stringify({ type: 'message', text: 'valid' }),
    );
    const batch = recoverChatInput(dir);
    expect(batch.messages).toEqual(['valid']);
    batch.accept();
    expect(hasChatInput(dir)).toBe(false);
    expect(fs.readdirSync(path.join(dir, 'recovery'))).toHaveLength(2);
  } finally {
    fs.rmSync(dir, { recursive: true });
  }
});
