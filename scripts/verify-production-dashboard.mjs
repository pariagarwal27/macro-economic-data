import assert from 'node:assert/strict';
import fs from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import { chromium } from 'playwright';
const baseUrl=process.env.DASHBOARD_SMOKE_URL ?? 'http://localhost:3109';
const root='data/reports/release-simulation';
const db=new DatabaseSync(`${root}/dashboard-smoke.db`,{readOnly:true});
const browser=await chromium.launch({channel:'chrome',headless:true});
const results=[];
try {
  const page=await browser.newPage({viewport:{width:1440,height:1000}});
  for(const [region,id] of [['us','us-initial-claims'],['uk','uk-unemployment'],['ea','ea-gdp-qoq']]) {
    const errors=[];const onError=e=>errors.push(String(e));page.on('pageerror',onError);
    try {
      const response=await page.goto(`${baseUrl}/country/${region}`,{waitUntil:'networkidle',timeout:60000});
      assert.equal(response.status(),200);
      assert((await page.locator('body').innerText()).length>500);
      assert.equal(errors.length,0,errors.join('\n'));
      await page.screenshot({path:`${root}/dashboard-${region}.png`,fullPage:false});
      const api=await page.request.get(`${baseUrl}/api/metrics/${id}?releaseHistory=1`);
      assert.equal(api.status(),200);const data=await api.json();
      const stored=db.prepare('SELECT reference_period,final_revision_value FROM metric_period_values WHERE metric_id=? AND final_revision_value IS NOT NULL ORDER BY reference_period DESC LIMIT 1').get(id);
      const point=data.history.find(p=>p.date===stored.reference_period);
      assert.equal(point?.value,stored.final_revision_value);
      const stages=data.periodHistory.find(p=>p.period===stored.reference_period);
      assert.equal(stages.finalRevision,stored.final_revision_value);
      results.push({region,ok:true,metric:id,period:stored.reference_period,displayValue:point.value,errors});
    } catch(e) {results.push({region,ok:false,error:String(e),errors});}
    page.off('pageerror',onError);
  }
} finally {await browser.close();db.close();}
fs.writeFileSync(`${root}/dashboard-smoke.json`,JSON.stringify(results,null,2));
console.log(JSON.stringify(results,null,2));process.exitCode=results.some(r=>!r.ok)?1:0;
