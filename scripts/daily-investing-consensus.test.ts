import assert from "node:assert/strict";
import { parseCalendarHtml } from "./daily-investing-consensus";

const sampleHtml = `
<table>
  <thead>
    <tr><th></th><th>Time</th><th>Cur.</th><th>Event</th><th>Imp.</th><th>Actual</th><th>Forecast</th><th>Previous</th></tr>
  </thead>
  <tbody>
    <tr><td colspan="8">Monday, November 23, 2026</td></tr>
    <tr class="js-event-item" id="eventRowId_1001">
      <td></td>
      <td class="time">13:30</td>
      <td class="flagCur">USD</td>
      <td class="event"><a href="/economic-calendar/cpi-1001">Core CPI (MoM)</a></td>
      <td title="High Volatility Expected"><i class="grayFullBullishIcon"></i></td>
      <td class="act">0.3%</td>
      <td class="fore">0.3%</td>
      <td class="prev">0.2%</td>
    </tr>
    <tr class="js-event-item" id="eventRowId_1002">
      <td></td>
      <td class="time">13:30</td>
      <td class="flagCur">USD</td>
      <td class="event"><a href="/economic-calendar/initial-jobless-claims-1002">Initial Jobless Claims</a></td>
      <td title="Moderate Volatility Expected"></td>
      <td class="act"></td>
      <td class="fore">215K</td>
      <td class="prev">210K</td>
    </tr>
    <tr class="js-event-item" id="eventRowId_1003">
      <td></td>
      <td class="time">09:00</td>
      <td class="flagCur">EUR</td>
      <td class="event"><a href="/economic-calendar/german-ifo-1003">German Ifo Business Climate</a></td>
      <td title="Low Volatility Expected"></td>
      <td class="act"></td>
      <td class="fore">86.5</td>
      <td class="prev">85.4</td>
    </tr>
  </tbody>
</table>
`;

function runTests() {
  console.log("Running daily-investing-consensus unit tests...");
  const rows = parseCalendarHtml(sampleHtml);

  assert.equal(rows.length, 3, "Should extract exactly 3 events");

  // Check row 0: Core CPI
  const cpi = rows[0];
  assert.equal(cpi.date, "2026-11-23");
  assert.equal(cpi.time, "13:30");
  assert.equal(cpi.country, "US");
  assert.equal(cpi.currency, "USD");
  assert.equal(cpi.event, "Core CPI (MoM)");
  assert.equal(cpi.importance, 3);
  assert.equal(cpi.actual, "0.3%");
  assert.equal(cpi.forecast, "0.3%");
  assert.equal(cpi.previous, "0.2%");

  // Check row 1: Initial Jobless Claims (actual empty, forecast present)
  const claims = rows[1];
  assert.equal(claims.event, "Initial Jobless Claims");
  assert.equal(claims.forecast, "215K");
  assert.equal(claims.previous, "210K");
  assert.equal(claims.actual, null);
  assert.equal(claims.importance, 2);

  // Check row 2: German Ifo (EUR -> EA)
  const ifo = rows[2];
  assert.equal(ifo.country, "EA");
  assert.equal(ifo.currency, "EUR");
  assert.equal(ifo.forecast, "86.5");
  assert.equal(ifo.importance, 1);

  console.log("✅ All daily-investing-consensus parser tests passed successfully!");
}

runTests();
