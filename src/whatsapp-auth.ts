import fs from 'fs';
import { createInterface } from 'readline/promises';
import { parseArgs } from 'util';

import makeWASocket, {
  Browsers,
  DisconnectReason,
  fetchLatestWaWebVersion,
  makeCacheableSignalKeyStore,
  useMultiFileAuthState,
} from '@whiskeysockets/baileys';
import pino from 'pino';
import qrcode from 'qrcode-terminal';

const authDir = 'store/auth';
const qrFile = 'store/qr-data.txt';
const statusFile = 'store/auth-status.txt';
const logger = pino({ level: 'warn' });

function status(value: string): void {
  fs.writeFileSync(statusFile, value, { mode: 0o600 });
}

async function phoneNumber(): Promise<string | undefined> {
  const { values } = parseArgs({
    options: { 'pairing-code': { type: 'boolean' }, phone: { type: 'string' } },
  });
  if (!values['pairing-code']) return;
  if (values.phone) return values.phone;
  const terminal = createInterface({
    input: process.stdin,
    output: process.stdout,
  });
  try {
    const number = await terminal.question(
      'Enter your phone number with country code, without + or spaces (e.g. 14155551234): ',
    );
    return number.trim();
  } finally {
    terminal.close();
  }
}

function failure(error: unknown): string {
  const code = (error as { output?: { statusCode?: number } })?.output
    ?.statusCode;
  if (code === DisconnectReason.loggedOut) return 'logged_out';
  if (code === DisconnectReason.timedOut) return 'qr_timeout';
  return String(code || 'unknown');
}

async function authenticate(): Promise<void> {
  fs.mkdirSync(authDir, { recursive: true, mode: 0o700 });
  for (const file of [statusFile, qrFile]) fs.rmSync(file, { force: true });
  const phone = await phoneNumber();
  const { state, saveCreds } = await useMultiFileAuthState(authDir);
  if (state.creds.registered) {
    status('already_authenticated');
    console.log('Already authenticated with WhatsApp.');
    return;
  }

  console.log('Starting WhatsApp authentication...');
  const latest = await fetchLatestWaWebVersion({}).catch(() => {
    logger.warn(
      'Could not fetch the WhatsApp Web version. Using the bundled version.',
    );
  });
  const socket = makeWASocket({
    autoConnect: false,
    // WhatsApp asks for a fresh connection to complete pairing.
    reconnect: ({ statusCode }) =>
      statusCode === DisconnectReason.restartRequired ? 0 : false,
    ...(latest && { version: latest.version }),
    auth: {
      creds: state.creds,
      keys: makeCacheableSignalKeyStore(state.keys, logger),
    },
    browser: Browsers.macOS('Chrome'),
    logger,
  });

  socket.ev.on('creds.update', saveCreds);
  socket.ev.on('connection.update', ({ qr }) => {
    if (!qr) return;
    fs.writeFileSync(qrFile, qr, { mode: 0o600 });
    if (!phone) {
      console.log(
        'In WhatsApp, open Settings → Linked Devices → Link a Device and scan this code.',
      );
      qrcode.generate(qr, { small: true });
    }
  });

  let timer: NodeJS.Timeout | undefined;
  if (phone && !state.creds.me) {
    // Give the initial connection time to start. Request only once across restarts.
    timer = setTimeout(async () => {
      try {
        const code = await socket.requestPairingCode(phone);
        status(`pairing_code:${code}`);
        console.log(
          'Open Settings → Linked Devices → Link a Device → Link with phone number instead.',
        );
        console.log(`Your pairing code: ${code}`);
      } catch (err) {
        await socket.destroy(
          err instanceof Error ? err : new Error('Pairing failed'),
        );
      }
    }, 3000);
  }

  try {
    await socket.connect();
    await saveCreds();
  } finally {
    clearTimeout(timer);
    await socket.destroy();
  }
  fs.rmSync(qrFile, { force: true });
  status('authenticated');
  console.log(
    'Successfully authenticated with WhatsApp. Credentials saved to store/auth/.',
  );
}

try {
  await authenticate();
} catch (err) {
  const reason = failure(err);
  if (fs.existsSync(authDir)) status(`failed:${reason}`);
  console.error(
    `WhatsApp authentication failed (${reason}). Please try again.`,
  );
  process.exitCode = 1;
}
