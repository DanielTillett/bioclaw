import assert from 'node:assert/strict';
import test from 'node:test';
import { splitServerEnv } from '../container/agent-runner/src/server-env.js';

test('COSMIC and NCBI configuration is isolated from other services', () => {
  const config = splitServerEnv(
    { PATH: '/bin' },
    {
      COSMIC_EMAIL: 'cosmic@example.invalid',
      COSMIC_PASSWORD: 'test-only',
      NCBI_EMAIL: 'contact@example.invalid',
      OPENALEX_MAILTO: 'alex@example.invalid',
    },
  );
  assert.deepEqual(config.sdkEnv, { PATH: '/bin' });
  assert.deepEqual(config.cosmicEnv, {
    COSMIC_EMAIL: 'cosmic@example.invalid',
    COSMIC_PASSWORD: 'test-only',
  });
  assert.deepEqual(config.ncbiEnv, { NCBI_EMAIL: 'contact@example.invalid' });
  assert.deepEqual(config.openalexEnv, {
    OPENALEX_MAILTO: 'alex@example.invalid',
  });
  assert.deepEqual(
    splitServerEnv({ COSMIC_PASSWORD: 'incomplete' }).cosmicEnv,
    {},
  );
});
