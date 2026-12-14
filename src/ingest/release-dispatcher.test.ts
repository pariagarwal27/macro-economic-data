import assert from "node:assert/strict";
import test from "node:test";
import { isDue } from "./release-dispatcher";

const citiSchedule = {
  metricId: "uk-citi-yougov-inflation-exp-1y",
  metricName: "Citi/YouGov 1Y",
  source: "YouGov/Citi",
  family: "CITI_YOUGOV",
  nextReleaseDate: "2027-05-12",
  nextReleaseAt: null,
  status: "success",
  officialSource: "https://yougov.com/en-gb/content/economy",
  updatedAt: "2026-12-11T00:00:00Z",
};

test("Citi/YouGov dispatch waits for a confirmed release date and exact time", () => {
  assert.equal(isDue(citiSchedule, new Date("2027-05-12T12:00:00Z")), false,
    "date-only notices must not start a day of requests");
  assert.equal(isDue({ ...citiSchedule, nextReleaseAt: "2027-05-12T09:00:00" }, new Date("2027-05-12T12:00:00Z")), false,
    "a timestamp without a timezone is ambiguous");
  assert.equal(isDue({ ...citiSchedule, nextReleaseAt: "2027-05-12T09:00:00+01:00" }, new Date("2027-05-12T07:59:00Z")), false,
    "do not fetch before the announced instant");
  assert.equal(isDue({ ...citiSchedule, nextReleaseAt: "2027-05-12T09:00:00+01:00" }, new Date("2027-05-12T08:00:00Z")), true,
    "fetch becomes eligible at the announced London time");
});
