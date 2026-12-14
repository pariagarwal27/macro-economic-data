import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { build } from 'esbuild';
import { chromium } from 'playwright';

test('calendar retains History dimensions across every section and dashboard', async () => {
  const bundle = await build({
    stdin: { resolveDir: process.cwd(), loader: 'tsx', contents: `
      import React from 'react'; import {createRoot} from 'react-dom/client';
      import {EconomicCalendarSidebar} from './src/components/EconomicCalendarSidebar';
      createRoot(document.getElementById('root')).render(<EconomicCalendarSidebar />);
    ` }, bundle: true, write: false, platform: 'browser', format: 'iife', jsx: 'automatic',
    define: { 'process.env.NODE_ENV': '"production"' },
  });
  const event = (metricId: string, metricName: string, status: string, scheduledDate: string) => ({
    metricId, metricName, status, scheduledDate, region: 'US', unit: 'percent', scheduleType: 'scheduled',
    scheduledTime: '13:30', scheduledTimeLabel: '13:30', actual: 3, previous: 2, forecast: null,
  });
  const history = event('history', 'Model-based Expectations (Cleveland Fed)', 'released', '2026-12-10');
  const upcoming = event('upcoming', 'CPI', 'upcoming', '2026-12-12');
  const all = event('all', 'A much longer metric name that must remain fully available in All Metrics', 'upcoming', '2026-12-13');
  const payload = { today: '2026-12-11', recentEvents: [history], allEvents: [history, upcoming],
    nextReleaseEvents: [upcoming, all], todayEvents: [], dailyEvents: [], week: {}, lastUpdated: null };
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    for (const dashboard of ['overview', 'US', 'UK', 'EA']) {
      const page = await browser.newPage({ viewport: { width: 1920, height: 1000 } });
      await page.route('http://calendar.test/', route => route.fulfill({ body: '<html></html>', contentType: 'text/html' }));
      await page.route('**/api/economic-calendar?*', route => route.fulfill({ json: payload }));
      await page.goto('http://calendar.test');
      await page.setContent(dashboard === 'overview'
        ? '<div class="overview-page"><aside class="overview-release-sidebar"><div id="root"></div></aside></div>'
        : '<div class="editorial-dashboard"><div class="macro-dashboard-layout"><aside class="macro-calendar-sidebar"><div id="root"></div></aside></div></div>');
      await page.addStyleTag({ content: readFileSync('src/app/editorial.css', 'utf8') });
      await page.addStyleTag({ content: '#root{height:100%} .macro-calendar-sidebar{grid-column:3} .economic-calendar-sidebar{display:flex;flex-direction:column} :root{--font-body:Arial} body{font-family:Arial}' });
      await page.addScriptTag({ content: bundle.outputFiles[0].text });
      await page.getByRole('button', { name: 'History', exact: true }).click();
      await page.waitForSelector('.release-diary-row');
      const size = () => page.locator('.economic-calendar-sidebar').boundingBox();
      const reference = await size();
      for (const tab of ['Upcoming', 'All Metrics', 'History']) {
        await page.getByRole('button', { name: tab, exact: true }).click();
        await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        const current = await size();
        assert.equal(current?.width, reference?.width, `${dashboard} ${tab} width matches History`);
        assert.equal(current?.height, reference?.height, `${dashboard} ${tab} height matches History`);
        if (tab === 'All Metrics') {
          const row = page.locator('.all-metrics-diary-row').filter({ hasText: all.metricName });
          assert.equal(await row.count(), 1);
          assert.equal(await row.evaluate(element => {
            const name = element.querySelector('.all-metrics-name')!;
            const range = document.createRange(); range.selectNodeContents(name);
            return range.getBoundingClientRect().right <= element.querySelector('.all-metrics-source')!.getBoundingClientRect().left;
          }), true, 'full metric names do not overlap the Source column');
        }
      }
      await page.close();
    }
  } finally { await browser.close(); }
});
