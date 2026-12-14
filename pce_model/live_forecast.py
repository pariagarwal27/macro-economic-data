"""Network-free calculation from a captured input snapshot."""
import json
import hashlib
import numpy as np
import pandas as pd
from live_contract import production_contract, model_hash, MODEL_ID, ROOT
from backtest import design, monthly_growth
from exact_pce import fast_forecast
from revised_pce import micro_panel, EXCLUDED_POOL, source_override
from detailed_flash import signed_fisher, load_input
from component_select import one_decimal


def frame_snapshot(points, target):
    # Enforce the cutoff structurally: target-month BEA data never enter a frame.
    start=pd.Timestamp(target)-pd.DateOffset(months=144)
    idx=pd.date_range(start,pd.Timestamp(target),freq='MS')
    values={}
    for point in points:
        sid=point['series_id']
        if sid.startswith('BEA:') and point['period']>=target: continue
        values.setdefault(sid,{})[pd.Timestamp(point['period'])]=point['value']
    return pd.DataFrame({sid:pd.Series(data) for sid,data in values.items()},index=idx)


def assess_readiness(points, target):
    contract=production_contract(); frame=frame_snapshot(points,target)
    previous=str((pd.Timestamp(target)-pd.DateOffset(months=1)).date())
    missing=[]; components=[]
    point_map={(p['series_id'],p['period']):p for p in points}
    for row in contract:
        line=row['line']; reasons=[]; price=f'BEA:U20404:{line}'; spend=f'BEA:U20405:{line}'
        for sid in [price,spend]:
            point=point_map.get((sid,previous))
            if point is None: reasons.append(f'Missing prior-month BEA {"price" if sid==price else "expenditure"}: {sid}')
            elif point['seasonal']!='SA' or point['provider']!='BEA': reasons.append(f'Invalid BEA metadata: {sid}')
        if price not in frame or monthly_growth(frame[price]).loc[:previous].notna().sum()<48:
            reasons.append('Fewer than 48 captured historical BEA monthly changes')
        if row['method']!='incumbent' and price in frame:
            needed=26 if row['method'].startswith('iw_') else 14
            if frame[price].loc[:previous].tail(needed).isna().any():reasons.append(f'Historical method requires {needed} consecutive prior BEA price levels')
        if row['source_id']:
            selected=next((sid for sid in row['source_options'] if all((f'BLS:{sid}',period) in point_map for period in [target,previous])),row['source_id'])
            sid='BLS:'+selected
            seasonal='SA' if selected.startswith(('CUSR','WPS')) else 'NSA'
            for period in [target,previous]:
                point=point_map.get((sid,period))
                if point is None: reasons.append(f'Missing {sid} index for {period}')
                elif point['seasonal']!=seasonal or point['unit']!='index' or point['provider']!='BLS':
                    reasons.append(f'Wrong seasonal status, unit or provider: {sid}')
                elif point['value']<=0: reasons.append(f'Nonpositive source index: {sid}')
        record={'line':line,'name':row['name'],'method':row['method'],'sourceId':selected if row['source_id'] else None,
            'mappingType':row['mapping_type'],'sourceDescription':row['source'],'seasonalStatus':seasonal if row['source_id'] else row['seasonal_status'],
            'treatment':row['treatment'],'ready':not reasons,'reasons':reasons}
        current=point_map.get(('BLS:'+selected,target)) if row['source_id'] else None
        comparison=point_map.get(('BLS:'+selected,previous)) if row['source_id'] else None
        record['sourceIndex']=current['value'] if current else None
        record['sourceCapturedAt']=current['captured_at'] if current and 'captured_at' in current else None
        record['sourceMom']=(current['value']/comparison['value']-1)*100 if current and comparison and comparison['value']>0 else None
        components.append(record)
        missing.extend({'line':line,'name':row['name'],'reason':reason} for reason in reasons)
    return {'ready':not missing,'complete':sum(r['ready'] for r in components),'total':len(contract),'missing':missing,'components':components}


