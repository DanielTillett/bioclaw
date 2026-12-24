import assert from 'node:assert/strict';
import test from 'node:test';
import { splitServerEnv } from '../container/agent-runner/src/server-env.js';

test('OpenAlex receives only its own configuration', () => {
  const environment = { PATH: '/bin', OPENALEX_MAILTO: 'test@example.invalid' };
  const { sdkEnv, openalexEnv } = splitServerEnv(environment, {
    OPENALEX_API_KEY: 'fixture',
    ANTHROPIC_API_KEY: 'unrelated',
  });
  assert.deepEqual(sdkEnv, { PATH: '/bin', ANTHROPIC_API_KEY: 'unrelated' });
  assert.deepEqual(openalexEnv, {
    OPENALEX_API_KEY: 'fixture',
    OPENALEX_MAILTO: 'test@example.invalid',
  });
  assert.deepEqual(splitServerEnv({}).openalexEnv, {});
});
