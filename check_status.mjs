import { chromium } from "playwright";
import path from "path";

async function main() {
  const profileDir = path.resolve(".playwright-investing-test-profile");
  const context = await chromium.launchPersistentContext(profileDir, {
    headless: false,
    channel: "chrome",
    viewport: { width: 1400, height: 900 },
    args: [
      "--headless=new",
      "--disable-blink-features=AutomationControlled",
      "--disable-infobars",
      "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ],
  });
  const page = context.pages()[0] || await context.newPage();
  const res = await page.goto("https://www.investing.com/economic-calendar/", { waitUntil: "domcontentloaded", timeout: 30000 });
  console.log("Calendar page navigation status:", res?.status());
  console.log("Calendar page title:", await page.title());
  const rows = await page.locator("table[class*=datatable] tr").count();
  console.log("Datatable rows:", rows);
  await context.close();
}

main();
