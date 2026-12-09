import assert from 'node:assert/strict';
import test from 'node:test';
import {renderToStaticMarkup} from 'react-dom/server';
import {NfpPredictionRow} from './NfpPredictionRow';
import type {NfpCalendarPrediction} from '../lib/nfp-calendar-prediction';
const prediction:NfpCalendarPrediction={targetMonth:'2026-11',releaseAt:'2026-12-04T13:30:00Z',asOf:'2026-12-03T13:30:00Z',
 direction:'beat',consensusK:90,estimateJobs:112402,lower80Jobs:-10033,upper80Jobs:234836,numericDirection:'beat',
 disagreement:false,claimsReady:true,servicesReady:false,featureCount:53,featureTotal:56,maeK:66.565,consensusMaeK:65.242,backtestMonths:33};
test('sidebar retains prediction and estimate through consensus',()=>{
 const html=renderToStaticMarkup(<NfpPredictionRow prediction={prediction}/>);
 for(const text of ['NFP prediction','Beat consensus','Experimental estimate','+112k','Consensus +90k'])assert.ok(html.includes(text),text);
 assert.ok(!html.includes('74.1% accurate estimate'));
});
test('missing number is waiting, never formatted as zero',()=>{
 const html=renderToStaticMarkup(<NfpPredictionRow prediction={{...prediction,estimateJobs:null}}/>);
 assert.ok(html.includes('Awaiting estimate'));assert.ok(!html.includes('+0k'));
});

test('updated pre-release forecast is labeled separately from the frozen forecast',()=>{
 const html=renderToStaticMarkup(<NfpPredictionRow prediction={{...prediction,servicesReady:true,forecastMode:'updated-pre-release'}}/>);
 assert.ok(html.includes('Updated pre-release forecast'));
 assert.ok(!html.includes('Forecast saved before latest ISM data'));
});

test('weak labor evidence and failed numeric validation are visible within the compact card',()=>{
 const html=renderToStaticMarkup(<NfpPredictionRow prediction={{...prediction,directionCaution:true,numericStatus:'no-demonstrated-edge',estimateJobs:null}}/>);
 assert.ok(html.includes('Tentative beat consensus'));assert.ok(html.includes('No validated estimate'));
 assert.ok(!html.includes('+112k'));
});
