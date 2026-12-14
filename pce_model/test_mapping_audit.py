import unittest
from mapping_audit import build_audited_mapping


class MappingAuditTests(unittest.TestCase):
    def test_no_composite_is_labeled_single_direct_series(self):
        rows=build_audited_mapping()
        for row in rows:
            if row['mapping_type']=='composite':
                self.assertIsNone(row['source_id'],row['name'])
                self.assertTrue(row['components'],row['name'])

    def test_sensitive_categories_use_correct_source_types(self):
        d={r['line']:r for r in build_audited_mapping()}
        self.assertEqual(len(d),214)
        self.assertEqual(d[268]['mapping_type'],'implicit')
        self.assertIsNone(d[268]['source_id'])
        self.assertEqual(d[342]['mapping_type'],'implicit')
        self.assertEqual(d[178]['mapping_type'],'composite')
        self.assertEqual(d[269]['source_id'],'PCU5221105221103')
        self.assertEqual(d[269]['mapping_type'],'direct')
        self.assertTrue(d[269]['source_identity_verified'])
        self.assertEqual(d[184]['source_id'],'PCU622---622---')
        self.assertEqual(d[262]['source_id'],'PCU5231505231501011')

    def test_all_categories_have_evidence_and_separate_forecast_treatment(self):
        for row in build_audited_mapping():
            self.assertTrue(row['source_reference'])
            self.assertIn('forecast_treatment',row)
            self.assertIn('historical_validation_required',row)
            for part in row['components']:
                self.assertIn('evidence_level',part)

    def test_active_paper_registry_uses_audited_sources(self):
        from flash_architecture import build_registry
        d={r['line']:r for r in build_registry()}
        self.assertEqual(d[262]['source_id'],'PCU5231505231501011')
        self.assertIsNone(d[178]['source_id'])
        self.assertEqual(d[178]['route'],'unresolved_composite')
        self.assertFalse(d[301]['ready_for_exact_replication'])


if __name__=='__main__':unittest.main()
