import assert from 'node:assert/strict';
import test from 'node:test';
import { parseOfficialNfpDocument,assertOfficialNfpReportMonth } from './nfp-official-document';

test('rolling official URLs cannot admit a wrong-year or future reference month',()=>{
 const row={metricId:'us-ism-services-pmi',periodDate:'2025-11-01',releasedAt:'',value:50};
 assert.throws(()=>assertOfficialNfpReportMonth('ism-services',[row],'2026-11'));
 assert.throws(()=>assertOfficialNfpReportMonth('bls',[{...row,periodDate:'2026-11-01'}],'2026-11'));
 assert.doesNotThrow(()=>assertOfficialNfpReportMonth('bls',[{...row,periodDate:'2026-10-01'}],'2026-11'));
});

test('ISM extraction keeps reference months, components, and previous employment separate',()=>{
 const text=`October 2026 ISM Services PMI Report
 Services PMI | 54.5 | 54.9 | -0.4
 Employment | 51.4 | 50.1 | 1.3
 Business Activity/Production | 53.8 | 56.5 | -2.7
 New Orders | 55.9 | 59.8 | -3.9`;
 const rows=parseOfficialNfpDocument('ism-services',text);
 assert.equal(rows.find(r=>r.metricId==='us-ism-services-employment'&&r.periodDate==='2026-10-01')?.value,51.4);
 assert.equal(rows.find(r=>r.metricId==='us-ism-services-employment'&&r.periodDate==='2026-09-01')?.value,50.1);
 assert.equal(rows.find(r=>r.metricId==='us-ism-services-business-activity'&&r.periodDate==='2026-10-01')?.value,53.8);
 assert.throws(()=>parseOfficialNfpDocument('ism-services','Oops! Page not found'));
});

test('BLS uses the seasonally adjusted change column and checks the sector sum',()=>{
 const names=['Mining and logging','Construction','Manufacturing','Trade, transportation, and utilities',
  'Information','Financial activities','Professional and business services','Private education and health services',
  'Leisure and hospitality','Other services','Government'];
 const text='2026 M10 Results\nTable B-1. Employees on nonfarm payrolls\n[In thousands]\nSeasonally adjusted\n'+
  [...names.map(n=>n+' | 999 | 1000 | 1001 | 1002 | 1'),'Total nonfarm | 99 | 100 | 101 | 112 | 11'].join('\n');
 const rows=parseOfficialNfpDocument('bls',text);
 assert.equal(rows.filter(r=>r.metricId.startsWith('nfp-sector-')).length,11);
 assert.equal(rows.find(r=>r.metricId==='nfp-sector-financial')?.value,1);
 assert.throws(()=>parseOfficialNfpDocument('bls',text.replace('112 | 11','112 | 50')));
});
