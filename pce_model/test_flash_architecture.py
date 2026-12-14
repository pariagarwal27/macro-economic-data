import unittest
import numpy as np
from flash_architecture import resolve_prices, build_registry, aggregate, require_specifications


class FlashArchitectureTests(unittest.TestCase):
    def test_outage_uses_published_siblings_without_recursive_imputation(self):
        rows = [dict(line=i, parent_line=1, route='direct') for i in [2, 3, 4]]
        rates, ledger = resolve_prices(rows, {2: .01}, {2: 2., 3: 9., 4: 4.}, {})
        self.assertAlmostEqual(rates[3], .01)
        self.assertEqual(ledger[4]['donors'], [2])

    def test_missing_bea_forecast_blocks_full_basket(self):
        rows = [dict(line=2, parent_line=1, route='history')]
        with self.assertRaisesRegex(ValueError, '2'):
            resolve_prices(rows, {}, {2: 1.}, {})

    def test_no_cross_parent_substitute(self):
        rows = [dict(line=2, parent_line=1, route='direct'),
                dict(line=3, parent_line=9, route='direct')]
        with self.assertRaises(ValueError):
            resolve_prices(rows, {2: .01}, {2: 1., 3: 1.}, {})

    def test_registry_preserves_partition_and_source_corrections(self):
        rows = build_registry('2026-10-01')
        byline = {r['line']: r for r in rows}
        self.assertEqual(len(rows), 214)
        self.assertEqual(byline[269]['source_id'], 'PCU5221105221103')
        self.assertEqual(byline[184]['source_id'], 'PCU622---622---')
        self.assertEqual(byline[268]['route'], 'history')
        self.assertEqual(byline[342]['route'], 'history')
        self.assertEqual(byline[299]['route'], 'unresolved_composite')

    def test_exact_replication_rejects_unspecified_settings(self):
        with self.assertRaisesRegex(ValueError, 'specifications incomplete'):
            require_specifications(build_registry())

    def test_fisher_constant_price_change_and_core_exclusion(self):
        rows = [dict(line=2,sign=1,excluded_from_core=False),
                dict(line=3,sign=1,excluded_from_core=True)]
        self.assertAlmostEqual(aggregate(rows,{2:.01,3:.9},{2:10.,3:3.},'core'),.01)
        self.assertAlmostEqual(aggregate(rows,{2:.01,3:.01},{2:10.,3:3.}),.01)


if __name__ == '__main__':
    unittest.main()
