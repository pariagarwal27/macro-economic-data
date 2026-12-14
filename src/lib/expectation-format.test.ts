import assert from "node:assert/strict";
import test from "node:test";

test("formats expectation percentages precisely enough to distinguish nearby releases", async () => {
  const { formatExpectationValue } = await import("./expectation-format");
  const payload = { meta: { unit: "percent" } } as Parameters<typeof formatExpectationValue>[0];

  assert.equal(formatExpectationValue(payload, 2.64), "2.64%");
  assert.equal(formatExpectationValue(payload, 2.61), "2.61%");
  assert.equal(formatExpectationValue(payload, 2.6), "2.60%");
});
import { formatValue } from './format';
import { formatExpectationValue } from './expectation-format';

test('uncertainty dispersion uses percentage points rather than an inflation-rate percent sign', () => {
  assert.equal(formatExpectationValue({ meta: { unit: 'pp' } }, 2), '2.00 pp');
  assert.equal(formatValue(2, 'pp'), '2.00 pp');
});
