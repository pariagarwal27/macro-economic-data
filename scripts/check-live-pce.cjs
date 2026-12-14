const assert = require('node:assert/strict');
const { chromium } = require('playwright');

(async () => {
  const port = process.env.PCE_CHECK_PORT || '3001';
  const origin = `http://127.0.0.1:${port}`;
  const response = await fetch(`${origin}/api/pce-forecast`);
  assert.equal(response.status, 200);
  const actual = await response.json();
  assert.equal(actual.status.readiness.total, 214);
  const browser = await chromium.launch({ headless: true, executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe' });
  try {
    const page = await browser.newPage({ viewport: { width: 1500, height: 1000 } });
    await page.goto(`${origin}/country/US`);
    await page.waitForFunction(() => document.querySelector('.pce-forecast-reading')?.innerText.includes('/214'));
    assert.equal(await page.locator('.pce-forecast-reading').count(), 1);
    await page.getByRole('button', { name: 'View PCE forecast details', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'PCE forecast details' });
    assert.equal(await dialog.getByRole('heading', { name: 'How this forecast works', exact: true }).count(), 1);
    assert.equal(await dialog.locator('tbody tr').count(), 214);
    await page.screenshot({ path: 'data/live-pce-waiting-verified.png' });
    console.log(`Live API/UI: ${actual.status.readiness.complete}/214 ready, ${actual.status.targetMonth}, one forecast row and 214 mapped categories.`);
    await page.getByRole('button', { name: 'Close PCE forecast details', exact: true }).click();
    // Render-only fixtures: never written to the dashboard database.
    const fixture = structuredClone(actual);
    fixture.status = { ...fixture.status, state: 'forecast-ready', modelId: 'synthetic-ui-test', message: 'Synthetic UI test fixture', readiness: { ...fixture.status.readiness, complete: 214, missing: [] } };
    const components = fixture.status.readiness.components.map(row => ({ ...row, ready: true, reasons: [], forecastMom: 0.2, headlineWeight: 1 / 214, headlineContributionApprox: 0.2 / 214 }));
    fixture.run = { id: 2, createdAt: '2026-12-15T14:00:00Z', releaseAt: fixture.status.releaseAt, modelHash: 'synthetic-model', inputHash: 'synthetic-inputs', inputCount: 1, inputs: [], result: {
      forecasts: { headline: { mom: 0.21, printedMom: 0.2, yoy: 2.82, printedYoy: 2.8 }, core: { mom: 0.29, printedMom: 0.3, yoy: 2.69, printedYoy: 2.7 } },
      components, architecture: 'Synthetic UI fixture', formula: 'Signed Fisher', weightBasis: 'Prior-month signed shares', limitations: 'Render-only test'
    } };
    fixture.history = [{ id: 1, target_month: fixture.status.targetMonth, created_at: '2026-12-15T13:45:00Z', model_id: 'synthetic-ui-test' }];
    await page.route('**/api/pce-forecast*', route => {
      const payload = structuredClone(fixture);
      if (new URL(route.request().url()).searchParams.has('runId')) {
        payload.run.id = 1;
        payload.run.outcome = { headline: { printedMom: 0.2, exactMatch: true }, core: { printedMom: 0.3, exactMatch: true } };
      }
      return route.fulfill({ json: payload });
    });
    await page.reload();
    await page.waitForFunction(() => document.querySelector('.pce-forecast-reading')?.innerText.includes('+0.2%'));
    await page.getByRole('button', { name: 'View PCE forecast details', exact: true }).click();
    assert.match(await page.getByRole('dialog').innerText(), /Headline PCE/);
    assert.match(await page.getByRole('dialog').innerText(), /Core PCE/);
    await page.getByLabel('Find PCE forecast category').fill('Physician services');
    assert.equal(await page.getByRole('dialog').locator('tbody tr').count(), 1);
    await page.getByText('Saved forecast runs (1)', { exact: true }).click();
    await page.getByRole('button', { name: /Open run 1/ }).click();
    await page.getByText('Exact one-decimal match', { exact: false }).first().waitFor();
    console.log('Render-only forecast, category search, revision history and evaluated outcome states passed; no test forecasts stored.');
  } finally { await browser.close(); }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
