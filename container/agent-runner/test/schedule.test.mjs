import assert from 'node:assert/strict';
import test from 'node:test';
import { validateUpdate, validateSchedule } from '../dist/schedule.js';

const snapshot = () =>
  JSON.stringify([
    { id: 't', schedule_type: 'interval', schedule_value: '300000' },
  ]);

test('value-only edits inherit the task type', () => {
  assert.equal(
    validateUpdate({ task_id: 't', schedule_value: '900000' }, snapshot),
    undefined,
  );
  assert.equal(
    validateUpdate({ task_id: 't', schedule_value: '* * * * *' }, snapshot)
      .isError,
    true,
  );
});

test('type changes require the matching value', () => {
  assert.equal(
    validateUpdate({ task_id: 't', schedule_type: 'cron' }, snapshot).isError,
    true,
  );
  assert.equal(
    validateUpdate(
      { task_id: 't', schedule_type: 'cron', schedule_value: '30 1 * * *' },
      snapshot,
    ),
    undefined,
  );
});

test('missing snapshots still allow prompt edits and complete schedules', () => {
  const missing = () => {
    throw new Error('missing');
  };
  assert.equal(validateUpdate({ task_id: 't' }, missing), undefined);
  assert.equal(
    validateUpdate(
      { task_id: 't', schedule_type: 'interval', schedule_value: '1000' },
      missing,
    ),
    undefined,
  );
  assert.equal(
    validateUpdate({ task_id: 't', schedule_value: '1000' }, missing).isError,
    true,
  );
});

test('rejects invalid local dates and partially numeric intervals', () => {
  assert.equal(validateSchedule('once', '2027-02-30T09:30:00').isError, true);
  assert.equal(validateSchedule('once', '2027-02-01T09:30:00'), undefined);
  assert.equal(validateSchedule('interval', '300ms').isError, true);
});
