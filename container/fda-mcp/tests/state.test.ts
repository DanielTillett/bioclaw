import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { InMemoryTransport } from '@modelcontextprotocol/sdk/inMemory.js';
import { OrangePurpleBookService } from '../src/services/orange-purple-book/index.js';
import { toolRateLimiter } from '../src/utils/rate-limiter.js';
import { fdaMcpServer as server } from '../src/servers/fda-mcp.js';

test('quota reopens at the boundary', t => {
  t.mock.timers.enable({ apis: ['Date'], now: 1200 });
  const { limit, resetTime } = toolRateLimiter.check('fixture');
  for (let i = 0; i < limit; i++) toolRateLimiter.consume('fixture');
  assert.equal(toolRateLimiter.check('fixture').isExceeded, true);
  t.mock.timers.setTime(resetTime);
  assert.equal(toolRateLimiter.check('fixture').isExceeded, false);
});

test('a contending builder waits until the owner exits even on failure', async t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'books-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const a = new OrangePurpleBookService(dir);
  const b = new OrangePurpleBookService(dir);
  let entered = false;
  let pending: Promise<void> | undefined;
  await assert.rejects(a['withBuildLock'](async () => {
    pending = b['withBuildLock'](async () => { entered = true; });
    await new Promise(resolve => setTimeout(resolve, 50));
    assert.equal(entered, false);
    throw new Error('build failed');
  }), /build failed/);
  await pending;
  assert.equal(entered, true);
});

test('SDK handshake and close update server state', async () => {
  const [a,b] = InMemoryTransport.createLinkedPair();
  const client = new Client({name:'fixture',version:'1'});
  try {
    await server.initialize();
    await server.getServer().connect(a);
    await client.connect(b);
    await client.listTools();
    assert.equal(server.getStats().connectionState, 'ready');
    await client.close();
    assert.equal(server.getStats().connectionState, 'disconnected');
  } finally {
    await server.shutdown();
  }
});
