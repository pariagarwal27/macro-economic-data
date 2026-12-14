"use client";
import { useState } from 'react';
import { US_PPI_COMPONENTS, US_PPI_SERIES } from '@/catalog/us-ppi.mjs';
import { calendarWindow, type ReleaseDriverRow } from '@/lib/release-driver-model';
import { useReleasePeriod } from '@/lib/use-release-period';
import { ReleaseDriverReport, driverMonth } from './ReleaseDriverReport';
import type { UiNode } from './macro-ui-hierarchy';

type Metrics = Record<string, { history: Array<{date:string;value:number}> } | undefined>;
export function PpiReleaseCard({metrics, onComponentOpen, onDisplayTitleChange, initialPeriod, initialCore = false}: {
  metrics: Metrics; onComponentOpen:(id:string)=>void; onDisplayTitleChange?:(title:string)=>void; initialPeriod?:string|null; initialCore?:boolean;
}) {
  const [core,setCore] = useState(initialCore);
  const [mode,setMode] = useState<'mom'|'yoy'>('mom');
  const [group,setGroup] = useState(0);
  const [highlighted,setHighlighted] = useState<string|null>(null);
  const rootId = core ? 'us-ppi-core' : 'us-ppi-final-demand';
  const periods = [...new Set((metrics[rootId]?.history ?? [])
    .filter(point => Number.isFinite(point.value))
    .map(point => point.date.slice(0,7))
    .filter(month => /^\d{4}-(?:0[1-9]|1[0-2])$/.test(month)))].sort().reverse();
  const [period,setPeriod] = useReleasePeriod(periods,initialPeriod);
  // No date-dependent chart/table work until this card's basket is loaded.
  if (!period) return <div className="release-empty">Loading published PPI history…</div>;
  const read = (id:string|undefined,month:string) => (metrics[id ?? '']?.history ?? []).filter(p=>p.date.slice(0,7)===month && Number.isFinite(p.value)).at(-1)?.value ?? null;
  const months = period ? calendarWindow(period) : [];
  const nodes: UiNode[] = [];
  const walk = (items:UiNode[]) => items.forEach(node=>{nodes.push(node);if(node.children)walk(node.children);});
  const allFinal: UiNode[] = [];
  const collect = (items:UiNode[]) => items.forEach(node=>{allFinal.push(node);if(node.children)collect(node.children);});
  collect((US_PPI_COMPONENTS[0]?.children ?? []) as UiNode[]);
  const coreIds=['us-ppi-goods-ex-food-energy','us-ppi-services-ex-trade','us-ppi-final-demand-transport','us-ppi-construction'];
  const primary = core && group===0 ? allFinal.filter(node=>coreIds.includes(node.id)) : (US_PPI_COMPONENTS[group]?.children ?? []) as UiNode[];
  walk(primary);
  const unique = [...new Map(nodes.map(node=>[node.metricId,node])).values()];
  const rows: ReleaseDriverRow[] = unique.map(node=>{
    const id=mode==='mom' ? node.momMetricId : node.metricId;
    const rateHistory=months.map(month=>({period:month,value:read(id,month)}));
    const lastThree=calendarWindow(period,3).map(month=>read(node.momMetricId,month));
    const saar=lastThree.every((v):v is number=>v!=null) ? (Math.pow(lastThree.reduce((x,v)=>x*(1+v/100),1),4)-1)*100 : null;
    return {id:node.id,label:node.label,metricId:node.metricId,classification:'unclassified',weight:null,rate:read(id,period),current:null,previous:null,history:rateHistory,rateHistory,threeMonthSaar:saar};
  });
  const primaryIds=primary.map(node=>node.id);
  const chartRows=rows.filter(row=>primaryIds.includes(row.id));
  const headlineId=mode==='mom'?`${rootId}-mom`:rootId;
  return <ReleaseDriverReport title={core?'Core PPI':'Headline PPI'} displayTitle={core?'Core PPI':'Headline PPI'} onDisplayTitleChange={onDisplayTitleChange}
    period={period} mode={mode} rows={rows} chartRows={chartRows} rateOnly effects={false}
    kpis={[['Headline MoM','us-ppi-final-demand-mom'],['Headline YoY','us-ppi-final-demand'],['Core MoM','us-ppi-core-mom'],['Core YoY','us-ppi-core']].map(([label,id])=>({label,value:read(id,period)}))}
    headlineHistory={months.map(month=>({period:month,value:read(headlineId,month)}))}
    highlighted={highlighted} onHighlight={setHighlighted} onOpen={row=>row.metricId&&onComponentOpen(row.metricId)}
    controls={<>
      <div className="drivers-toggle" role="group" aria-label="PPI basket">{[false,true].map(value=><button key={String(value)} type="button" aria-pressed={core===value} onClick={()=>setCore(value)}>{value?'Core':'Headline'}</button>)}</div>
      <div className="drivers-toggle" role="group" aria-label="PPI measure">{(['mom','yoy'] as const).map(value=><button key={value} type="button" aria-pressed={mode===value} onClick={()=>setMode(value)}>{value==='mom'?'MoM':'YoY'}</button>)}</div>
      <label className="release-period-control">Categories<select aria-label="PPI category group" value={group} onChange={e=>setGroup(Number(e.target.value))}>{US_PPI_COMPONENTS.map((node,index)=><option value={index} key={node.id}>{node.label}</option>)}</select></label>
      <label className="release-period-control">Period<select aria-label="PPI reference month" value={period} onChange={e=>setPeriod(e.target.value)}>{periods.map(month=><option key={month} value={month}>{driverMonth(month)}</option>)}</select></label>
    </>}
    note={`Published BLS PPI component rates. Core excludes foods, energy and trade services. The category groups include final demand, intermediate demand and PCE forecasting inputs. Component rates overlap across aggregates and are not additive contributions. MoM uses seasonally adjusted indexes where BLS publishes them; otherwise the published unadjusted index is used. YoY uses unadjusted indexes. ${US_PPI_SERIES.length} configured series refresh with the PPI release.`}
    noteSource={{label:'BLS PPI',url:'https://www.bls.gov/ppi/'}} />;
}
