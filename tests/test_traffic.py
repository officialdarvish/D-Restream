import unittest
from cluster import traffic_allowed
class TrafficModeTest(unittest.TestCase):
    def test_foreign_unlimited(self):
        self.assertTrue(traffic_allowed(dict(traffic_mode="foreign",meter_version=0),0))
    def test_iran_requires_quota_and_worker(self):
        self.assertFalse(traffic_allowed(dict(traffic_mode="iran",meter_version=1),0))
        self.assertFalse(traffic_allowed(dict(traffic_mode="iran",meter_version=0),1000))
        self.assertTrue(traffic_allowed(dict(traffic_mode="iran",meter_version=1),1000))
