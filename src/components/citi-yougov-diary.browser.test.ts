import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';
import { chromium } from 'playwright';

test('Citi/YouGov diary uses publication date and time, never today or survey month', async () => {
  const bundle = await build({ stdin: { resolveDir: process.cwd(), loader: 'tsx', contents: `
    import React from 'react'; import {createRoot} from 'react-dom/client';
    import {EconomicCalendarSidebar} from './src/components/EconomicCalendarSidebar';
    createRoot(document.getElementById('root')).render(<EconomicCalendarSidebar />);
  ` }, bundle: true, write: false, platform: 'browser', format: 'iife', jsx: 'automatic', define: { 'process.env.NODE_ENV': '"production"' } });
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    for (const today of ['2026-12-01', '2026-12-11']) {
      const page = await browser.newPage();
      await page.route('http://diary.test/**', route => {
        const url = route.request().url();
        if (url.includes('/api/metrics/')) return route.fulfill({ json: { history: [
          { date: '2026-10-01', value: 4.2, releasedAt: '2026-10-29T17:06:02Z' },
          { date: '2026-11-01', value: 4.3, releasedAt: '2026-11-30T12:54:15Z' },
        ] } });
        if (url.includes('/api/economic-calendar')) return route.fulfill({ json: {
          today, recentEvents: [], allEvents: [], nextReleaseEvents: [], todayEvents: [], dailyEvents: [], week: {},
        } });
        return route.fulfill({ body: '<div id="root"></div>', contentType: 'text/html' });
      });
      await page.goto('http://diary.test/');
      await page.addScriptTag({ content: bundle.outputFiles[0].text });
      await page.getByRole('button', { name: 'History', exact: true }).waitFor();
      await page.waitForTimeout(100);
      assert.equal(await page.locator('.release-diary-row').filter({ hasText: 'Citi/YouGov' }).count(), 0, 'old survey must not be inserted under today');
      await page.getByRole('button', { name: 'History', exact: true }).click();
      const rows = page.locator('.release-diary-row').filter({ hasText: 'Citi/YouGov' });
      if (today === '2026-12-01') {
        await rows.first().waitFor();
        assert.equal(await rows.count(), 2);
        assert.match(await rows.first().innerText(), /12:54/);
        assert.match(await page.locator('.economic-calendar-sidebar').innerText(), /30 Nov 2026/);
      } else assert.equal(await rows.count(), 0, 'outside the last-seven-days window');
      await page.close();
    }
  } finally { await browser.close(); }
});

test('BOE expectation readings stay on their Friday publication date after Monday', async () => {
  const bundle = await build({ stdin: { resolveDir: process.cwd(), loader: 'tsx', contents: `
    import React from 'react'; import {createRoot} from 'react-dom/client';
    import {EconomicCalendarSidebar} from './src/components/EconomicCalendarSidebar';
    createRoot(document.getElementById('root')).render(<EconomicCalendarSidebar />);
  ` }, bundle: true, write: false, platform: 'browser', format: 'iife', jsx: 'automatic', define: { 'process.env.NODE_ENV': '"production"' } });
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage();
    await page.route('http://diary.test/**', route => {
      const url = new URL(route.request().url());
      if (url.pathname.startsWith('/api/metrics/')) {
        const value = url.pathname.endsWith('1y') ? 3.5 : url.pathname.endsWith('2y') ? 3 : 3.3;
        return route.fulfill({ json: { history: [
          { date: '2026-08-01', value: 3.2, releasedAt: '2026-09-17T09:30:00Z' },
          { date: '2026-11-01', value, releasedAt: '2026-12-11T09:30:23Z' },
        ] } });
      }
      if (url.pathname === '/api/economic-calendar') return route.fulfill({ json: {
        today: '2026-12-14', recentEvents: [], allEvents: [], nextReleaseEvents: [], todayEvents: [], dailyEvents: [], week: {},
      } });
      return route.fulfill({ body: '<div id="root"></div>', contentType: 'text/html' });
    });
    await page.goto('http://diary.test/');
    await page.addScriptTag({ content: bundle.outputFiles[0].text });
    await page.getByRole('button', { name: 'History', exact: true }).waitFor();
    await page.waitForTimeout(150);

    const boeRows = page.locator('.release-diary-row').filter({ hasText: 'BOE Survey' });
    assert.equal(await boeRows.count(), 0, 'Friday actuals must not be injected into Monday Upcoming');

    await page.getByRole('button', { name: 'History', exact: true }).click();
    await page.locator('.release-diary-group h3').first().waitFor();
    assert.equal(await page.locator('.release-diary-group h3').count(), 1);
    assert.match(await page.locator('.release-diary-group h3').first().innerText(), /Fri, 11 Dec 2026/);
    assert.equal(await boeRows.count(), 3);
    assert.match(await boeRows.first().innerText(), /09:30/);
    await page.close();
  } finally { await browser.close(); }
});
