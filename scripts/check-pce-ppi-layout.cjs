const assert = require('node:assert/strict');
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe' });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    await page.goto('http://127.0.0.1:3000/country/US');
    await page.getByRole('tab', { name: 'PPI', exact: true }).click();
    assert.equal(await page.getByRole('button', { name: 'PCE forecasting inputs (NSA)', exact: true }).count(), 0);
    for (const name of ['Headline PPI', 'Core PPI']) {
      await page.getByRole('button', { name: `View ${name} details`, exact: true }).click();
      const section = page.getByRole('region', { name: 'Detailed PPI categories', exact: true });
      await section.waitFor();
      assert.equal(await section.locator('article.macro-card').count(), 30);
      await page.waitForFunction(() => document.querySelector('section[aria-label="Detailed PPI categories"] article')?.innerText.includes('BLS'));
      console.log(`${name}: 30 category cards with BLS readings`);
      if (name === 'Core PPI') {
        await section.getByRole('heading', { name: 'Hospitals', exact: true }).scrollIntoViewIfNeeded();
        await page.screenshot({ path: 'data/pce-ppi-category-cards.png' });
      }
      await page.getByRole('button', { name: 'Close', exact: true }).last().click();
    }
    await page.getByRole('button', { name: 'View Headline PPI details', exact: true }).click();
    await page.getByRole('region', { name: 'Detailed PPI categories' }).getByRole('heading', { name: 'Hospitals', exact: true }).click();
    await page.getByRole('heading', { name: 'Hospitals', exact: true }).first().waitFor();
    await page.waitForFunction(() => document.body.innerText.includes('Hospitals\nLast 12 months'));
    console.log('Front has headline/core only; hospital category history opens.');
  } finally { await browser.close(); }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