def calculate_frames(contract, prices, spending, source_levels, target):
    target=pd.Timestamp(target); prices=prices.loc[:target]
    first=prices.loc[prices.index<target].dropna(how='all').index.min()
    prices=prices.loc[first:target]; spending=spending.reindex(prices.index)
    idx=prices.index; pos=idx.get_loc(target); lines=[r['line'] for r in contract]
    # Remove target outcomes, including when called for historical replay.
    prices=prices.copy(); prices.loc[prices.index>=target]=np.nan
    rates=prices.apply(monthly_growth); matrix=rates[lines].to_numpy()
    pool=np.array([line not in EXCLUDED_POOL for line in lines]); candidates={}
    for suffix,ar in [('mean12',False),('ar12',True)]:
        combined,_,individual,pooled=micro_panel(matrix,pool,ar,return_parts=True)
        candidates.update({f'iw_{suffix}':combined,f'individual_{suffix}':individual,f'pooled_{suffix}':pooled})
    details=[]; predictions=[]
    for j,row in enumerate(contract):
        sid=row['source_id']; y=rates[row['line']]; x=pd.DataFrame(index=idx)
        if sid:
            x[sid]=monthly_growth(source_levels[sid]).reindex(idx)
        features=design(y,x).to_numpy()
        method=row['method']
        value=fast_forecast(y.to_numpy(),features,pos) if method=='incumbent' else candidates[method][pos,j]
        if not np.isfinite(value): raise ValueError(f"Historical method is not estimable for component {row['line']}")
        weight=float(spending[row['line']].iloc[pos-1])*row['sign']
        if not np.isfinite(weight): raise ValueError('Missing lagged expenditure weight')
        predictions.append(float(value))
        usable_source=bool(sid and np.isfinite(features[pos,0]) and np.isfinite(features[max(0,pos-120):pos,0]).sum()>=48)
        source_index=source_levels[sid].loc[target] if sid and sid in source_levels else np.nan
        source_mom=x[sid].loc[target] if sid else np.nan
        details.append({'line':row['line'],'name':row['name'],'sourceId':sid,'mappingType':row.get('mapping_type'),
            'sourceDescription':row.get('source'),'method':method,'sourceUsedInBridge':usable_source,
            'treatment':row.get('treatment'),'seasonalStatus':row.get('seasonal_status'),'sign':row['sign'],
            'excludedFromCore':row['excluded_from_core'],'forecastMom':float(value),'laggedExpenditure':weight,
            'sourceIndex':float(source_index) if np.isfinite(source_index) else None,
            'sourceMom':float(source_mom) if np.isfinite(source_mom) else None})
    forecasts={}
    for label,aggregate in [('headline',1),('core',374)]:
        mask=np.array([label=='headline' or not r['excluded_from_core'] for r in contract])
        weights=np.array([d['laggedExpenditure'] for d in details])[mask]
        value=signed_fisher(np.array(predictions)[mask],weights)
        yoy=None
        year_ago=target-pd.DateOffset(months=12)
        if aggregate in prices and year_ago in prices.index:
            prev=prices[aggregate].iloc[pos-1]; old=prices.loc[year_ago,aggregate]
            if np.isfinite(prev) and np.isfinite(old) and old>0: yoy=float((prev*(1+value/100)/old-1)*100)
        forecasts[label]={'mom':value,'printedMom':one_decimal(value)/10,'yoy':yoy,'printedYoy':None if yoy is None else one_decimal(yoy)/10}
        total=float(weights.sum())
        for row,include in zip(details,mask):
            if include:
                row[label+'Weight']=row['laggedExpenditure']/total
                row[label+'ContributionApprox']=row[label+'Weight']*row['forecastMom']
    return {'forecasts':forecasts,'components':details,'formula':'100 × (sqrt(Σ wᵢ(1+rᵢ/100) / Σ wᵢ/(1+rᵢ/100)) − 1)',
        'weightBasis':'Signed prior-month BEA U20405 expenditure shares, normalized separately for headline and core. Contributions shown are linear approximations; Fisher aggregation is nonlinear.',
        'architecture':'Retained component methods, 120-month ridge bridges (penalty 1), lagged component growth, trailing mean and calendar controls; selected 12-month individual/pooled models and inverse-error combinations; signed Fisher aggregation.',
        'limitations':'Audited current source regime is a versioned extension, not an exact author replication. BEA seasonal adjustments are approximated with fitted calendar controls. No live accuracy is established by revised-data backtests.'}


