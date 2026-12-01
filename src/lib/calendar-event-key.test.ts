import assert from "node:assert/strict";
import test from "node:test";
import { calendarEventKey } from "./calendar-event-key";

test("calendar events at the same time and with the same title retain distinct keys", () => {
  const base = { releasedAt: "2026-12-04T13:30:00.000Z", eventName: "Unemployment Rate" };
  const us = { ...base, country: "US", metricId: "us-unemployment-rate", periodDate: "2026-11-01" };
  const ea = { ...base, country: "EA", metricId: "ea-unemployment-rate", periodDate: "2026-10-01" };
  assert.notEqual(calendarEventKey(us, 0), calendarEventKey(ea, 0));
  assert.notEqual(calendarEventKey(us, 0), calendarEventKey(us, 1));
});
