import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { build } from "esbuild";
import { chromium } from "playwright";

test("inflation chart source is valid UTF-8 for Next.js", () => {
  const decoder = new TextDecoder("utf-8", { fatal: true });
  assert.doesNotThrow(() => decoder.decode(readFileSync("src/components/InflationOverviewChart.tsx")));
});

test("inflation overview uses one chart with independent left/right scales and supports monthly/core controls", async () => {
  const bundle = await build({
    stdin: { resolveDir: process.cwd(), loader: "tsx", contents: `
      import React from "react";
      import { createRoot } from "react-dom/client";
      import { InflationOverviewChart } from "./src/components/InflationOverviewChart";
      const history = [332.8,334.1,336.3,337.5].map((value,i)=>({date:'2026-'+String(i+7).padStart(2,'0')+'-01',value}));
      const rates = [3.1,3.2,3.5,3.6].map((value,i)=>({date:history[i].date,value}));
      const seasonal = Array.from({length:70},(_,i)=>({date:new Date(Date.UTC(2021,i,1)).toISOString().slice(0,10),value:0.2+(i%12)*0.02}));
      const payload = {'us-cpi':{history,meta:{unit:'index'}},'us-cpi-core':{history,meta:{unit:'index'}},'uk-cpi-yoy':{history:rates},'ea-hicp-yoy':{history:rates},'us-cpi-mom':{history:rates},'uk-cpi-mom':{history:seasonal},'ea-hicp-mom':{history:seasonal}};
      createRoot(document.getElementById('root')).render(<InflationOverviewChart payload={payload} loading={false} onShowExpectations={()=>{}} />);
    ` },
    bundle: true, write: false, platform: "browser", format: "iife", jsx: "automatic",
    define: { "process.env.NODE_ENV": '"production"' },
  });
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    for (const width of [1440, 390]) {
      const page = await browser.newPage({ viewport: { width, height: 950 } });
      await page.setContent('<style>:root{--ink:#182b33;--muted:#65747a;--line:#deded5;--panel:#fff;--country-us:#196b53;--country-uk:#426f99;--country-ea:#b15a36}body{margin:12px}</style><div id="root"></div>');
      await page.addStyleTag({ content: readFileSync("src/app/editorial.css", "utf8") });
      const globalCss = readFileSync('src/app/globals.css', 'utf8');
      await page.addStyleTag({ content: globalCss.slice(globalCss.indexOf('.history-chart-viewport {'), globalCss.indexOf('/* Wage-growth component table */')) });
      await page.addScriptTag({ content: bundle.outputFiles[0].text });
      await page.waitForSelector('.overview-chart-plot .recharts-line path', { state: 'attached' });
      assert.equal(await page.locator('.recharts-wrapper').count(), 1);
      assert.equal(await page.locator('.recharts-xAxis').count(), 1);
      assert.equal(await page.locator('.recharts-yAxis').count(), 2);
      assert.ok(await page.getByText('Right: 3m/3m SAAR (%)', { exact: true }).count());
      assert.equal(await page.locator('.recharts-line').count(), 6);
      assert.equal(await page.getByText('Left: YoY inflation (%)', { exact: true }).count(), 1);
      assert.equal(await page.locator('.recharts-line-curve[name*="estimated"]').count(), 2, 'both UK and Euro Area estimated SAAR series are plotted');
      assert.equal(await page.locator('[data-chart-trace-pointer], [data-chart-trace-layer]').count(), 0, 'only actual data markers are rendered');
      assert.ok(await page.locator('.recharts-line-dot').count() > 0, 'actual observation dots remain');
      await page.getByText('Core', { exact: true }).click();
      await page.getByRole('button', { name: 'MoM', exact: true }).click();
      await page.waitForFunction(() => document.querySelectorAll('.recharts-yAxis').length === 1);
      assert.equal(await page.locator('.recharts-wrapper').count(), 1);
      await page.getByRole('button', { name: 'YoY', exact: true }).click();
      await page.waitForFunction(() => document.querySelectorAll('.recharts-yAxis').length === 2);
      assert.equal(await page.locator('[data-chart-trace-pointer], [data-chart-trace-layer]').count(), 0, 'control changes do not create animation markers');
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth), false, 'no horizontal page overflow');
      if (width === 1440) await page.screenshot({ path: 'output/inflation-overview-desktop.png' });
      else await page.screenshot({ path: 'output/inflation-overview-mobile.png' });
      await page.close();
    }
  } finally { await browser.close(); }
});
