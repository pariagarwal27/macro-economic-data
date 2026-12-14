import unittest
from published_rules import flash_fisher, missing_bls_price

class PublishedRulesTests(unittest.TestCase):
    def test_shared_price_change(self):
        self.assertAlmostEqual(flash_fisher([.003,.003],[.25,.75]),.003)

    def test_missing_bls_price_uses_available_siblings(self):
        self.assertAlmostEqual(missing_bls_price([.001,None,.004],[20,100,40]),.003)

    def test_no_available_sibling_is_unresolved(self):
        with self.assertRaises(ValueError):missing_bls_price([None,None],[10,20])

if __name__=='__main__':unittest.main()
