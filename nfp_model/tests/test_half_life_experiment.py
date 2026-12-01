import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from half_life_experiment import recency_weights


class HalfLifeTests(unittest.TestCase):
    def test_calendar_month_half_life_and_normalization(self):
        weights = recency_weights(['2024-12', '2022-12'], '2025-01', 24)
        self.assertAlmostEqual(weights[0] / weights[1], 2.)
        self.assertAlmostEqual(weights.mean(), 1.)

    def test_rejects_nonprior_training_and_invalid_half_life(self):
        with self.assertRaises(ValueError):
            recency_weights(['2025-01'], '2025-01', 24)
        with self.assertRaises(ValueError):
            recency_weights(['2024-12'], '2025-01', 0)


if __name__ == '__main__':
    unittest.main()
