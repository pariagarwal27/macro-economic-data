// Run on https://www.investing.com/economic-calendar/ in DevTools Console.
// Captures one year at a time through the visible date picker and Load more UI,
// imports each complete year through the local bridge, then advances to the next.
(async function () {
  const START_YEAR = 2013;
  const END_YEAR = 2026;
  const BRIDGE_URL = "http://127.0.0.1:8767/import";
  const MAX_LOAD_MORE_CLICKS = 50;
  const PAGE_GROWTH_TIMEOUT_MS = 90000;
  const AFTER_LOAD_MORE_PAUSE_MS = 12000;
  const BETWEEN_YEARS_PAUSE_MS = 15000;

  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const clean = value => (value || "").replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim();
  const todayLondon = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/London", year: "numeric", month: "2-digit", day: "2-digit"
  }).format(new Date());
  const bridgeToken = prompt("Paste the token printed by the local import bridge:");
  if (!bridgeToken) return;

  const oldOverlay = document.getElementById("us-calendar-capture-overlay");
  if (oldOverlay) oldOverlay.remove();

  const overlay = document.createElement("div");
  overlay.id = "us-calendar-capture-overlay";
  overlay.style.cssText = `
    position:fixed;top:18px;right:18px;z-index:999999;
    background:#0f172a;color:#f8fafc;padding:14px;
    border:1px solid #38bdf8;border-radius:10px;
    font:13px system-ui,sans-serif;width:330px;
    box-shadow:0 8px 25px rgba(0,0,0,.35)
  `;
  overlay.innerHTML = `
    <div style="font-weight:700;color:#7dd3fc;margin-bottom:8px">US Calendar Capture + DB Import</div>
    <div data-status style="margin-bottom:6px">Starting…</div>
    <div data-stats style="color:#cbd5e1;margin-bottom:10px"></div>
    <button data-stop style="padding:7px 10px;cursor:pointer">Stop safely</button>
  `;
  document.body.appendChild(overlay);

  const setStatus = text => { overlay.querySelector("[data-status]").textContent = text; };
  const setStats = text => { overlay.querySelector("[data-stats]").textContent = text; };
  let stopRequested = false;
  overlay.querySelector("[data-stop]").onclick = () => {
    stopRequested = true;
    setStatus("Stopping after the current step…");
  };

  function getTable() {
    return [...document.querySelectorAll("table")].find(table =>
      /forecast/i.test(table.querySelector("thead")?.textContent || "")
    ) || document.querySelector('table[class*="datatable"]');
  }

  function visible(element) {
    return !!element && element.getClientRects().length > 0 &&
      getComputedStyle(element).visibility !== "hidden";
  }

  function getLoadMoreButton() {
    return [...document.querySelectorAll("button, a, [role='button']")].find(element => {
      const label = clean(element.innerText || element.textContent).toLowerCase();
      return visible(element) && /^(load more|show more)$/.test(label);
    });
  }

  function setInputValue(input, value) {
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
    setter.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }

  async function setYearRange(year, from, to) {
    let start = document.getElementById("date-picker-start-day");
    let end = document.getElementById("date-picker-end-day");
    if (!start || !end) {
      const customDates = [...document.querySelectorAll("button")].find(button =>
        /custom dates/i.test(button.textContent || "")
      );
      if (customDates) customDates.click();
      await sleep(1000);
      start = document.getElementById("date-picker-start-day");
      end = document.getElementById("date-picker-end-day");
    }
    if (!start || !end) throw new Error("Could not find calendar date fields.");

    const [fy, fm, fd] = from.split("-");
    const [ty, tm, td] = to.split("-");
    setInputValue(start, `${fm}/${fd}/${fy}`);
    setInputValue(end, `${tm}/${td}/${ty}`);

    const apply = document.querySelector('[data-test="date-picker-apply"]') ||
      [...document.querySelectorAll("button")].find(button =>
        clean(button.textContent).toLowerCase() === "apply"
      );
    if (!apply) throw new Error("Could not find the date filter Apply button.");
    apply.click();
    setStatus(`${year}: applying date range…`);
    await sleep(8000);
    if (!getTable()) throw new Error(`${year}: calendar table did not load.`);
  }

  const monthNumbers = {
    jan: "01", january: "01", feb: "02", february: "02", mar: "03", march: "03",
    apr: "04", april: "04", may: "05", jun: "06", june: "06", jul: "07", july: "07",
    aug: "08", august: "08", sep: "09", sept: "09", september: "09", oct: "10",
    october: "10", nov: "11", november: "11", dec: "12", december: "12"
  };

  function parseDate(text, fallbackYear) {
    const match = clean(text).match(
      /\b(January|February|March|April|May|June|July|August|September|October|November|December|Sept?|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Oct|Nov|Dec)\s+(\d{1,2})(?:,?\s*(\d{4}))?/i
    );
    if (!match) return null;
    return `${match[3] || fallbackYear}-${monthNumbers[match[1].toLowerCase()]}-${String(Number(match[2])).padStart(2, "0")}`;
  }

  async function waitForMoreRows(beforeCount) {
    const deadline = Date.now() + PAGE_GROWTH_TIMEOUT_MS;
    while (Date.now() < deadline && !stopRequested) {
      await sleep(1000);
      if ((getTable()?.querySelectorAll("tbody tr").length || 0) > beforeCount) return true;
      if (/too many requests/i.test(document.body.innerText || "")) {
        throw new Error("The site indicates a rate limit; stopping without importing this year.");
      }
    }
    return false;
  }

  function extractYearRows(year, from, to) {
    const table = getTable();
    if (!table) throw new Error(`${year}: calendar table disappeared.`);
    const rows = [];
    const seen = new Set();
    let currentDate = null;

    for (const tr of table.querySelectorAll("tbody tr")) {
      const cells = [...tr.querySelectorAll(":scope > td")];
      const rowText = clean(tr.innerText);
      const dateHeader = tr.classList.contains("theDay") || !!tr.querySelector(".theDay") ||
        (cells.length <= 2 && !!parseDate(rowText, year));
      if (dateHeader) {
        currentDate = parseDate(rowText, year);
        continue;
      }

      const isEventRow = tr.classList.contains("js-event-item") ||
        (tr.id || "").startsWith("eventRowId");
      if (!isEventRow || !currentDate) continue;

      const texts = cells.map(cell => clean(cell.innerText));
      const timeIndex = texts.findIndex(text => /^\d{1,2}:\d{2}$/.test(text) || text === "All Day");
      const currencyIndex = texts.findIndex(text => /^(USD|US|USA|UNITED STATES)$/i.test(text));
      if (timeIndex < 0 || currencyIndex < 0) continue;

      const eventIndex = cells.findIndex((cell, index) =>
        index > currencyIndex && !!cell.querySelector("a") &&
        !!clean(cell.querySelector("a")?.textContent)
      );
      if (eventIndex < 0) continue;

      const valueAt = index => {
        const value = clean(cells[index]?.innerText);
        return !value || value === "-" ? null : value;
      };
      const event = clean(cells[eventIndex].querySelector("a")?.textContent);
      const importanceText = cells[eventIndex + 1]?.getAttribute("title") ||
        cells[eventIndex + 1]?.querySelector("[title]")?.getAttribute("title") || "";
      const row = {
        date: currentDate,
        time: texts[timeIndex] === "All Day" ? "00:00" : texts[timeIndex],
        country: "US",
        currency: "USD",
        event,
        importance: /High/i.test(importanceText) ? 3 : /Moderate/i.test(importanceText) ? 2 : /Low/i.test(importanceText) ? 1 : null,
        actual: valueAt(eventIndex + 2),
        forecast: valueAt(eventIndex + 3),
        previous: valueAt(eventIndex + 4),
        source_event_id: tr.getAttribute("event_attr_id") || (tr.id ? tr.id.replace("eventRowId_", "") : null)
      };

      if (row.date < from || row.date > to) continue;
      const key = `${row.source_event_id || ""}|${row.date}|${row.time}|${row.event}`;
      if (!seen.has(key)) {
        seen.add(key);
        rows.push(row);
      }
    }

    return rows.sort((a, b) => `${a.date} ${a.time}`.localeCompare(`${b.date} ${b.time}`));
  }

  async function importYear(capture) {
    setStatus(`${capture.range.from.slice(0, 4)}: sending capture to local DB importer…`);
    const response = await fetch(BRIDGE_URL, {
      method: "POST",
      mode: "cors",
      credentials: "omit",
      headers: {
        "Content-Type": "application/json",
        "X-Capture-Token": bridgeToken
      },
      body: JSON.stringify(capture)
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok || !result.ok) {
      throw new Error(result.error || `Local import bridge returned HTTP ${response.status}.`);
    }
    return result;
  }

  async function captureYear(year) {
    const from = `${year}-01-01`;
    const to = year === Number(todayLondon.slice(0, 4)) ? todayLondon : `${year}-12-31`;
    await setYearRange(year, from, to);

    let clicks = 0;
    let complete = false;
    while (!stopRequested) {
      const button = getLoadMoreButton();
      if (!button) {
        complete = true;
        break;
      }
      if (clicks >= MAX_LOAD_MORE_CLICKS) {
        throw new Error(`${year}: Load more click limit reached; year not imported.`);
      }

      const before = getTable()?.querySelectorAll("tbody tr").length || 0;
      setStatus(`${year}: scrolling to Load more · click ${clicks + 1}`);
      window.scrollBy({ top: Math.floor(innerHeight * 0.6), behavior: "smooth" });
      await sleep(1800);
      button.scrollIntoView({ behavior: "smooth", block: "center" });
      await sleep(2000);
      button.click();
      clicks++;
      setStats(`${year} · ${clicks} Load more clicks · ${before} table rows`);

      const grew = await waitForMoreRows(before);
      if (!grew) throw new Error(`${year}: no new rows loaded; year not imported.`);
      await sleep(AFTER_LOAD_MORE_PAUSE_MS);
    }

    if (stopRequested) throw new Error("Stopped by user; current year not imported.");
    if (!complete) throw new Error(`${year}: calendar pagination did not finish.`);

    const rows = extractYearRows(year, from, to);
    if (!rows.length) throw new Error(`${year}: no US rows parsed; year not imported.`);

    const capture = {
      source: "investing",
      timezone: "Europe/London",
      range: { from, to },
      note: "Captured from visible Investing.com calendar with London calendar time.",
      complete: true,
      rows
    };

    const result = await importYear(capture);
    const stats = result.imported?.stats || {};
    setStats(`${from} to ${to}: ${rows.length} rows · ${stats.mappedRows ?? 0} mapped · ${stats.firstReleaseWrites ?? 0} first releases · ${stats.consensusWrites ?? 0} consensus values`);
    setStatus(`${year}: DB import succeeded. Preparing next year…`);
    console.log(`Year ${year} imported into DB`, result);
  }

  try {
    if (!location.hostname.includes("investing.com")) {
      throw new Error("Open Investing.com’s Economic Calendar before running this code.");
    }

    for (let year = START_YEAR; year <= END_YEAR; year++) {
      if (stopRequested) break;
      await captureYear(year);
      if (year < END_YEAR && !stopRequested) await sleep(BETWEEN_YEARS_PAUSE_MS);
    }

    setStatus(stopRequested ? "Stopped safely." : `Finished ${START_YEAR}–${END_YEAR}.`);
    setTimeout(() => overlay.remove(), 15000);
  } catch (error) {
    setStatus(`Stopped: ${error.message || error}`);
    console.error(error);
  }
})();
