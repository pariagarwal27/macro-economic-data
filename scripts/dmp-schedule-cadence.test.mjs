import test from 'node:test';
import assert from 'node:assert/strict';
import { dmpScheduleRefreshInterval } from './calendar-refresh-scheduler.mjs';

test('DMP schedule changes are checked every minute near publication and hourly otherwise', () => {
  const at = Date.parse('2026-12-04T09:30:00Z');
  const times = ['2026-12-04T09:30:00+00:00'];
  assert.equal(dmpScheduleRefreshInterval(times, at - 30 * 60_000 - 1), 3_600_000);
  assert.equal(dmpScheduleRefreshInterval(times, at - 30 * 60_000), 60_000);
  assert.equal(dmpScheduleRefreshInterval(times, at), 60_000);
  assert.equal(dmpScheduleRefreshInterval(times, at + 5 * 60_000), 60_000);
  assert.equal(dmpScheduleRefreshInterval(times, at + 5 * 60_000 + 1), 3_600_000);
  assert.equal(dmpScheduleRefreshInterval([null, 'invalid']), 3_600_000);
});
