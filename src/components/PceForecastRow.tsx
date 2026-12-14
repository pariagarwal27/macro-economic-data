'use client';

import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { ChevronDown, ChevronRight, X } from 'lucide-react';
import styles from './PceForecastRow.module.css';

type Estimate = { mom: number; printedMom: number; yoy: number | null; printedYoy: number | null };
type Component = {
  line: number;
  name: string;
  method: string;
  sourceId: string | null;
  sourceDescription?: string;
  mappingType?: string;
  treatment?: string;
  seasonalStatus?: string;
  ready?: boolean;
  reasons?: string[];
  forecastMom?: number;
  sourceMom?: number | null;
  sourceUsedInBridge?: boolean;
  headlineWeight?: number;
  headlineContributionApprox?: number;
};
type Readiness = {
  complete: number;
  total: number;
  components: Component[];
  missing: { line: number; name: string; reason: string }[];
};
type Input = { id: number; series_id: string; period: string; value: number; seasonal: string; captured_at: string;
  published_at?: string | null; capture_kind: string; source_url: string };
type ForecastResult = {
  forecasts: { headline: Estimate; core: Estimate };
  components: Component[];
  readiness: Readiness;
  architecture?: string;
  formula?: string;
  weightBasis?: string;
  limitations?: string;
};
type Run = {
  id: number;
  createdAt: string;
  releaseAt: string;
  modelHash: string;
  inputHash: string;
  inputCount: number;
  inputs: Input[];
  result: ForecastResult;
  outcome?: { headline: { printedMom: number; exactMatch: boolean }; core: { printedMom: number; exactMatch: boolean } } | null;
};
type Provisional = { createdAt: string; inputCount: number; sourceSeriesCount: number; result: ForecastResult };
type Payload = {
  status: {
    state: string;
    targetMonth?: string | null;
    releaseAt?: string | null;
    updatedAt?: string;
    modelId?: string;
    modelHash?: string;
    message?: string;
    readiness?: Readiness;
    provisional?: Provisional;
    captureStates?: { family: string; last_success: string | null; next_attempt: string | null; error: string | null }[];
  };
  run: Run | null;
  history: { id: number; target_month: string; created_at: string; model_id: string }[];
};

const rate = (value?: number | null, digits = 1) => value == null ? '—' : `${value > 0 ? '+' : ''}${value.toFixed(digits)}%`;
const month = (date?: string | null) => date ? new Date(date.slice(0, 7) + '-01T00:00:00Z').toLocaleDateString('en', { month: 'short', year: 'numeric', timeZone: 'UTC' }) : 'Pending';
const time = (date?: string | null) => date ? new Date(date).toLocaleString() : 'Not available';

