import assert from 'node:assert/strict';
import test from 'node:test';
import { normalizeShowMyTradesEvent,resolveShowMyTradesMetric } from './showmytrades-calendar';

test('NFP calendar consensus belongs to monthly change rather than payroll employment level',()=>{
  assert.equal(resolveShowMyTradesMetric('us-nfp','Nonfarm Payrolls','USD','US'),'us-nfp');
  assert.equal(resolveShowMyTradesMetric('us-payrolls-level','Nonfarm Payrolls','USD','US'),'us-nfp');
  const event=normalizeShowMyTradesEvent({id:'usd-nonfarm-payrolls.2026-12-04',time:'2026-12-04T13:30:00Z',
    currency:'USD',title:'Nonfarm Payrolls',forecast:'90K',period:'2026-11'});
  assert.equal(event?.metricId,'us-nfp');
  assert.equal(event?.forecast,90000);
  assert.equal(event?.periodDate,'2026-11-01');
});

test('weekly forecasts require a precise reference date rather than a month label',()=>{
  const row={id:'usd-initial-jobless-claims.2026-12-03',time:'2026-12-03T13:30:00Z',currency:'USD',title:'Initial Jobless Claims',forecast:'220K'};
  assert.equal(normalizeShowMyTradesEvent({...row,period:'2026-11'})?.periodDate,null);
  assert.equal(normalizeShowMyTradesEvent({...row,period:'2026-11-28'})?.periodDate,'2026-11-28');
  assert.equal(normalizeShowMyTradesEvent({...row,period:'2026-02-30'})?.periodDate,null);
});
