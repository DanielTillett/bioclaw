import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { globSync, readFileSync } from 'node:fs';
import test from 'node:test';

const runners = globSync(
  'container/skills/apify-*/reference/scripts/run_actor.js',
);
const fixture = `
let now = 0;
globalThis.performance = { now: () => now };
globalThis.setTimeout = (resolve, delay) => { now += delay; resolve(); };
globalThis.fetch = async (url, options) => {
  if (options?.method === 'POST') {
    if (!process.env.NEW_RUN) throw new Error('Duplicate start');
    return Response.json({data: {id: 'fixture', defaultDatasetId: 'dataset'}});
  }
  if (url.includes('/datasets/dataset/')) return Response.json([]);
  if (!url.includes('/actor-runs/fixture?')) throw new Error('Unexpected URL');
  return Response.json({data: {status: process.env.STATUS, defaultDatasetId: 'dataset'}});
};
`;
function run(script, status, start = false) {
  return spawnSync(
    process.execPath,
    [
      '--import',
      'data:text/javascript,' + encodeURIComponent(fixture),
      script,
      '--timeout',
      '1',
      ...(start
        ? ['--actor', 'example', '--input', '{}']
        : ['--run-id', 'fixture']),
    ],
    {
      encoding: 'utf8',
      timeout: 5000,
      env: {
        APIFY_TOKEN: 'fixture',
        STATUS: status,
        NEW_RUN: start ? '1' : '',
      },
    },
  );
}

test('all standalone runners use identical polling and result handling', () => {
  assert.ok(runners.length >= 10);
  const implementations = runners.map(
    (path) =>
      readFileSync(path, 'utf8').split('// Start an actor run and return')[1],
  );
  assert.ok(implementations[0]);
  assert.equal(new Set(implementations).size, 1);
});

test('a local timeout can be resumed without starting another run', () => {
  for (const script of runners) {
    const result = run(script, 'RUNNING', true);
    assert.equal(result.status, 2, result.stderr);
    assert.match(
      result.stderr,
      /Local wait expired.*RUNNING.*--run-id fixture/,
    );
    assert.doesNotMatch(result.stderr, /TIMED-OUT/);
    const resumed = run(script, 'SUCCEEDED');
    assert.equal(resumed.status, 0, resumed.stderr);
    assert.match(resumed.stdout, /Dataset ID: dataset/);
  }
});

test('a terminal timeout comes from the actor', () => {
  const result = run(runners[0], 'TIMED-OUT');
  assert.equal(result.status, 1);
  assert.match(result.stderr, /Actor run TIMED-OUT/);
  assert.doesNotMatch(result.stderr, /Local wait expired/);
});
