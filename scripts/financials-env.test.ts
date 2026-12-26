import assert from 'node:assert/strict';
import test from 'node:test';
import { splitServerEnv } from '../container/agent-runner/src/server-env.js';

test('only Financials receives the FRED key from the host or container', () => {
  for (const config of [
    splitServerEnv({ FRED_API_KEY: 'fixture' }),
    splitServerEnv({ FRED_API_KEY: 'old' }, { FRED_API_KEY: 'fixture' }),
  ]) {
    const { financialsEnv, ...other } = config;
    assert.deepEqual(financialsEnv, { FRED_API_KEY: 'fixture' });
    for (const env of Object.values(other)) {
      assert.equal('FRED_API_KEY' in env, false);
    }
  }
  assert.deepEqual(splitServerEnv({}).financialsEnv, {});
});
