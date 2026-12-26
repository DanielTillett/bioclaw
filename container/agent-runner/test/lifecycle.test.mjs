import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { mkdirSync, mkdtempSync, writeFileSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

for (const mode of ['stopped', 'close', 'idle', 'closing', 'scheduled']) {
  test('runner handles ' + mode, () => {
    const dir = mkdtempSync(join(tmpdir(), 'runner-'));
    try {
      const dist = new URL('../dist/', import.meta.url);
      const script = readFileSync(new URL('index.js', dist), 'utf8')
        .replaceAll('/workspace/', dir + '/')
        .replaceAll("from './", "from '" + dist.href)
        .replace(
          '@anthropic-ai/claude-agent-sdk',
          pathToFileURL(join(dir, 'mock.mjs')).href,
        );
      writeFileSync(join(dir, 'index.mjs'), script);
      writeFileSync(
        join(dir, 'mock.mjs'),
        `
        import fs from 'node:fs';
        const dir = ${JSON.stringify(dir)} + '/ipc/input/';
        export async function* query({prompt}) {
          const it = prompt[Symbol.asyncIterator]();
          const first = (await it.next()).value.message.content;
          if ('${mode}' === 'stopped') {
            yield {type:'system',subtype:'task_started',task_id:'t'};
            yield {type:'system',subtype:'task_notification',task_id:'t',status:'stopped'};
          }
          if (['idle','closing'].includes('${mode}') && first === 'first' || '${mode}' === 'close') fs.writeFileSync(dir+'message.json',JSON.stringify({type:'message',text:'follow-up'}));
          fs.writeFileSync(dir+'_close','');
          if ('${mode}' === 'closing' && first === 'follow-up') {
            yield {type:'system',subtype:'task_started',task_id:'active'};
            await it.next();
          }
          yield {type:'result', subtype:'success',result:'accepted '+first};
          if ('${mode}' === 'close') {
            const next=await it.next();
            if (!next.done) yield {type:'result',subtype:'success',result:'received '+next.value.message.content};
          }
        }
      `,
      );
      if (mode === 'scheduled') {
        mkdirSync(join(dir, 'ipc/input'), { recursive: true });
        writeFileSync(
          join(dir, 'ipc/input/old.json'),
          JSON.stringify({ type: 'message', text: 'follow-up' }),
        );
      }
      const run = spawnSync(process.execPath, [join(dir, 'index.mjs')], {
        input: JSON.stringify({
          prompt: 'first',
          groupFolder: 'fixture',
          chatJid: 'fixture',
          isMain: true,
          isScheduledTask: mode === 'scheduled',
        }),
        encoding: 'utf8',
        timeout: 5000,
        env: { PATH: process.env.PATH, HOME: dir },
      });
      assert.equal(run.status, 0, run.stderr);
      assert.match(run.stdout, /accepted /);
      if (mode === 'idle' || mode === 'closing')
        assert.match(run.stdout, /accepted follow-up/);
      if (mode === 'close') assert.match(run.stdout, /received follow-up/);
      if (mode === 'scheduled') assert.doesNotMatch(run.stdout, /follow-up/);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });
}
