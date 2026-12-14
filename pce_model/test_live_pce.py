import unittest
from unittest.mock import patch
import json
import pandas as pd
from live_contract import production_contract
from live_store import connect, capture, snapshot
from live_forecast import assess_readiness, calculate, calculate_provisional


class LivePceTests(unittest.TestCase):
    @staticmethod
    def complete_points():
        from live_contract import source_ids
        contract=production_contract(); target=pd.Timestamp('2026-11-01'); points=[]
        dates=pd.date_range(target-pd.DateOffset(months=72),target,freq='MS')
        def add(sid,date,value,provider,seasonal,unit='index'):
            points.append(dict(series_id=sid,period=str(date.date()),value=value,seasonal=seasonal,unit=unit,provider=provider,source_url='https://example.test/source'))
        for line in [r['line'] for r in contract]+[1,374]:
            for j,date in enumerate(dates[:-1]):add(f'BEA:U20404:{line}',date,100*1.002**j,'BEA','SA')
            add(f'BEA:U20405:{line}',dates[-2],100+line,'BEA','SA','nominal-expenditure-SAAR')
        for sid in source_ids():
            for j,date in enumerate(dates):add('BLS:'+sid,date,100*1.003**j,'BLS','SA' if sid.startswith(('CUSR','WPS')) else 'NSA')
        return points

    def test_contract_resolves_every_component_without_composite_weights(self):
        contract = production_contract()
        self.assertEqual(len(contract), 214)
        self.assertEqual(len({r['line'] for r in contract}), 214)
        for row in contract:
            self.assertIn(row['method'], ['incumbent', 'individual_ar12', 'iw_mean12', 'pooled_ar12', 'iw_ar12'])
            if row['mapping_type'] != 'direct':
                self.assertIsNone(row['source_id'])
            if row['source_id']:
                self.assertTrue(row['source_identity_verified'])
        by_line = {r['line']:r for r in contract}
        self.assertEqual(by_line[184]['source_id'], 'PCU622---622---')
        self.assertEqual(by_line[262]['source_id'], 'PCU5231505231501011')
        self.assertEqual(by_line[269]['source_id'], 'PCU5221105221103')
        self.assertIsNone(by_line[268]['source_id'])
        for line in [54,130,220,221,330,331,332]:
            self.assertIsNone(by_line[line]['source_id'], 'An obsolete/unpublished public source must use its explicit history method')

    def test_capture_registry_and_contract_fingerprint_cover_source_rules(self):
        from live_contract import ROOT,source_ids,model_hash
        from pathlib import Path
        registry=json.loads((ROOT.parent/'src/catalog/pce-live-inputs.json').read_text())
        self.assertEqual(registry['seriesIds'],source_ids())
        original=model_hash();read=Path.read_bytes
        def changed(path):return read(path)+(b' ' if path.name=='component_mapping.json' else b'')
        with patch.object(Path,'read_bytes',changed):self.assertNotEqual(original,model_hash())

    def test_bea_line_identity_and_units_are_locked(self):
        from live_service import validate_bea_row
        row={'LineNumber':'1','SeriesCode':'DPCERG','UNIT_MULT':'0','METRIC_NAME':'Fisher Price Index'}
        validate_bea_row('U20404',row)
        with self.assertRaises(ValueError):validate_bea_row('U20404',{**row,'SeriesCode':'WRONG'})
        with self.assertRaises(ValueError):validate_bea_row('U20404',{**row,'UNIT_MULT':'6'})

    def test_capture_precision_cutoff_idempotency_and_reverted_revision(self):
        with self.subTest('in-memory database'):
            db = connect(':memory:')
            point = dict(series_id='BLS:X',period='2026-11-01',value=123.456789,seasonal='NSA',unit='index',provider='BLS',source_url='https://data.bls.gov/timeseries/X')
            capture(db,[point],'2026-12-10T14:00:00Z','release-poll')
            capture(db,[point],'2026-12-10T14:01:00Z','release-poll')
            self.assertEqual(db.execute('select count(*) from pce_input_snapshots').fetchone()[0],1)
            capture(db,[{**point,'value':124.123456}],'2026-12-10T15:00:00Z','release-poll')
            self.assertEqual(snapshot(db,'2026-12-10T14:30:00Z')[0]['value'],123.456789)
            capture(db,[point],'2026-12-10T16:00:00Z','release-poll')
            self.assertEqual(snapshot(db,'2026-12-10T16:30:00Z')[0]['value'],123.456789)
            self.assertEqual(db.execute('select count(*) from pce_input_snapshots').fetchone()[0],3)
            db.close()

    def test_missing_required_input_blocks_and_optional_input_does_not_count(self):
        result=assess_readiness([], '2026-11-01')
        self.assertFalse(result['ready'])
        self.assertGreater(len(result['missing']),0)
        self.assertTrue(any('BEA' in r['reason'] for r in result['missing']))

    def test_incomplete_snapshot_never_calculates(self):
        with self.assertRaises(ValueError): calculate([], '2026-11-01')

    def test_current_month_source_gaps_can_show_a_provisional_estimate(self):
        points=self.complete_points()
        missing='BLS:PCU621111621111'
        partial=[p for p in points if not(p['series_id']==missing and p['period']=='2026-11-01')]
        result=calculate_provisional(partial,'2026-11-01')
        self.assertFalse(result['readiness']['ready'])
        self.assertEqual(result['readiness']['complete'],213)
        self.assertTrue(pd.notna(result['forecasts']['headline']['printedMom']))
        self.assertTrue(pd.notna(result['forecasts']['core']['printedMom']))
        self.assertEqual(len(result['components']),214)
        self.assertTrue(any(row.get('headlineContributionApprox') is not None for row in result['components']))
        with self.assertRaises(ValueError): calculate_provisional([], '2026-11-01')

    def test_required_month_seasonal_and_optional_source_rules(self):
        points=self.complete_points()
        self.assertTrue(assess_readiness(points,'2026-11-01')['ready'])
        required='BLS:PCU621111621111'
        missing=[p for p in points if not(p['series_id']==required and p['period']=='2026-11-01')]
        self.assertFalse(assess_readiness(missing,'2026-11-01')['ready'])
        wrong=[{**p,'seasonal':'SA'} if p['series_id']==required else p for p in points]
        self.assertFalse(assess_readiness(wrong,'2026-11-01')['ready'])
        optional='BLS:CUUR0000SS45011'
        self.assertTrue(assess_readiness([p for p in points if p['series_id']!=optional],'2026-11-01')['ready'])

    def test_target_bea_values_cannot_change_a_prediction(self):
        points=self.complete_points()
        expected=calculate(points,'2026-11-01')['forecasts']
        injected=[{**p,'period':'2026-11-01','value':99999.12345} for p in points if p['series_id'].startswith('BEA:') and p['period']=='2026-10-01']
        self.assertEqual(calculate(points+injected,'2026-11-01')['forecasts'],expected)

    def test_automatic_completion_idempotency_revision_and_snapshot_freeze(self):
        from live_contract import model_hash
        from live_service import cycle
        db=connect(':memory:');points=self.complete_points();stamp='2026-12-11T10:00:00Z'
        required='BLS:PCU621111621111'
        final=next(p for p in points if p['series_id']==required and p['period']=='2026-11-01')
        capture(db,[p for p in points if p is not final],stamp,'test-release')
        with db:db.execute('INSERT INTO pce_model_checks VALUES(?,?,?)',(model_hash(),stamp,'{"passed":true}'))
        window={'targetMonth':'2026-11-01','releaseAt':'2026-12-23T13:30:00Z'}
        with patch('live_service.seed_training'),patch('live_service.forecast_window',return_value=(window,None)),patch('live_service.utc_now',return_value='2026-12-11T12:00:00Z'):
            provisional=cycle(db,fetch=False)
            self.assertEqual(provisional['state'],'provisional')
            self.assertIsNotNone(provisional['provisional']['result']['forecasts']['headline']['printedMom'])
            capture(db,[final],'2026-12-11T10:01:00Z','test-release')
            self.assertEqual(cycle(db,fetch=False)['state'],'forecast-ready')
            original=db.execute('SELECT inputs_json,result_json FROM pce_forecast_runs').fetchone()
            cycle(db,fetch=False)
            self.assertEqual(db.execute('SELECT count(*) FROM pce_forecast_runs').fetchone()[0],1)
            capture(db,[{**final,'value':final['value']+0.01234567}],'2026-12-11T10:02:00Z','test-revision')
            cycle(db,fetch=False)
            self.assertEqual(db.execute('SELECT count(*) FROM pce_forecast_runs').fetchone()[0],2)
            first=db.execute('SELECT inputs_json,result_json FROM pce_forecast_runs ORDER BY id LIMIT 1').fetchone()
            self.assertEqual(tuple(first),tuple(original))
        db.close()


if __name__=='__main__': unittest.main()
