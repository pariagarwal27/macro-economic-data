import assert from 'node:assert/strict';
import test from 'node:test';
import { parseAdpIndustryReport } from './nfp-capture';
test('ADP stores its published headline rather than the rounded industry sum',()=>{
 const labels=['Natural resources/mining','Construction','Manufacturing','Trade/transportation/utilities',
  'Information','Financial activities','Professional/business services','Education/health services',
  'Leisure/hospitality','Other services'];
 const html='<body>Change in U.S. Private Employment: 86,000 Change by Industry '+
  labels.map(s=>s+': 8,000').join(' ')+' Change by U.S. Regions</body>';
 const result=parseAdpIndustryReport(html);
 assert.equal(result?.headlineJobs,86000);
 assert.equal(Object.keys(result!.values).length,10);
 assert.equal(Object.values(result!.values).reduce((a,b)=>a+b,0),80000);
 assert.equal(parseAdpIndustryReport('<body>NER Pulse: 21,000 jobs per week</body>'),null);
});
