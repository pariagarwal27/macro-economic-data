import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import nfp_input_contract as c

ORIGIN = dict(target_month='2026-11', release_at='2026-12-04T13:30:00Z',
              as_of='2026-12-04T01:00:00Z', schedule_id='schedule-v1',
              schedule_announced_at='2026-11-01T12:00:00Z',schedule_captured_at='2026-11-01T13:00:00Z')


def observation(feature='current_consensus', **kwargs):
    return dict(feature=feature, value=100000, units='jobs', reference_month='2026-11',
                published_at='2026-12-03T12:00:00Z', captured_at='2026-12-03T13:00:00Z',
                source_url='https://example.org/source', source_sha256='a' * 64, vintage='first',
                verification=dict(verifier='manual-attestation-v1', operator='test-operator',
                                  verified_at='2026-12-03T14:00:00Z',
                                  check_results={k:True for k in ['series','period','units','publication','extraction']},
                                  binding=dict(feature=feature,value=100000,units='jobs',reference_month='2026-11',
                                               source_sha256='a'*64,published_at='2026-12-03T12:00:00Z')),
                **kwargs)


class InputContractTests(unittest.TestCase):
    def test_cutoff_dst_and_naive_timestamp(self):
        self.assertEqual(c.cutoff_for_release(ORIGIN['release_at']).isoformat(), '2026-12-04T01:00:00+00:00')
        self.assertEqual(c.cutoff_for_release('2026-07-02T12:30:00Z').isoformat(), '2026-07-02T00:00:00+00:00')
        with self.assertRaises(ValueError): c.cutoff_for_release('2026-12-04T13:30:00')

    def test_units_late_capture_and_unknown_verification(self):
        result = c.build_snapshot(ORIGIN, [observation()])
        self.assertEqual(result['values']['current_consensus'], 100)
        late = {**observation(), 'captured_at': '2026-12-04T01:00:01Z'}
        self.assertIsNone(c.build_snapshot(ORIGIN, [late])['values']['current_consensus'])
        unknown = {**observation(), 'verification': None}
        self.assertIsNone(c.build_snapshot(ORIGIN, [unknown])['values']['current_consensus'])
        self.assertEqual(c.build_snapshot(ORIGIN, [unknown], 'conditional')['values']['current_consensus'], 100)
        self.assertFalse(c.build_snapshot(ORIGIN, [unknown], 'conditional')['ready'])

    def test_wrong_target_stale_services_and_zero(self):
        wrong = {**observation(), 'reference_month': '2026-10'}
        self.assertIsNone(c.build_snapshot(ORIGIN, [wrong])['values']['current_consensus'])
        services = {**observation(), 'feature': 'ism_services_employment_latest', 'units': 'index',
                    'value': 0, 'reference_month': '2026-10'}
        services['verification']['binding'].update(feature=services['feature'],units='index',value=0,reference_month='2026-10')
        snap = c.build_snapshot(ORIGIN, [observation(), services])
        self.assertEqual(snap['values']['ism_services_employment_latest'], 0)
        self.assertEqual(snap['ages']['ism_services_employment_latest'], 1)
        self.assertIsNone(snap['values']['adp_vs_consensus'])

    def test_release_closed_schedule_identity_and_attestation_time(self):
        with self.assertRaises(ValueError):
            c.build_snapshot({**ORIGIN, 'as_of': ORIGIN['release_at']}, [])
        a = c.build_snapshot(ORIGIN, [observation()])
        b = c.build_snapshot({**ORIGIN, 'schedule_id': 'schedule-v2'}, [observation()])
        self.assertNotEqual(a['snapshot_id'], b['snapshot_id'])
        late = observation()
        late['verification']['verified_at'] = '2026-12-04T01:01:00Z'
        self.assertIsNone(c.build_snapshot(ORIGIN, [late])['values']['current_consensus'])

    def test_arbitrary_verifier_and_mismatched_attestation_fail(self):
        unknown=observation(); unknown['verification']['verifier']='unregistered'
        self.assertIsNone(c.build_snapshot(ORIGIN,[unknown])['values']['current_consensus'])
        changed={**observation(),'value':200000}
        self.assertIsNone(c.build_snapshot(ORIGIN,[changed])['values']['current_consensus'])
        with self.assertRaises(ValueError):
            c.build_snapshot({**ORIGIN,'schedule_captured_at':'2026-12-04T02:00:00Z'},[])


if __name__ == '__main__': unittest.main()
