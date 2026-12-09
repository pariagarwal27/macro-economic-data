"""Export fitted correction parameters and causal training history for the TS scorer.

Replay states contain fitted parameters, never current/future target answers.
Historical base LightGBM scores remain the original walk-forward scores.
"""
import json
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit, logit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import RobustScaler
from sklearn.linear_model import LogisticRegression
from rebuild_nfp_direction import ROOT, prepare_history, training_rows

ANALOG = ['consensus_vs_trend', 'adp_vs_consensus', 'ism_services_employment_latest',
          'initial_claims_4week_change', 'continuing_claims_4week_change']
AGREEMENT = ['current_consensus', 'initial_claims_4week_change', 'continuing_claims_4week_change', 'votes']

def clean(value):
    if isinstance(value, dict): return {k: clean(v) for k,v in value.items()}
    if isinstance(value, list): return [clean(v) for v in value]
    if isinstance(value, (float,np.floating)) and not np.isfinite(value): return None
    if isinstance(value, np.generic): return value.item()
    return value

def agreement_fit(train):
    if len(train) < 12: return None
    center = train[AGREEMENT].median().fillna(0)
    scale = (train[AGREEMENT].quantile(.75)-train[AGREEMENT].quantile(.25)).replace(0,1).fillna(1)
    z = ((train[AGREEMENT].fillna(center)-center)/scale).fillna(0).clip(-3,3)
    x = np.column_stack([np.ones(len(train)),z])
    y = (train.actual == 'Beat').to_numpy(float)
    offset = logit(train.frozen_beat_score.clip(.001,.999).to_numpy())
    def objective(beta):
        scores = offset+x@beta
        return np.logaddexp(0,scores).sum()-y@scores+2*beta@beta, x.T@(expit(scores)-y)+4*beta
    fit = minimize(objective,np.zeros(5),jac=True,method='L-BFGS-B')
    if not fit.success: raise RuntimeError(fit.message)
    return dict(center=center.tolist(),scale=scale.tolist(),coefficients=fit.x.tolist())

def main():
    history,*_ = prepare_history(ROOT/'data/databases/nfp_new.sqlite3')
    saved = pd.read_csv(ROOT/'results/later_adp_breadth_correction.csv').sort_values('releaseDate')
    first_override = saved[saved.rolling != saved.frozen].iloc[0]
    origin = history[history.target_month == first_override.month].iloc[0]
    train = training_rows(history,origin).dropna(subset=ANALOG[-2:])
    claims = make_pipeline(RobustScaler(),LogisticRegression(C=1))
    claims.fit(train[ANALOG[-2:]],train.target_actual <= train.current_consensus)
    claims_artifact = dict(center=claims[0].center_.tolist(),scale=claims[0].scale_.tolist(),
        coefficients=claims[1].coef_[0].tolist(),intercept=float(claims[1].intercept_[0]))
    states=[]
    fixtures=[]
    for _,row in saved.iterrows():
        prior=saved[saved.releaseDate < row.releaseDate]
        states.append(dict(before=row.releaseDate,agreement=agreement_fit(prior[prior.agreement])))
        h=history[history.target_month==row.month].iloc[0]
        fixtures.append(dict(month=row.month,releaseDate=row.releaseDate,baseScore=row.frozen_beat_score,
            features={c:h[c] for c in ANALOG+['current_consensus']},
            adp=[row.breadth,row.cyclical_k,row.private_minus_consensus_k],
            expected={c:row[c] for c in ['rolling','filtered','corrected','majority_call','fixed']},
            actual=row.actual,votes=int(row.votes)))
    states.append(dict(before='future',agreement=agreement_fit(saved[saved.agreement])))
    ledger=history[history.target_actual.notna() & history.current_consensus.notna()]
    history_records=[dict(month=r.target_month,releaseDate=r.release_date,
        features={c:r[c] for c in ANALOG},beat=bool(r.target_actual>r.current_consensus)) for _,r in ledger.iterrows()]
    paired=[dict(month=r.month,releaseDate=r.releaseDate,votes=int(r.votes),
        baseBeat=r.frozen=='Beat',beat=r.actual=='Beat') for _,r in saved.iterrows()]
    artifact=dict(version='nfp-full-corrections-v1',analogFeatures=ANALOG,agreementFeatures=AGREEMENT,
        claims=claims_artifact,states=states,history=history_records,pairedHistory=paired,
        adpStartMonth='2024-01',trainingEnd=saved.releaseDate.max(),
        note='Conditional historical vintages; replay uses original chronological LightGBM scores. Frozen final agreement parameters are used after trainingEnd.')
    (ROOT/'results/full_direction_corrections.json').write_text(json.dumps(clean(artifact),indent=2)+'\n')
    (ROOT/'results/full_direction_replay_inputs.json').write_text(json.dumps(clean(fixtures),indent=2)+'\n')
    print('Exported correction states:',len(states),'history:',len(history_records),'replay:',len(fixtures))

if __name__=='__main__': main()
