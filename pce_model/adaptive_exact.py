"""Adaptive exact-hit decision layer; tuning remains entirely before 2019."""
import json
import hashlib
import numpy as np
import pandas as pd
from exact_pce import ROOT,OUT,generate_calibration_forecasts,policy_candidates,decide,rounded_bin


def choose_expert(decisions,actuals,current,window,baseline_bonus):
    """Choose an expert from past realized exact hits, without current outcome."""
    if len(decisions)==0:return int(current[0]),0
    history=np.asarray(decisions)[-window:];actuals=np.asarray(actuals)[-window:]
    hits=(history==actuals[:,None]).sum(axis=0).astype(float)
    hits[0]+=baseline_bonus
    # Equal hit scores prefer baseline and then the fixed expert-library order.
    chosen=int(np.argmax(hits))
    return int(current[chosen]),chosen


def main():
    pre=generate_calibration_forecasts()
    old=pd.read_csv(ROOT/'detailed_results/monthly_predictions.csv')
    old=old[old.model=='detailed_statistical_bridge'][['date','target','prediction','actual']]
    full=pd.concat([pre,old],ignore_index=True);full.date=pd.to_datetime(full.date)
    policies=policy_candidates();records=[];selection={};validation=[]
    # Fixed 12 candidate meta-policies. Test-period outcomes never select these.
    settings=[dict(window=w,baseline_bonus=b) for w in [60,36,24,12] for b in [1.0,.5,0.0]]
    expert_rows=[]
    for target in ['core','headline']:
        h=full[full.target==target].set_index('date').sort_index()
        predictions=np.array([[decide(h,float(row.prediction),date,policy) for policy in policies]
            for date,row in h.iterrows()])
        actual=np.array([rounded_bin(v) for v in h.actual]);dates=h.index
        expert_rows.extend(dict(date=str(date.date()),target=target,config_id=k,
            prediction_bin=int(predictions[i,k]),actual_bin=int(actual[i]))
            for i,date in enumerate(dates) for k in range(len(policies)))
        val_positions=np.where((dates>='2016-01-01')&(dates<'2019-01-01'))[0]
        for config_id,setting in enumerate(settings):
            result=[choose_expert(predictions[:i],actual[:i],predictions[i],**setting)[0] for i in val_positions]
            correct=int(np.equal(result,actual[val_positions]).sum())
            validation.append(dict(target=target,config_id=config_id,**setting,n=len(result),correct=correct,
                accuracy_pct=correct/len(result)*100,
                mean_bin_distance=float(np.abs(np.array(result)-actual[val_positions]).mean())))
        scores=[r for r in validation if r['target']==target]
        best=min(scores,key=lambda r:(-r['correct'],r['mean_bin_distance'],r['config_id']))
        selection[target]=dict(config_id=best['config_id'],settings=settings[best['config_id']],
            validation_correct=best['correct'],validation_n=best['n'],
            validation_baseline_correct=int(np.equal(predictions[val_positions,0],actual[val_positions]).sum()))
    # Save the full pre-2019 selection before computing its later-period scores.
    (OUT/'adaptive_locked_selection.json').write_text(json.dumps(selection,indent=2))
    pd.DataFrame(validation).to_csv(OUT/'adaptive_validation_scores.csv',index=False)
    experts=pd.DataFrame(expert_rows);experts.to_csv(OUT/'expert_decisions.csv',index=False)
    for target in ['core','headline']:
        h=full[full.target==target].set_index('date').sort_index()
        e=experts[experts.target==target].pivot(index='date',columns='config_id',values='prediction_bin')
        predictions=e.to_numpy();actual=np.array([rounded_bin(v) for v in h.actual]);dates=h.index
        setting=selection[target]['settings']
        for i,date in enumerate(dates):
            if date<pd.Timestamp('2019-01-01'):continue
            new,chosen=choose_expert(predictions[:i],actual[:i],predictions[i],**setting)
            base=int(predictions[i,0]);truth=int(actual[i])
            records.append(dict(date=str(date.date()),target=target,base_prediction=float(h.prediction.iloc[i]),
                actual=float(h.actual.iloc[i]),actual_print=truth/10,baseline_print=base/10,
                optimized_print=new/10,baseline_correct=base==truth,optimized_correct=new==truth,
                changed=base!=new,selected_expert=chosen,expert_policy=json.dumps(policies[chosen],sort_keys=True),
                latest_used_outcome=str(dates[i-1].date()),**setting))
    result=pd.DataFrame(records);result.to_csv(OUT/'adaptive_monthly_predictions.csv',index=False)
    (OUT/'adaptive_code_hash.json').write_text(json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest()
        for p in [ROOT/'exact_pce.py',ROOT/'adaptive_exact.py',OUT/'adaptive_locked_selection.json']},indent=2))
    print('LOCKED ADAPTIVE SELECTION',json.dumps(selection,indent=2))
    for target,g in result.groupby('target'):
        print(target,'baseline',int(g.baseline_correct.sum()),'adaptive',int(g.optimized_correct.sum()),'n',len(g),flush=True)


if __name__=='__main__':main()
