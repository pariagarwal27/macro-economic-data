"""Paper-informed, revised-data PCE component nowcasting backtest.

All rates are percent per month, not annualized. No target-month PCE data
enter a forecast. Inputs assume same-month CPI/PPI have been released.
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
OUT = ROOT / 'results'
OUT.mkdir(exist_ok=True)
START = '2019-01-01'
WINDOW = 120
ALPHA = 1.0

# Disjoint BEA U20404/U20405 categories. CPI/PPI entries are explicit proxies,
# not claims that broad PCE aggregates have exactly one underlying price source.
# name, BEA line, CPI inputs, additional PPI inputs, excluded from core
GROUPS = [
 ('New vehicles',5,['CUSR0000SETA01'],[],False),
 ('Used vehicles',12,['CUSR0000SETA02'],[],False),
 ('Vehicle parts',20,['CUSR0000SETD','CPIAUCSL'],[],False),
 ('Furnishings',23,['CUSR0000SAH3'],[],False),
 ('Recreational goods',38,['local:us-cpi-recreation-commodities','CUSR0000SEEE01'],[],False),
 ('Other durable goods',62,['CUSR0000SAM1','local:us-cpi-education-commodities','local:us-cpi-other-goods'],[],False),
 ('Food and beverages at home',73,['CUSR0000SAF11','CUSR0000SAF116'],[],True),
 ('Clothing',104,['CPIAPPSL'],[],False),
 ('Energy goods',113,['CUSR0000SETB01','CUSR0000SEHF'],[],True),
 ('Other nondurables',120,['CUSR0000SAM1','local:us-cpi-other-goods','CPILFESL'],[],False),
 ('Tenant housing',154,['CUSR0000SEHA'],[],False),
 ('Owner housing',160,['CUSR0000SEHC'],[],False),
 ('Farm housing',163,['CUSR0000SEHC'],[],False),
 ('Group housing',164,['CUSR0000SEHA'],[],False),
 ('Water and sanitation',166,['CUSR0000SEHG'],[],False),
 ('Electricity',170,['CUSR0000SEHF01'],[],True),
 ('Natural gas',171,['CUSR0000SEHF02'],[],True),
 ('Physicians',174,['CUSR0000SAM2'],['WPU511101'],False),
 ('Dental',175,['CUSR0000SEMD'],[],False),
 ('Home health care',177,['CUSR0000SAM2'],['PCU621610621610'],False),
 ('Medical laboratories',178,['CUSR0000SAM2'],['WPU511101'],False),
 ('Other professional medical',179,['CUSR0000SAM2'],[],False),
 ('Hospitals',183,['CUSR0000SAM2'],['PCU622110622110'],False),
 ('Nursing homes',187,['CUSR0000SAM2'],['PCU6231106231101'],False),
 ('Motor vehicle services',191,['CUSR0000SETD','CUSR0000SAS4'],[],False),
 ('Ground transport',200,['CUSR0000SAS4'],[],False),
 ('Air transport',207,['CUSR0000SAS4'],['PCU481111481111'],False),
 ('Water transport',208,['CUSR0000SAS4'],[],False),
 ('Recreation services',209,['local:us-cpi-recreation-services','CUSR0000SASL2RS'],[],False),
 ('Food services',235,['CUSR0000SEFV'],[],False),
 ('Accommodations',249,['CUSR0000SEHB'],[],False),
 ('Financial services without payment',254,[],[],False),
 ('Bank fees',259,['CUSR0000SAS367'],[],False),
 ('Securities commissions',260,[],['WPU401'],False),
 ('Portfolio management',268,[],['WPU402'],False),
 ('Trust and fiduciary services',269,[],[],False),
 ('Insurance',270,['CUSR0000SAS367'],[],False),
 ('Other services',280,['local:us-cpi-education-services','CUSR0000SAS367','CUSR0000SASL2RS'],[],False),
 ('NPISH final consumption',342,[],[],False),
]


def monthly_growth(series):
    series = series.sort_index().asfreq('MS')
    return series.pct_change(fill_method=None) * 100


def fisher(rates, weights):
    rates, weights = np.asarray(rates, float), np.asarray(weights, float)
    if not np.all(np.isfinite(rates)) or not np.all(np.isfinite(weights)):
        raise ValueError('Fisher inputs must be finite')
    if (weights < 0).any() or weights.sum() <= 0 or (rates <= -100).any():
        raise ValueError('Invalid weights or price relatives')
    weights = weights / weights.sum()
    relatives = 1 + rates / 100
    return float(100 * (np.sqrt((weights @ relatives) / (weights @ (1 / relatives))) - 1))


def bea_table(table):
    rows = json.loads((DATA / f'{table}.json').read_text())['Data']
    frame = pd.DataFrame(rows)
    frame['date'] = pd.to_datetime(frame.TimePeriod.str.replace('M','-') + '-01')
    frame['value'] = pd.to_numeric(frame.DataValue.str.replace(',',''), errors='coerce')
    frame['line'] = frame.LineNumber.astype(int)
    return frame.pivot(index='date', columns='line', values='value').asfreq('MS')


def source_series(name):
    if name.startswith('local:'):
        cached = DATA / (name.replace(':','_') + '.csv')
        if cached.exists():
            frame = pd.read_csv(cached, index_col=0, parse_dates=True)
            return pd.to_numeric(frame.iloc[:,0], errors='coerce').asfreq('MS')
        import sqlite3
        with sqlite3.connect(f'file:{ROOT.parent / "data/macro.db"}?mode=ro', uri=True) as conn:
            rows = conn.execute('SELECT date,raw_value FROM observations WHERE metric_id=? AND is_latest=1 ORDER BY date',
                                (name.split(':',1)[1],)).fetchall()
        series = pd.Series({pd.Timestamp(d): v for d,v in rows}, dtype=float)
        series.to_csv(cached)
    else:
        frame = pd.read_csv(DATA / f'{name}.csv', index_col=0, parse_dates=True)
        series = pd.to_numeric(frame.iloc[:,0], errors='coerce')
    return series.asfreq('MS')


def design(y, x):
    out = x.copy()
    out['lag1'] = y.shift(1)
    out['mean12'] = y.shift(1).rolling(12, min_periods=6).mean()
    # Calendar controls approximate BEA seasonal adjustments of NSA PPI inputs.
    # Their coefficients are estimated solely on preceding months.
    for month in range(2,13):
        out[f'month{month}'] = (out.index.month == month).astype(float)
    return out


def component_forecast(y, x, date, window=WINDOW, features=None):
    if features is None:
        features = design(y, x.reindex(y.index))
    train = features.loc[features.index < date].tail(window)
    target = y.reindex(train.index)
    # An unavailable current-month source is dropped, never filled with future data.
    current = features.loc[date]
    columns = [c for c in features if pd.notna(current[c]) and train[c].notna().sum() >= 48]
    train = train[columns]
    valid = target.notna() & train.notna().all(axis=1)
    train, target = train.loc[valid], target.loc[valid]
    if len(train) < 48:
        value = y.loc[y.index < date].tail(12).mean()
        return float(value)
    a = train.to_numpy(float)
    b = target.to_numpy(float)
    mean, scale = a.mean(0), a.std(0)
    scale[scale < 1e-10] = 1
    a = (a - mean) / scale
    coefficient = np.linalg.solve(a.T @ a + ALPHA * np.eye(a.shape[1]), a.T @ (b - b.mean()))
    return float(b.mean() + ((current[columns].to_numpy(float) - mean) / scale) @ coefficient)


def metrics(frame):
    error = frame.prediction - frame.actual
    return dict(n=len(frame), mae_pp=float(error.abs().mean()),
                rmse_pp=float(np.sqrt((error**2).mean())), bias_pp=float(error.mean()),
                within_005_pct=float((error.abs() <= .05).mean()*100),
                within_010_pct=float((error.abs() <= .10).mean()*100))


def main():
    prices, spend = bea_table('U20404'), bea_table('U20405')
    index = prices.index.intersection(spend.index)
    index = index[(index >= '2001-01-01') & (index <= '2026-10-01')]
    prices, spend = prices.reindex(index), spend.reindex(index)
    lines = [g[1] for g in GROUPS]
    core_lines = [g[1] for g in GROUPS if not g[4]]
    # Reconcile the entire disjoint expenditure partition before fitting anything.
    full_gap = (spend[lines].sum(axis=1) - spend[1]).abs()
    core_gap = (spend[core_lines].sum(axis=1) - spend[374]).abs()
    if full_gap.max() > 100 or core_gap.max() > 100:
        raise ValueError(f'Category partition fails: headline {full_gap.max()}, core {core_gap.max()}')
    rates = prices.apply(monthly_growth)
    all_names = sorted(set(s for g in GROUPS for s in g[2]+g[3]) | {'CPIAUCSL','CPILFESL'})
    levels = {s: source_series(s).reindex(index) for s in all_names}
    sources = pd.DataFrame({s: monthly_growth(v) for s,v in levels.items()}, index=index)
    prices.to_csv(OUT/'bea_price_levels.csv')
    spend.to_csv(OUT/'bea_nominal_spending.csv')
    sources.to_csv(OUT/'source_monthly_rates.csv')
    prepared = {}
    for _,line,cpi,ppi,_ in GROUPS:
        for names in [cpi,cpi+ppi,[]]:
            prepared[(line,tuple(names))] = design(rates[line],sources[names])
    for line,cpi in [(1,'CPIAUCSL'),(374,'CPILFESL')]:
        prepared[(line,(cpi,))] = design(rates[line],sources[[cpi]])
    (OUT/'component_mapping.json').write_text(json.dumps([
        dict(name=g[0],line=g[1],cpi=g[2],ppi=g[3],excluded_from_core=g[4]) for g in GROUPS],indent=2))
    eval_dates = index[index >= START]
    output, components, ledger, skipped = [], [], [], []
    for date in eval_dates:
        # A shared release-availability proxy: both aggregate CPI changes must exist.
        # Exact historical release dates/vintages are not available in these files.
        if sources.loc[date,['CPIAUCSL','CPILFESL']].isna().any() or rates.loc[date,[1,374]].isna().any():
            skipped.append(str(date.date()))
            continue
        variants = {v: [] for v in ['component_cpi','component_cpi_ppi','component_history_only']}
        monthly_cache = {}
        for name,line,cpi,ppi,noncore in GROUPS:
            y = rates[line]
            for variant, names in [('component_cpi',cpi), ('component_cpi_ppi',cpi+ppi),
                                    ('component_history_only',[])]:
                key = (line,tuple(names))
                if key not in monthly_cache:
                    monthly_cache[key] = component_forecast(y, sources[names], date, features=prepared[key])
                pred = monthly_cache[key]
                variants[variant].append(pred)
                if variant == 'component_cpi_ppi':
                    components.append(dict(date=str(date.date()),name=name,line=line,
                        prediction=pred,actual=float(y.loc[date]),
                        lagged_spending=float(spend[line].shift(1).loc[date]),
                        cpi_inputs=';'.join(cpi),ppi_inputs=';'.join(ppi),
                        available_ppi=';'.join(s for s in ppi if pd.notna(sources.loc[date,s]))))
        for target,line,cpi in [('headline',1,'CPIAUCSL'),('core',374,'CPILFESL')]:
            y = rates[line]
            train_y = y.loc[y.index < date]
            predictions = {
                'trailing_12m_mean':float(train_y.tail(12).mean()),
                'last_month':float(train_y.iloc[-1]),
                'aggregate_cpi_bridge':component_forecast(y,sources[[cpi]],date,features=prepared[(line,(cpi,))]),
            }
            mask = np.array([not g[4] or target=='headline' for g in GROUPS])
            weights = spend[lines].shift(1).loc[date].to_numpy(float)[mask]
            for variant, values in variants.items():
                predictions[variant] = fisher(np.array(values)[mask], weights)
            for model,pred in predictions.items():
                actual=float(y.loc[date])
                # YoY nowcast uses observed index at t-1; it is not a 12-month-ahead forecast.
                base=prices[line].shift(12).loc[date]
                prev=prices[line].shift(1).loc[date]
                output.append(dict(date=str(date.date()),target=target,model=model,
                    prediction=pred,actual=actual,error=pred-actual,
                    prediction_yoy=100*(prev*(1+pred/100)/base-1),
                    actual_yoy=100*(prices[line].loc[date]/base-1)))
            ledger.append(dict(date=str(date.date()),target=target,
                latest_training_target=str(train_y.index[-1].date()),
                latest_weight_month=str((date-pd.offsets.MonthBegin()).date()),
                contemporaneous_inputs='CPI/PPI only; latest revised history',
                window_months=WINDOW,ridge_alpha=ALPHA))
        if date.month == 12:
            print('Finished',date.strftime('%Y-%m'),flush=True)
    frame = pd.DataFrame(output)
    frame.to_csv(OUT/'monthly_predictions.csv',index=False)
    pd.DataFrame(components).to_csv(OUT/'component_predictions.csv',index=False)
    pd.DataFrame(ledger).to_csv(OUT/'training_ledger.csv',index=False)
    summary=[]
    periods=[('all',START,'2026-10-01'),('2019','2019-01-01','2019-12-01'),
             ('2020-2022','2020-01-01','2022-12-01'),('2023-onward','2023-01-01','2026-10-01')]
    for label,start,end in periods:
        part=frame[frame.date.between(start,end)]
        for (target,model), group in part.groupby(['target','model']):
            summary.append(dict(period=label,target=target,model=model,**metrics(group)))
    scores=pd.DataFrame(summary)
    scores.to_csv(OUT/'accuracy.csv',index=False)
    metadata=dict(start=frame.date.min(),end=frame.date.max(),groups=len(GROUPS),
        test_start=START,window=WINDOW,alpha=ALPHA,skipped_months=skipped,
        expenditure_partition_max_gap_millions=float(full_gap.max()),
        core_partition_max_gap_millions=float(core_gap.max()),
        evaluation='Pseudo-real-time, latest revised data; post-CPI/PPI availability assumed',
        settings='Chosen before scoring; no test-period hyperparameter selection',
        limitations=['39-category adaptation, not exact Flash PCE replication',
            'Regression bridges approximate detailed mappings and BEA seasonal adjustment',
            'Some broad CPI proxies use the local revised database',
            'Historical release vintages and exact release timestamps not reconstructed',
            'Portfolio-management source methodology changed in September 2026'])
    (OUT/'summary.json').write_text(json.dumps(metadata,indent=2))
    print(scores[scores.period=='all'].to_string(index=False))
    print(json.dumps(metadata,indent=2))


if __name__ == '__main__':
    main()
