import assert from 'node:assert/strict';
import { test } from 'node:test';

import { checkTrials, decodeToolResult } from './pharma-mcp-checks.js';

test('rejects transport, tool and application errors', () => {
  assert.throws(() => decodeToolResult({ error: { message: 'offline' } }));
  assert.throws(() =>
    decodeToolResult({
      result: { isError: true, content: [{ text: 'offline' }] },
    }),
  );
  for (const value of [
    { error: 'missing target' },
    { errors: [{ message: 'bad field' }] },
    { success: false },
  ]) {
    assert.throws(() =>
      decodeToolResult({
        result: { content: [{ text: JSON.stringify(value) }] },
      }),
    );
  }
});

test('checks applied filters, individual trial relevance and page size', () => {
  const filters = { phase: 'PHASE3', pageSize: 1 };
  const header = '- phase: PHASE3\n- pageSize: 1\n';
  const study = '### 1. NCT01234567\n**Phase:** Phase3\n';
  const check = (text: string) => checkTrials(text, filters, /Phase3/);
  check(header + study);
  assert.throws(() => check(study));
  assert.throws(() => check(header));
  assert.throws(() => check(header + study + study));
  assert.throws(() => check(header + study.replace('Phase3', 'Phase1')));
});
