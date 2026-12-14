import unittest
import numpy as np
import pandas as pd
from backtest import bea_table
from detailed_sources import build_detailed_mapping
from detailed_flash import direct_forecast, signed_fisher, forecast_month


class DetailedFlashTests(unittest.TestCase):
    def test_detailed_partition_reconciles_both_targets(self):
        mapping=build_detailed_mapping()
        self.assertGreater(len(mapping),200)
        spending=bea_table('U20405').loc['2009':]
        prices=bea_table('U20404')
        self.assertTrue(all(r['line'] in prices for r in mapping))
        for target in [1,374]:
            rows=[r for r in mapping if target==1 or not r['excluded_from_core']]
            total=sum(spending[r['line']]*r['sign'] for r in rows)
            self.assertLess((total-spending[target]).abs().max(),30)

    def test_direct_mapping_is_identity_when_prices_match(self):
        idx=pd.date_range('2007-01-01',periods=200,freq='MS')
        x=pd.Series(np.sin(np.arange(200))*.1+.2,index=idx)
        self.assertAlmostEqual(direct_forecast(x,x,idx[-1]),x.iloc[-1])

    def test_direct_correction_ignores_future_target_and_source(self):
        idx=pd.date_range('2007-01-01',periods=200,freq='MS')
        x=pd.Series(np.sin(np.arange(200))*.1+.2,index=idx)
        y=x+.05
        before=direct_forecast(y,x,idx[150])
        y.loc[idx[150]:]=999
        x.loc[idx[151]:]=999
        after=direct_forecast(y,x,idx[150])
        self.assertAlmostEqual(before,after)
        self.assertAlmostEqual(before,x.loc[idx[150]]+.05)

    def test_signed_fisher_preserves_common_inflation(self):
        self.assertAlmostEqual(signed_fisher([.2,.2,.2],[100,30,-10]),.2,places=10)

    def synthetic_inputs(self):
        idx=pd.date_range('2007-01-01',periods=200,freq='MS')
        x=pd.Series(np.sin(np.arange(200))*.1+.2,index=idx)
        mapping=[dict(line=10,sign=1,candidate_sources=['SA','NSA'],excluded_from_core=False)]
        return idx,mapping,pd.DataFrame({10:x+.05}),pd.DataFrame({10:100.0},index=idx),{'SA':x.copy(),'NSA':x.copy()+.01}

    def test_complete_forecast_ignores_current_future_pce_and_spending(self):
        idx,mapping,rates,spend,inputs=self.synthetic_inputs();date=idx[150]
        before=forecast_month(mapping,rates,spend,inputs,date)[0]
        rates.loc[date:]=999
        spend.loc[date:]=1e9
        for source in inputs:inputs[source].loc[idx[151]:]=999
        after=forecast_month(mapping,rates,spend,inputs,date)[0]
        self.assertEqual(before,after)

    def test_missing_sa_uses_nsa_then_univariate_without_future_backfill(self):
        idx,mapping,rates,spend,inputs=self.synthetic_inputs();date=idx[150]
        inputs['SA'].loc[date]=np.nan
        pred,details,_=forecast_month(mapping,rates,spend,inputs,date)
        self.assertEqual(details[0]['source'],'NSA')
        inputs['NSA'].loc[date]=np.nan
        pred,details,_=forecast_month(mapping,rates,spend,inputs,date)
        self.assertEqual(details[0]['source'],'univariate')
        self.assertTrue(all(np.isfinite(v) for v in pred['core'].values()))


if __name__=='__main__':unittest.main()
