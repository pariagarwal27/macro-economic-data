import type {NfpCalendarPrediction} from '../lib/nfp-calendar-prediction';

function jobs(value:number){return `${value>0?'+':''}${Math.round(value/1000).toLocaleString('en-GB')}k`;}
function stamp(value:string){return new Date(value).toLocaleString('en-GB',{
 timeZone:'Europe/London',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',hour12:false,timeZoneName:'short'});}
function cutoffStamp(value:string){return new Date(value).toLocaleString('en-US',{
 timeZone:'America/New_York',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',hour12:false,timeZoneName:'short'});}
export function NfpPredictionRow({prediction:p}:{prediction:NfpCalendarPrediction}){
 const month=new Date(p.targetMonth+'-01T12:00:00Z').toLocaleDateString('en-GB',{month:'long',year:'numeric',timeZone:'UTC'});
 return <section className="nfp-calendar-prediction" aria-label="NFP prediction">
  <div className="nfp-calendar-eyebrow"><span>MODEL OUTLOOK</span><span>Experimental</span></div>
  <h3>NFP prediction</h3>
  {p.forecastMode==='updated-pre-release'?<p className="nfp-calendar-meta">Updated pre-release forecast</p>:p.inputsThrough&&<p className="nfp-calendar-meta">Inputs through {cutoffStamp(p.inputsThrough)} · previous New York day</p>}
  <p className="nfp-calendar-meta">{month} · Release {stamp(p.releaseAt)}</p>
  <div className="nfp-calendar-direction">{p.direction==='beat'?(p.directionCaution?'↗ Tentative beat consensus':'↗ Beat consensus'):p.direction==='miss'?(p.directionCaution?'↘ Tentative miss':'↘ At or below consensus'):'Awaiting inputs'}</div>
  <div className="nfp-calendar-estimate"><span>Experimental estimate</span><strong title={p.numericStatus==='no-demonstrated-edge'?'The numeric model has not beaten the consensus error benchmark.':undefined}>{p.numericStatus==='no-demonstrated-edge'?'No validated estimate':p.estimateJobs==null?'Awaiting estimate':jobs(p.estimateJobs)}</strong></div>
  <p className="nfp-calendar-meta">Consensus {p.consensusK==null?'unavailable':jobs(p.consensusK*1000)}</p>
 </section>;
}
