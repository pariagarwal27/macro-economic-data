import assert from 'node:assert/strict';
import test from 'node:test';
import { calendarDisplayValue } from './calendar-display-value';

test('official release values already use catalog units', () => {
  assert.equal(calendarDisplayValue(-6, -6000, 0.001), -6);
  assert.equal(calendarDisplayValue(null, -6000, 0.001), -6);
  assert.equal(calendarDisplayValue(0, 100, 0.001), 0);
});
