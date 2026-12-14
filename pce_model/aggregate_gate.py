"""Aggregate exact-accuracy retention gate; past forecast outcomes only."""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
from backtest import bea_table
from detailed_flash import signed_fisher
from component_select import one_decimal

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'aggregate_gate_results'
GROUPS=[[180,181],[224],[301],[334]]


def choose_configuration(predictions,actual,pos,window=60):
    if pos<window:return 0
    p=predictions[pos-window:pos];a=actual[pos-window:pos]
    printed=np.array([one_decimal(v) for v in p.ravel()]).reshape(p.shape)
    truth=np.array([one_decimal(v) for v in a.ravel()]).reshape(a.shape)
    correct=printed==truth[:,None,:]
    core=correct[:,:,0].sum(axis=0);head=correct[:,:,1].sum(axis=0)
    both=correct.all(axis=2).sum(axis=0)
    eligible=[k for k in range(predictions.shape[1]) if core[k]>=core[0] and head[k]>=head[0] and both[k]>=both[0]]
    return max(eligible,key=lambda k:(int(both[k]),int(core[k]+head[k]),-int(k).bit_count(),-k))


def main():
    OUT.mkdir(exist_ok=True)
    mapping=json.loads((ROOT/'detailed_results/component_mapping.json').read_text());lines=[r['line'] for r in mapping]
    names={r['line']:r['name'] for r in mapping}
    spend=bea_table('U20405');w=spend[lines].shift(1).mul([r['sign'] for r in mapping],axis=1)
    base=pd.read_csv(ROOT/'detailed_results/component_predictions.csv').set_index(['date','line']).statistical
    correction=pd.read_csv(ROOT/'revised_results/component_changes.csv').set_index(['date','line']).source_cleanup;base.loc[correction.index]=correction
    selected=pd.read_csv(ROOT/'component_selection_results/selected_component_predictions.csv').set_index(['date','line']).prediction
    common=base.index.intersection(selected.index);base.loc[common]=selected.loc[common]
    changed=pd.read_csv(ROOT/'service_gap_results/selection_ledger.csv').set_index(['date','line']).prediction
    current=pd.read_csv(ROOT/'component_selection_results/scored_predictions.csv');current=current[current.model=='component_selected']
    dates=sorted(current.date.unique());actual=np.zeros((len(dates),2));pred=np.zeros((len(dates),16,2))
    counterfactual=[];component_diagnostics=[]
    for t,date in enumerate(dates):
        original=np.array([base.loc[(date,l)] for l in lines])
        for j,target in enumerate(['core','headline']):
            a=current[(current.date==date)&(current.target==target)].iloc[0];actual[t,j]=a.actual
            mask=np.array([target=='headline' or not r['excluded_from_core'] for r in mapping]);weights=w.loc[date].to_numpy()[mask]
            for config in range(16):
                values=original.copy()
                for bit,group in enumerate(GROUPS):
                    if config&(1<<bit):
                        for line in group:values[lines.index(line)]=changed.loc[(date,line)]
                value=signed_fisher(values[mask],weights);pred[t,config,j]=value
                counterfactual.append(dict(date=date,target=target,configuration=config,prediction=value,actual=a.actual))
            np.testing.assert_allclose(pred[t,0,j],a.prediction,rtol=0,atol=1e-10)
            for line in [180,181,224,301,334]:
                values=original.copy();values[lines.index(line)]=changed.loc[(date,line)]
                value=signed_fisher(values[mask],weights)
                component_diagnostics.append(dict(date=date,target=target,line=line,name=names[line],prediction=value,
                    baseline_prediction=a.prediction,actual=a.actual,
                    baseline_correct=one_decimal(a.prediction)==one_decimal(a.actual),
                    changed_correct=one_decimal(value)==one_decimal(a.actual)))
    predictions=[];ledger=[]
    for t,date in enumerate(dates):
        config=choose_configuration(pred,actual,t)
        ledger.append(dict(date=date,configuration=config,changed_groups=';'.join(str(GROUPS[b]) for b in range(4) if config&(1<<b)),
            validation_start=dates[t-60] if t>=60 else None,validation_end=dates[t-1] if t>=60 else None,
            action='rolling_exact_gate' if t>=60 else 'baseline_warmup'))
        for j,target in enumerate(['core','headline']):
            for model,value in [('aggregate_gate',pred[t,config,j]),('component_selected',pred[t,0,j]),('previous_all_gaps',pred[t,15,j])]:
                predictions.append(dict(date=date,target=target,model=model,prediction=value,actual=actual[t,j],
                    correct=one_decimal(value)==one_decimal(actual[t,j])))
    scored=pd.DataFrame(predictions);accuracy=[];both=[];pair_rows=[]
    for (target,model),g in scored.groupby(['target','model']):
        accuracy.append(dict(target=target,model=model,correct=int(g.correct.sum()),n=len(g),exact_accuracy_pct=100*g.correct.mean(),
            mae_pp=float((g.prediction-g.actual).abs().mean())))
        if model=='aggregate_gate':
            old=scored[(scored.target==target)&(scored.model=='component_selected')]
            pair=g.merge(old,on=['date','target'],suffixes=('_new','_old'))
            pair_rows.append(dict(target=target,rescued=int((pair.correct_new&~pair.correct_old).sum()),spoiled=int((~pair.correct_new&pair.correct_old).sum())))
    for model,g in scored.groupby('model'):
        b=g.pivot(index='date',columns='target',values='correct').all(axis=1)
        both.append(dict(model=model,correct=int(b.sum()),n=len(b),exact_accuracy_pct=100*b.mean()))
    diag=pd.DataFrame(component_diagnostics);diagnostics=[]
    for (line,target),g in diag.groupby(['line','target']):
        diagnostics.append(dict(line=line,name=names[line],target=target,
            rescued=int((g.changed_correct&~g.baseline_correct).sum()),spoiled=int((~g.changed_correct&g.baseline_correct).sum()),
            delta_mae_pp=float((g.prediction-g.actual).abs().mean()-(g.baseline_prediction-g.actual).abs().mean())))
    scored.to_csv(OUT/'scored_predictions.csv',index=False)
    pd.DataFrame(counterfactual).to_csv(OUT/'configuration_forecasts.csv',index=False)
    diag.to_csv(OUT/'single_category_months.csv',index=False)
    for name,data in [('accuracy',accuracy),('both_correct',both),('paired_comparison',pair_rows),('selection_ledger',ledger),('category_diagnosis',diagnostics)]:pd.DataFrame(data).to_csv(OUT/f'{name}.csv',index=False)
    active=scored[(scored.date>=dates[60])].groupby(['target','model']).agg(correct=('correct','sum'),n=('correct','size')).reset_index()
    active.to_csv(OUT/'adaptive_period_accuracy.csv',index=False)
    report='Aggregate retention gate\n\n'+pd.DataFrame(accuracy).to_string(index=False)+'\n\nBoth correct\n'+pd.DataFrame(both).to_string(index=False)
    report+='\n\nSingle-category diagnostic changes\n'+pd.DataFrame(diagnostics).to_string(index=False)
    report+='\n\nAdaptive period only\n'+active.to_string(index=False)
    report+='\n\nRoot cause: component squared error is not exact aggregate rounding loss; changing components alters cancellation against other model errors. '
    report+='Correction: treat baseline as a full aggregate candidate; past60 scored-month validation rejects any configuration with worse core, headline or joint accuracy; ties favor fewer changed groups. '
    report+='All16 configurations are fixed combinations of four named groups, not fitted test offsets. Warmup retains baseline until2024. One configuration serves both targets. '
    report+='No scored-period-wide best configuration is deployed. Diagnosis and new architecture were informed by the reused benchmark, so this is not untouched out-of-sample evidence. '
    report+='Data are latest revised histories, not original release vintages. X13/foreign blend specifications remain research adaptations.\n'
    (OUT/'report.txt').write_text(report,encoding='utf-8')
    files=[Path(__file__),ROOT/'aggregate_gate_plan.json',ROOT/'service_gap_results/selection_ledger.csv',ROOT/'component_selection_results/scored_predictions.csv']
    (OUT/'input_hashes.json').write_text(json.dumps({str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files},indent=2))
    print(pd.DataFrame(accuracy).to_string(index=False));print(pd.DataFrame(both).to_string(index=False));print('Active configurations',pd.DataFrame(ledger).configuration.value_counts().to_dict())


if __name__=='__main__':main()
