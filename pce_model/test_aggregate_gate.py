import unittest
import numpy as np
from aggregate_gate import choose_configuration


class AggregateGateTests(unittest.TestCase):
    def test_warmup_retains_current_model(self):
        self.assertEqual(choose_configuration(np.zeros((80,2,2)),np.zeros((80,2)),30),0)

    def test_current_and_future_outcomes_cannot_change_selection(self):
        forecasts=np.zeros((90,2,2));actual=np.zeros((90,2))
        forecasts[:,0,:]=.1
        first=choose_configuration(forecasts,actual,70)
        actual[70:]=999;forecasts[71:]=999
        self.assertEqual(first,choose_configuration(forecasts,actual,70))
        self.assertEqual(first,1)

    def test_no_switch_when_one_target_deteriorates_in_validation(self):
        actual=np.zeros((90,2));forecasts=np.zeros((90,2,2))
        forecasts[:20,0,0]=.1;forecasts[:30,1,1]=.1
        self.assertEqual(choose_configuration(forecasts,actual,60),0)

    def test_identical_accuracy_retains_baseline(self):
        self.assertEqual(choose_configuration(np.zeros((90,3,2)),np.zeros((90,2)),70),0)


if __name__=='__main__':unittest.main()
