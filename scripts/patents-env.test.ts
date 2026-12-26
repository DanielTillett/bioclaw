import assert from 'node:assert/strict';
import test from 'node:test';
import { splitServerEnv } from '../container/agent-runner/src/server-env.js';

test('only Patents receives explicit ODP and BigQuery settings', () => {
  const { patentsEnv, ...other } = splitServerEnv(
    { USPTO_API_KEY: 'old' },
    {
      USPTO_API_KEY: 'example',
      PATENTS_GOOGLE_CLOUD_PROJECT: 'project',
      PATENTS_GOOGLE_APPLICATION_CREDENTIALS: '/workspace/credentials.json',
      PATENTS_BIGQUERY_MAX_BYTES_BILLED: '100000000',
    },
  );
  assert.deepEqual(patentsEnv, {
    USPTO_API_KEY: 'example',
    GOOGLE_CLOUD_PROJECT: 'project',
    GOOGLE_APPLICATION_CREDENTIALS: '/workspace/credentials.json',
    BIGQUERY_MAX_BYTES_BILLED: '100000000',
  });
  for (const env of Object.values(other)) {
    assert.deepEqual(env, {});
  }
  assert.deepEqual(splitServerEnv({}).patentsEnv, {});
});
