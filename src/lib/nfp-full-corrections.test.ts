import assert from 'node:assert/strict';
import test from 'node:test';
import fixtures from '../../nfp_model/results/full_direction_replay_inputs.json';
import { applyFullNfpCorrections } from './nfp-full-corrections';
import artifact from '../../nfp_model/results/full_direction_corrections.json';
import { forecastNfpDirectionForRelease, nfpDirectionReadiness } from './nfp-direction-live-model';
import { predictNfpDirection } from './nfp-live-model';
import type { NfpModelRelease } from './nfp-live-model';
import { nfpArtifactHash } from './nfp-artifact-hash';

test('artifact identity survives JSON property reordering by the production bundler',()=>{
  assert.equal(nfpArtifactHash({a:1,b:{c:2,d:[3,4]}}),nfpArtifactHash({b:{d:[3,4],c:2},a:1}));
  assert.notEqual(nfpArtifactHash({a:1}),nfpArtifactHash({a:2}));
});

test('shared live correction scorer reproduces every historical stage and 43/58', () => {
  let correct=0;
  for (const row of fixtures) {
    const result=applyFullNfpCorrections({targetMonth:row.month,releaseAt:row.releaseDate+'T13:30:00Z',
      asOf:row.releaseDate+'T00:00:00Z',baseScore:row.baseScore,features:row.features,adp:row.adp});
    assert.equal(result.votes,row.votes,row.month+' votes');
    for (const stage of ['rolling','filtered','corrected','majority_call','fixed'] as const)
      assert.equal(result.stages[stage],row.expected[stage],row.month+' '+stage);
    if(result.direction===row.actual) correct++;
  }
  assert.equal(fixtures.length,58);
  assert.equal(correct,43);
});

test('changing current and future outcomes cannot change an earlier prediction',()=>{
  const row=fixtures[30];
  const input={targetMonth:row.month,releaseAt:row.releaseDate+'T13:30:00Z',
    asOf:row.releaseDate+'T00:00:00Z',baseScore:row.baseScore,features:row.features,adp:row.adp};
  const before=applyFullNfpCorrections(input);
  const changed=artifact.history.filter(r=>r.month>=row.month);
  const paired=artifact.pairedHistory.filter(r=>r.month>=row.month);
  try {
    changed.forEach(r=>r.beat=!r.beat);paired.forEach(r=>r.beat=!r.beat);
    assert.deepEqual(applyFullNfpCorrections(input),before);
  } finally {changed.forEach(r=>r.beat=!r.beat);paired.forEach(r=>r.beat=!r.beat);}
});

test('future forecast wrapper executes the full scorer on live-built features',()=>{
  const input={targetMonth:'2026-11',releaseAt:'2026-12-04T13:30:00Z',asOf:'2026-12-03T12:00:00Z',
    releases:[],calendarEvents:[],adpIndustry:null};
  const snapshot=forecastNfpDirectionForRelease(input);
  const expected=applyFullNfpCorrections({...input,features:snapshot.inputs,
    baseScore:predictNfpDirection(snapshot.inputs).probabilityBeat,adp:null,
    recentBeatRate:snapshot.inputs.prior_outcome_beat_rate_12});
  assert.deepEqual(snapshot.correctionTrace,expected);
  assert.equal(snapshot.directionCall,null,'missing inputs must block the published call');
  assert.equal(nfpDirectionReadiness().artifactCompatible,true);
});

test('complete future inputs publish a full-model call and reject a late ADP capture',()=>{
  const releases:NfpModelRelease[]=[];
  for(let offset=-36;offset<0;offset++) {
    const period=new Date(Date.UTC(2026,10+offset,1)).toISOString().slice(0,10);
    const published=new Date(Date.UTC(2026,11+offset,5)).toISOString();
    const values:Record<string,number>={'us-nfp':100+offset%7,'us-adp-change':80+offset,
      'us-private-payrolls':100000+offset*100,'us-avg-workweek':34.5,
      'us-jolts-openings':7000+offset*10,'us-jolts-hires':3,'us-jolts-quits':2,
      'us-jolts-layoffs':1,'us-payrolls-level':150000,'us-jolts-total-separations-rate':3,
      'us-ism-manufacturing-pmi':50,'us-ism-services-pmi':52,
      'us-ism-manufacturing-employment':49+offset%3,'us-ism-services-employment':51+offset%3,
      'nfp-sector-leisure':10,'nfp-sector-financial':5};
    for(const [metricId,value] of Object.entries(values)) releases.push({metricId,periodDate:period,
      releasedAt:published,value,expectedValue:metricId==='us-nfp'||metricId==='us-adp-change'?90:null});
  }
  for(let week=0;week<20;week++) {
    const date=new Date(Date.UTC(2026,6,10+7*week)).toISOString();
    for(const [metricId,value] of [['us-initial-claims',210000+week*100],['us-continuing-claims',1800000+week*1000]] as const)
      releases.push({metricId,periodDate:date.slice(0,10),releasedAt:date,value});
  }
  releases.push({metricId:'us-adp-change',periodDate:'2026-11-01',releasedAt:'2026-12-02T13:15:00Z',value:80,expectedValue:90});
  const input={targetMonth:'2026-11',releaseAt:'2026-12-04T13:30:00Z',asOf:'2026-12-03T12:00:00Z',releases,
    calendarEvents:[{metricId:'us-nfp',source:'investing',releasedAt:'2026-12-04T13:30:00Z',
      importedAt:'2026-12-01T12:00:00Z',forecast:100000}],
    adpIndustry:{period:'2026-11',releaseDate:'2026-12-02',capturedAt:'2026-12-02T14:00:00Z',
      sourceUrl:'https://mediacenter.adp.com/example',sourceSha256:'a'.repeat(64),values:{
        natural_resources_mining:1000,construction:1000,manufacturing:1000,trade_transportation_utilities:1000,
        information:1000,financial_activities:1000,professional_business_services:1000,
        education_health_services:1000,leisure_hospitality:1000,other_services:1000}}};
  const result=forecastNfpDirectionForRelease(input);
  assert.equal(result.status,'experimental',JSON.stringify({coverage:result.featureCount,inputs:result.inputs}));
  assert.equal(result.directionCall,result.correctionTrace!.direction.toLowerCase());
  const sameDay=forecastNfpDirectionForRelease({...input,asOf:'2026-12-02T15:00:00Z'});
  assert.equal(sameDay.status,'experimental','ADP captured after publication is usable on its release day');
  const late=forecastNfpDirectionForRelease({...input,adpIndustry:{...input.adpIndustry,capturedAt:'2026-12-04T14:00:00Z'}});
  assert.equal(late.directionCall,null);
  assert.equal(late.adpIndustry,null);
});
