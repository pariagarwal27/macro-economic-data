import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import freeze_nfp_shadow as shadow


class FreezeTests(unittest.TestCase):
    def test_all_exported_estimator_probabilities_match(self):
        fixtures=json.loads((Path(__file__).resolve().parents[1]/'contracts/estimator-parity-fixtures.json').read_text())
        for artifact in fixtures:
            for probe in artifact['probes']:
                self.assertAlmostEqual(shadow.evaluate(artifact,probe['values']),probe['probability'],places=12)

    def test_cannot_backdate_prospective_freeze(self):
        with self.assertRaisesRegex(ValueError,'actual generation'):
            shadow.freeze({},dict(as_of='2026-12-03T00:00:00Z'),[],'unused',now='2026-12-04T00:00:00Z')

    def test_missing_evidence_cannot_create_forecast(self):
        artifact=json.loads((Path(__file__).resolve().parents[1]/'results/compact_rebuild_2026-11-18/candidate.json').read_text())
        origin=dict(target_month='2026-11',release_at='2026-12-04T13:30:00Z',as_of='2026-12-03T00:00:00Z',schedule_id='s1',
                    schedule_announced_at='2026-11-01T12:00:00Z',schedule_captured_at='2026-11-01T13:00:00Z')
        with self.assertRaisesRegex(ValueError,'coverage'):
            shadow.freeze(artifact,origin,[],'unused',now=origin['as_of'])


if __name__ == '__main__': unittest.main()