def _calculate(points,target,readiness):
    frame=frame_snapshot(points,target); contract=production_contract()
    selected={row['line']:row for row in readiness['components']}
    for row in contract:
        row['source_id']=selected[row['line']]['sourceId']
        row['seasonal_status']=selected[row['line']]['seasonalStatus']
    prices=pd.DataFrame({r['line']:frame[f"BEA:U20404:{r['line']}"] for r in contract})
    for aggregate in [1,374]:
        if f'BEA:U20404:{aggregate}' in frame: prices[aggregate]=frame[f'BEA:U20404:{aggregate}']
    spend=pd.DataFrame({r['line']:frame[f"BEA:U20405:{r['line']}"] for r in contract})
    sources={sid:frame['BLS:'+sid] for sid in {r['source_id'] for r in contract if r['source_id']}}
    result=calculate_frames(contract,prices,spend,sources,target)
    result.update(modelId=MODEL_ID,modelHash=model_hash(),targetMonth=target,readiness=readiness)
    return result


def calculate(points,target):
    readiness=assess_readiness(points,target)
    if not readiness['ready']: raise ValueError('Required input contract is incomplete')
    return _calculate(points,target,readiness)


def calculate_provisional(points,target):
    """Estimate from the retained component model while only current-month BLS inputs are pending.

    The bridge drops an unavailable current-month source feature and estimates that component
    from its prior history. Missing BEA weights/history, stale prior observations, or invalid
    source metadata still block this estimate.
    """
    readiness=assess_readiness(points,target)
    if not readiness['ready']:
        allowed_suffix=f'index for {target}'
        if not readiness['missing'] or any(
            not item['reason'].startswith('Missing BLS:') or not item['reason'].endswith(allowed_suffix)
            for item in readiness['missing']
        ):
            raise ValueError('Required model history or prior-month inputs are incomplete')
    return _calculate(points,target,readiness)


def replay_check():
    """Independent numerical replay of the frozen retained model, before live source changes."""
    from backtest import bea_table
    original=json.loads((ROOT/'detailed_results/component_mapping.json').read_text())
    choices=json.loads((ROOT/'component_selection_results/locked_selection.json').read_text())['methods']
    prices=bea_table('U20404').loc['2001-01-01':]; spending=bea_table('U20405').reindex(prices.index)
    baseline=pd.read_csv(ROOT/'detailed_results/component_predictions.csv').set_index(['date','line']).statistical
    corrections=pd.read_csv(ROOT/'revised_results/component_changes.csv').set_index(['date','line']).source_cleanup
    baseline.loc[corrections.index]=corrections
    chosen=pd.read_csv(ROOT/'component_selection_results/selected_component_predictions.csv').set_index(['date','line']).prediction
    common=baseline.index.intersection(chosen.index); baseline.loc[common]=chosen.loc[common]
    aggregates=pd.read_csv(ROOT/'component_selection_results/scored_predictions.csv')
    max_error=0.; checked=0
    for date in ['2019-01-01','2023-01-01','2026-10-01']:
        rows=[]; inputs={}
        for source_row in original:
            row=dict(source_row); line=row['line']; row['method']=choices.get(str(line),'incumbent')
            override=source_override(line,date); options=[override] if override and override!='HISTORY' else row['candidate_sources']
            sid=None
            if override!='HISTORY':
                for option in options:
                    path=ROOT/'data'/f'BLS_{option}.csv'
                    if option in ['PCU622---622---','PCU5221105221103']:
                        level=pd.read_csv(path,index_col=0,parse_dates=True).iloc[:,0].reindex(prices.index)
                    else:
                        path=ROOT/'data'/(f'BLS_{option}.csv' if row['kind']=='CPI' else f'{option}.csv')
                        if not path.exists(): continue
                        level=pd.read_csv(path,index_col=0,parse_dates=True).iloc[:,0].reindex(prices.index)
                    if pd.notna(monthly_growth(level).loc[date]): sid=option;inputs[sid]=level;break
            row['source_id']=sid; rows.append(row)
        result=calculate_frames(rows,prices,spending,inputs,date)
        for detail in result['components']:
            error=abs(detail['forecastMom']-baseline.loc[(date,detail['line'])]);max_error=max(max_error,error);checked+=1
        for label in ['headline','core']:
            old=aggregates[(aggregates.model=='component_selected')&(aggregates.target==label)&(aggregates.date==date)].iloc[0].prediction
            error=abs(result['forecasts'][label]['mom']-old);max_error=max(max_error,error);checked+=1
    if max_error>1e-9: raise ValueError(f'Forecast adapter replay differs from retained model: {max_error}')
    return {'passed':True,'checks':checked,'maxAbsoluteError':max_error,'dates':['2019-01-01','2023-01-01','2026-10-01'],
        'scope':'Retained historical source regime. Audited live regime has a distinct model hash and does not inherit the historical accuracy.'}
