import assert from 'node:assert/strict';
import test from 'node:test';
import {ismNewswireUrls} from './nfp-ism-source';
test('ISM fallback discovers only exact-year monthly publisher releases',()=>{
 const url='https://www.prnewswire.com/news-releases/services-report.html';
 assert.deepEqual(ismNewswireUrls('ism-services','2026-11',[
 {url,title:'Services PMI at 54%; November 2026 ISM Services PMI Report'},
 {url:url+'old',title:'November 2025 ISM Services PMI Report'},
 {url:url+'mfg',title:'November 2026 ISM Manufacturing PMI Report'},
 {url:'https://example.com/news-releases/a',title:'November 2026 ISM Services PMI Report'},
 ]),[url]);
});
