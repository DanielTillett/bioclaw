import assert from 'node:assert/strict';
import test from 'node:test';
import { splitServerEnv } from '../container/agent-runner/src/server-env.js';

test('SEC and Python skills receive the EDGAR contact from the host or container', () => {
  for (const config of [
    splitServerEnv({ SEC_USER_AGENT: 'fixture' }),
    splitServerEnv({ SEC_USER_AGENT: 'old' }, { SEC_USER_AGENT: 'fixture' }),
  ]) {
    const { secEnv, sdkEnv, ...other } = config;
    assert.equal(sdkEnv.SEC_USER_AGENT, 'fixture');
    assert.deepEqual(secEnv, { SEC_USER_AGENT: 'fixture' });
    for (const env of Object.values(other)) {
      assert.equal('SEC_USER_AGENT' in env, false);
    }
  }
  assert.deepEqual(splitServerEnv({}).secEnv, {});
});
