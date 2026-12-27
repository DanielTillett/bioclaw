import { spawn } from 'child_process';
import fs from 'fs';
import { createRequire } from 'module';
import path from 'path';
import { setTimeout as sleep } from 'timers/promises';

import { STORE_DIR } from '../src/config.js';
import { logger } from '../src/logger.js';
import { options } from './options.js';
import { isHeadless, openBrowser } from './platform.js';
import { emitStatus } from './status.js';

const htmlFile = path.join(STORE_DIR, 'qr-auth.html');
const qrFile = path.join(STORE_DIR, 'qr-data.txt');
const statusFile = path.join(STORE_DIR, 'auth-status.txt');
const codeFile = path.join(STORE_DIR, 'pairing-code.txt');

function read(file: string): string {
  try {
    return fs.readFileSync(file, 'utf8');
  } catch {
    return '';
  }
}

function linkedNumber(): string | undefined {
  try {
    const creds = JSON.parse(read(path.join(STORE_DIR, 'auth', 'creds.json')));
    return creds.me?.id?.split(/[:@]/)[0];
  } catch {
    return undefined;
  }
}

function page(content: string, refresh = false): void {
  const html = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>NanoClaw - WhatsApp</title>
${refresh ? '<meta http-equiv="refresh" content="3">' : ''}
<style>
  body { display:grid; place-items:center; min-height:100vh; margin:0; background:#f5f5f5; font:16px system-ui; }
  main { text-align:center; padding:2rem; background:white; border-radius:1rem; }
  svg { width:280px; height:280px; }
</style></head><body><main>${content}</main></body></html>`;
  fs.writeFileSync(htmlFile, html, { mode: 0o600 });
}

async function showQr(data: string): Promise<void> {
  const qr = createRequire(import.meta.url)('qrcode');
  const svg = await qr.toString(data, { type: 'svg' });
  page(
    `<h2>Scan with WhatsApp</h2>
    <p>Settings → Linked Devices → Link a Device</p>
    ${svg}
    <p id="timer"></p>
    <script>
      const remaining = Math.ceil((${Date.now() + 60_000} - Date.now()) / 1000);
      const timer = document.getElementById('timer');
      timer.textContent = remaining > 0 ? 'Expires in ' + remaining + 's' : 'Waiting for a new QR code';
      if (remaining <= 10) timer.style.color = '#b12323';
    </script>`,
    true,
  );
}

export async function run(args: string[]): Promise<void> {
  const { values } = options(args, '--method', '--phone');
  const method = values.get('--method');
  const phone = values.get('--phone');
  const extra: Record<string, string> = {};
  function report(
    auth: string,
    status: string,
    fields: Record<string, string> = {},
  ): void {
    emitStatus('AUTH_WHATSAPP', {
      AUTH_METHOD: method || 'unknown',
      AUTH_STATUS: auth,
      ...fields,
      ...extra,
      STATUS: status,
      LOG: 'logs/setup.log',
    });
  }
  function fail(reason: string, code: number): void {
    report('failed', 'failed', { ERROR: reason });
    process.exitCode = code;
  }

  if (!method) return fail('missing_method_flag', 4);
  if (method === 'qr-terminal')
    return report('manual', 'manual', { PROJECT_PATH: process.cwd() });
  if (method !== 'qr-browser' && method !== 'pairing-code')
    return fail('unknown_method', 4);
  const pairing = method === 'pairing-code';
  if (pairing && !phone) return fail('missing_phone_number', 4);

  // Keep linked devices intact. Only discard temporary output from previous attempts.
  for (const file of [qrFile, statusFile, codeFile, htmlFile])
    fs.rmSync(file, { force: true });
  const child = spawn(
    process.execPath,
    [
      '--import',
      'tsx',
      'src/whatsapp-auth.ts',
      ...(pairing && phone ? ['--pairing-code', '--phone', phone] : []),
    ],
    { stdio: 'ignore' },
  );
  let failedToStart = false;
  child.once('error', () => {
    failedToStart = true;
  });
  const stop = () => {
    if (child.exitCode === null) child.kill();
  };
  process.once('exit', stop);

  let lastQr = '';
  let ready = false;
  let deadline = Date.now() + 15_000;
  try {
    while (Date.now() < deadline) {
      const status = read(statusFile);
      if (status === 'authenticated' || status === 'already_authenticated') {
        if (lastQr)
          page('<h2>Connected to WhatsApp</h2><p>You can close this tab.</p>');
        const number = linkedNumber();
        if (number) extra.PHONE_NUMBER = number;
        return report(status, 'success');
      }
      if (status.startsWith('failed:')) return fail(status.slice(7), 1);
      if (
        failedToStart ||
        child.exitCode !== null ||
        child.signalCode !== null
      ) {
        return fail('auth_process_failed', 1);
      }

      if (pairing && !ready && status.startsWith('pairing_code:')) {
        extra.PAIRING_CODE = status.slice('pairing_code:'.length);
        fs.writeFileSync(codeFile, extra.PAIRING_CODE, { mode: 0o600 });
        report('pairing_code_ready', 'waiting');
      }
      if (!pairing) {
        const qr = read(qrFile);
        if (qr && qr !== lastQr) {
          await showQr(qr);
          if (!lastQr && !isHeadless() && !openBrowser(htmlFile)) {
            logger.warn({ htmlFile }, 'Open the WhatsApp QR page manually');
          }
          lastQr = qr;
        }
      }
      if (!ready && (lastQr || extra.PAIRING_CODE)) {
        ready = true;
        deadline = Date.now() + 120_000;
      }
      await sleep(500);
    }
    return fail(
      ready ? 'timeout' : pairing ? 'pairing_code_timeout' : 'qr_timeout',
      3,
    );
  } finally {
    process.off('exit', stop);
    stop();
  }
}
