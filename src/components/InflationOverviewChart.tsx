"use client";

import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { COUNTRY_META } from "@/catalog/hierarchy";
import { filterHistoryByYearRange, filterHistoryToTrailing12Months } from "@/lib/history-range";
import { buildOverviewInflationSeries, OVERVIEW_INFLATION_SERIES, overviewAxisDomain, type OverviewInflationMode, type OverviewPayload } from "@/lib/overview-data";
import { getNiceTicks, getTickPrecision } from "@/lib/chart-axis";
import { HistoryChartViewport } from "./HistoryChartViewport";


const color = (region: string) => `var(--country-${region.toLowerCase()})`;

export function InflationOverviewChart({ payload, loading, onShowExpectations }: { payload: OverviewPayload; loading: boolean; onShowExpectations: () => void }) {
  const [mode, setMode] = useState<OverviewInflationMode>("yoy");
  const [showHeadline, setShowHeadline] = useState(true);
  const [showCore, setShowCore] = useState(false);
  const allData = useMemo(() => buildOverviewInflationSeries(payload, mode), [payload, mode]);
  const series = OVERVIEW_INFLATION_SERIES.filter(item => item.kind === "headline" ? showHeadline : showCore);
  const plotSeries = mode === "yoy"
    ? series.flatMap(item => [
        { ...item, measure: "yoy" as const, label: "YoY" },
        ...(item.region === "US" || item.region === "UK" || item.region === "EA" ? [{ ...item, key: `${item.key}3m3m`, measure: "three-month" as const, label: item.region === "US" ? "3m/3m SAAR" : "3m/3m SAAR (estimated)" }] : []),
      ])
    : series.map(item => ({ ...item, measure: "yoy" as const, label: "MoM" }));
  const axisFor = (item: typeof plotSeries[number]) => item.measure === "three-month" ? "right" : "left";
  const hasSelection = showHeadline || showCore;

  return <figure className="overview-chart overview-chart-inflation" aria-labelledby="overview-chart-inflation">
    <figcaption className="overview-chart-heading">
      <div><h2 id="overview-chart-inflation">Inflation</h2><p>CPI (US, UK) · HICP (Euro Area)</p></div>
      <div className="overview-chart-legend" aria-label="Selected inflation series">
        {series.map(item => <span key={item.key}><i className={item.kind === "core" ? "is-core" : ""} style={{ borderColor: color(item.region), background: item.kind === "core" ? "transparent" : color(item.region) }} aria-hidden="true" />{COUNTRY_META[item.region].name} · {item.metricLabel}</span>)}
      </div>
    </figcaption>
    <div className="overview-inflation-controls">
      <div className="overview-inflation-series" role="group" aria-label="Inflation measures">
        <label><input type="checkbox" checked={showHeadline} onChange={event => setShowHeadline(event.target.checked)} />Headline</label>
        <label><input type="checkbox" checked={showCore} onChange={event => setShowCore(event.target.checked)} />Core</label>
        <button type="button" className="overview-inflation-expectations-link" onClick={onShowExpectations}>Inflation expectations →</button>
      </div>
      <div className="overview-inflation-period" role="group" aria-label="Inflation change period">
        <button type="button" aria-pressed={mode === "yoy"} onClick={() => setMode("yoy")}>YoY</button>
        <button type="button" aria-pressed={mode === "mom"} onClick={() => setMode("mom")}>MoM</button>
      </div>
    </div>
    <HistoryChartViewport dates={allData.map(point => point.period)} label="Inflation comparison" height={400}>
      {(_plotWidth, fromYear, toYear, isDefaultWindow) => {
        const data = isDefaultWindow ? filterHistoryToTrailing12Months(allData) : filterHistoryByYearRange(allData, fromYear, toYear);
        if (loading) return <div className="overview-chart-empty">Loading published observations…</div>;
        if (!hasSelection) return <div className="overview-chart-empty">Select Headline or Core to plot inflation.</div>;
        const valuesFor = (axis: string) => data.flatMap(point => plotSeries.filter(item => axisFor(item) === axis).map(item => point[item.key]).filter((value): value is number => typeof value === "number" && Number.isFinite(value)));
        const leftValues = valuesFor("left");
        const rightValues = valuesFor("right");
        const leftTicks = getNiceTicks(leftValues.length ? leftValues : [0, 1], 8, 0.05);
        const rightTicks = getNiceTicks(rightValues.length ? rightValues : [0, 1], 10, 0.05);
        const showRightAxis = rightValues.length > 0;
        if (!leftValues.length && !rightValues.length) return <div className="overview-chart-empty">No published observations available for this period.</div>;
        return <div className="inflation-combined-chart">
          <div className="inflation-axis-labels"><span>Left: {mode === "yoy" ? "YoY inflation (%)" : "Month-on-month change (%)"}</span>{showRightAxis && <span>Right: 3m/3m SAAR (%)</span>}</div>
          <div className="overview-chart-plot">
            <ResponsiveContainer width="100%" height="100%" minWidth={0}>
              <LineChart data={data} margin={{ top: 10, right: 0, bottom: 2, left: 0 }} accessibilityLayer>
                <CartesianGrid yAxisId="left" vertical={false} stroke="var(--line)" strokeDasharray="2 4" />
                <XAxis dataKey="label" tick={{ fill: "var(--muted)", fontSize: 10 }} tickLine={false} axisLine={{ stroke: "var(--line)" }} minTickGap={24} height={28} />
                <YAxis yAxisId="left" domain={overviewAxisDomain(leftTicks)} ticks={leftTicks} allowDataOverflow tick={{ fill: "var(--muted)", fontSize: 10 }} tickLine={false} axisLine={false} width={48} tickFormatter={value => `${Number(value).toFixed(Math.max(1, getTickPrecision(leftTicks)))}%`} />
                {showRightAxis && <YAxis yAxisId="right" orientation="right" domain={overviewAxisDomain(rightTicks)} ticks={rightTicks} allowDataOverflow tick={{ fill: "var(--muted)", fontSize: 10 }} tickLine={false} axisLine={false} width={48} tickFormatter={value => `${Number(value).toFixed(Math.max(1, getTickPrecision(rightTicks)))}%`} />}
                <Tooltip cursor={{ stroke: "var(--line-strong)", strokeWidth: 1, strokeDasharray: "4 3" }} filterNull={false} content={({ active, payload: tooltipPayload, label }) => {
                  if (!active || !tooltipPayload?.length) return null;
                  const point = tooltipPayload[0]?.payload;
                  return <div className="inflation-paired-tooltip">
                    <strong className="inflation-paired-tooltip-period">{label}</strong>
                    <div className="inflation-paired-tooltip-head"><span>Indicator</span><span>{mode === "yoy" ? "YoY · L" : "MoM · L"}</span>{mode === "yoy" && <span>SAAR · R</span>}</div>
                    {series.map(item => {
                      const format = (key: string) => typeof point?.[key] === "number" && Number.isFinite(point[key]) ? `${point[key].toFixed(1)}%` : "—";
                      return <div className="inflation-paired-tooltip-row" key={item.key}><span><i style={{ background: color(item.region) }} />{COUNTRY_META[item.region].name} · {item.metricLabel}</span><b>{format(item.key)}</b>{mode === "yoy" && <b>{format(`${item.key}3m3m`)} R</b>}</div>;
                    })}
                    {mode === "yoy" && <small>L: YoY · R: SAAR (UK/Euro Area estimated)</small>}
                  </div>;
                }} />
                {plotSeries.map(item => <Line key={item.key} yAxisId={axisFor(item)} dataKey={item.key} name={`${COUNTRY_META[item.region].name} · ${item.metricLabel} · ${item.label}`} type="linear" stroke={color(item.region)} strokeWidth={item.kind === "core" ? 1.8 : 2.2} strokeDasharray={item.measure === "three-month" ? item.kind === "core" ? "6 3 2 3" : "2 4" : item.kind === "core" ? "6 4" : undefined} dot={{ r: item.measure === "three-month" ? 1.5 : 2.5, strokeWidth: 0, fill: color(item.region) }} activeDot={{ r: 5, stroke: "var(--panel)", strokeWidth: 2 }} connectNulls={false} isAnimationActive={false} />)}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>;

      }}
    </HistoryChartViewport>
    <p className="overview-chart-note">US three-month trends use seasonally adjusted CPI index growth, annualized. UK and Euro Area use the same estimated seasonal adjustment and annualization as the country tabs (five prior years of monthly rates). Missing observations remain gaps. Solid: headline YoY · dashed: core YoY · dotted: three-month trend. Both axes scale to the visible observations.</p>
  </figure>;
}