export function PceForecastRow() {
  const [data, setData] = useState<Payload | null>(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [showAllDrivers, setShowAllDrivers] = useState(false);
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);

  useEffect(() => {
    let disposed = false;
    let pending = false;
    const refresh = async () => {
      if (pending) return;
      pending = true;
      try {
        const response = await fetch(`/api/pce-forecast${selectedRunId ? `?runId=${selectedRunId}` : ''}`, { cache: 'no-store' });
        if (!response.ok) throw new Error('Forecast status is temporarily unavailable.');
        const payload = await response.json() as Payload;
        if (!disposed) { setData(payload); setError(''); }
      } catch { if (!disposed) setError('Forecast status is temporarily unavailable.'); }
      finally { pending = false; }
    };
    void refresh();
    const interval = setInterval(() => { void refresh(); }, 15_000);
    return () => { disposed = true; clearInterval(interval); };
  }, [selectedRunId]);

  useEffect(() => {
    if (!open) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') setOpen(false); };
    window.addEventListener('keydown', escape);
    return () => { document.body.style.overflow = previous; window.removeEventListener('keydown', escape); };
  }, [open]);

  const status = data?.status;
  const run = data?.run;
  const provisional = !run ? status?.provisional : undefined;
  const result = run?.result ?? provisional?.result;
  const forecasts = result?.forecasts;
  const readiness = run?.result.readiness ?? status?.readiness ?? provisional?.result.readiness;
  const components = result?.components ?? readiness?.components ?? [];
  const ready = readiness?.complete ?? components.filter(row => row.ready !== false).length;
  const total = readiness?.total ?? components.length;
  const label = error
    ? 'Status unavailable'
    : run?.outcome
      ? 'Official result available'
      : run
        ? 'Final estimate · all inputs'
        : provisional
          ? `Provisional · ${ready}/${total}`
          : readiness
            ? `Preparing · ${readiness.complete}/${readiness.total}`
            : 'Preparing inputs';
  const drivers = components
    .filter(row => row.headlineContributionApprox != null && Number.isFinite(row.headlineContributionApprox))
    .sort((a, b) => Math.abs(b.headlineContributionApprox!) - Math.abs(a.headlineContributionApprox!));
  const maxContribution = Math.max(0.00001, ...drivers.map(row => Math.abs(row.headlineContributionApprox!)));
  const pp = (value?: number) => value == null ? '—' : `${value > 0 ? '+' : ''}${value.toFixed(4)} pp`;
  const visibleDrivers = showAllDrivers ? drivers : drivers.slice(0, 12);
  const rows = components
    .filter(row => `${row.name} ${row.line} ${row.sourceId ?? ''} ${row.sourceDescription ?? ''}`.toLowerCase().includes(search.toLowerCase()))
    .sort((a, b) => Math.abs(b.headlineContributionApprox ?? 0) - Math.abs(a.headlineContributionApprox ?? 0));
  const sourceName = (row: Component) => row.sourceDescription || row.sourceId || 'Historical PCE';
  const sourceSeriesCount = new Set(components.flatMap(row => row.sourceId ? [row.sourceId] : [])).size;
  const inputCount = provisional?.inputCount ?? run?.inputCount;
  const updatedAt = provisional?.createdAt ?? run?.createdAt ?? status?.updatedAt;
  const missing = readiness?.missing ?? [];

  return <>
    <section className={styles.preview} aria-label="PCE forecast summary">
      <div className={styles.previewHeading}>
        <div><span className={styles.eyebrow}>US · MODEL ESTIMATE</span><h3>PCE forecast <span>· {month(status?.targetMonth)}</span></h3></div>
        <span className={styles.status}>{label}</span>
      </div>
      <div className={styles.previewValues}>
        <div><span>Headline · MoM</span><strong>{rate(forecasts?.headline.printedMom)}</strong></div>
        <div><span>Core · MoM</span><strong>{rate(forecasts?.core.printedMom)}</strong></div>
        <div><span>Categories ready</span><strong>{ready}<small> / {total || '—'}</small></strong></div>
      </div>
      <progress aria-label="Forecast input readiness" value={ready} max={total || 1} />
      <div className={styles.previewFooter}>
        <span>{provisional ? 'Provisional estimate updates as official inputs arrive' : missing.length ? `${missing.length} categories awaiting inputs` : run ? `Updated ${time(run.createdAt)}` : 'Preparing inputs'}</span>
        <button type="button" onClick={() => setOpen(true)}>View forecast drivers <ChevronRight size={15} /></button>
      </div>
      {error && <p role="status">{error}</p>}
    </section>

    {open && createPortal(
      <div className={styles.overlay} onClick={event => { if (event.target === event.currentTarget) setOpen(false); }}>
        <section className={styles.dialog} role="dialog" aria-modal="true" aria-label="PCE forecast details">
          <header className={styles.header}>
            <div><span className={styles.eyebrow}>US · MODEL ESTIMATE</span><h2>PCE forecast · {month(status?.targetMonth)}</h2><span className={styles.status}>{label}</span></div>
            <button type="button" aria-label="Close PCE forecast details" autoFocus onClick={() => setOpen(false)}><X size={22} /></button>
          </header>

          <div className={styles.kpis}>
            {(['headline', 'core'] as const).flatMap(target => (['Mom', 'Yoy'] as const).map(measure =>
              <div key={target + measure}>
                <span>{target === 'headline' ? 'Headline' : 'Core'} {measure === 'Mom' ? 'MoM' : 'YoY'}</span>
                <strong>{rate(forecasts?.[target][measure === 'Mom' ? 'printedMom' : 'printedYoy'])}</strong>
                {run?.outcome && measure === 'Mom' && <small>BEA actual {rate(run.outcome[target].printedMom)}</small>}
              </div>
            ))}
          </div>

          <div className={styles.body}>
            <section className={styles.drivers} aria-label="Largest PCE forecast contributions">
              <div className={styles.sectionHeading}>
                <h3>Largest category contributions <small>{Math.min(12, drivers.length)} of {drivers.length}</small></h3>
                <span>Headline MoM · percentage points</span>
              </div>
              {visibleDrivers.length ? <div className={styles.driverList} data-expanded={showAllDrivers}>
                {visibleDrivers.map(row => <div className={styles.driver} key={row.line}>
                  <span title={row.name}>{row.name}</span>
                  <div className={styles.track} aria-label={`${row.name}: ${pp(row.headlineContributionApprox)}`}>
                    <i data-negative={row.headlineContributionApprox! < 0} style={{ width: `${Math.abs(row.headlineContributionApprox!) / maxContribution * 50}%` }} />
                  </div>
                  <b>{pp(row.headlineContributionApprox)}</b>
                </div>)}
              </div> : <div className={styles.waiting}>
                <strong>{provisional ? 'Provisional estimate unavailable' : `${ready} of ${total} categories ready`}</strong>
                <span>{status?.message ?? `${total - ready} categories awaiting inputs`}</span>
              </div>}
              {drivers.length > 12 && <button className={styles.driverMore} type="button" aria-expanded={showAllDrivers} onClick={() => setShowAllDrivers(value => !value)}>
                {showAllDrivers ? 'Show top 12 only' : `See all ${drivers.length} category contributions`}
                {showAllDrivers ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
              </button>}
            </section>

            <div className={styles.facts}>
              <span>Categories ready <b>{ready} / {total}</b></span>
              <span>Unique source series <b>{sourceSeriesCount}</b></span>
              {inputCount != null && <span>Snapshot observations <b>{inputCount.toLocaleString()}</b></span>}
              <span>BEA release <b>{time(status?.releaseAt)}</b></span>
              <span>Updated <b>{time(updatedAt)}</b></span>
            </div>

            {missing.length > 0 && <details className={styles.disclosure}>
              <summary><span>Awaiting source inputs</span><b>{missing.length} categories</b><ChevronRight size={16} /></summary>
              <div className={styles.missingList}>{missing.map((row, index) => <div key={`${row.line}-${index}`}><b>{row.name}</b><span>{row.reason}</span></div>)}</div>
            </details>}

            <details className={styles.disclosure}>
              <summary><span>All forecast inputs</span><b>{components.length} categories</b><ChevronRight size={16} /></summary>
              <section className={styles.components}>
                <div className={styles.tableHeading}>
                  <span>Current source, estimate, weight and contribution for each category</span>
                  <input placeholder="Search category or source" aria-label="Find PCE forecast category" value={search} onChange={event => setSearch(event.target.value)} />
                </div>
                <div className={styles.tableWrap}>
                  <table>
                    <colgroup><col /><col /><col /><col /><col /><col /><col /></colgroup>
                    <thead><tr><th>Indicator / category</th><th>Source</th><th>Source MoM</th><th>Forecast MoM</th><th>Weight</th><th>Contribution</th><th>Status</th></tr></thead>
                    <tbody>{rows.map(row => <tr key={row.line}>
                      <th scope="row" title={row.name}>{row.name}</th>
                      <td title={row.sourceId ?? undefined}>{sourceName(row)}</td>
                      <td>{rate(row.sourceMom, 3)}</td>
                      <td>{rate(row.forecastMom, 3)}</td>
                      <td>{row.headlineWeight == null ? '—' : `${(row.headlineWeight * 100).toFixed(2)}%`}</td>
                      <td className={styles.contribution}>{pp(row.headlineContributionApprox)}</td>
                      <td><span className={styles.rowStatus} data-waiting={row.ready === false}>{row.ready === false ? 'Provisional' : row.forecastMom == null ? 'Ready' : 'Estimated'}</span></td>
                    </tr>)}</tbody>
                  </table>
                </div>
              </section>
            </details>

            {data && data.history.length > 0 && <label className={styles.history}>Forecast vintage
              <select aria-label="Forecast vintage" value={selectedRunId ?? ''} onChange={event => setSelectedRunId(event.target.value ? Number(event.target.value) : null)}>
                <option value="">Latest forecast</option>
                {data.history.map(item => <option key={item.id} value={item.id}>{month(item.target_month)} · {time(item.created_at)}</option>)}
              </select>
            </label>}
          </div>
        </section>
      </div>, document.body)}
  </>;
}
