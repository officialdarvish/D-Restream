import unittest
from cluster import traffic_allowed
class TrafficModeTest(unittest.TestCase):
    def test_foreign_requires_metering_but_not_iran_balance(self):
        # The subscription ingress quota is checked separately for every node.
        # Foreign nodes do not require a separate Iran traffic package.
        self.assertFalse(traffic_allowed(dict(traffic_mode="foreign",meter_version=0),0))
        self.assertFalse(traffic_allowed(dict(traffic_mode="foreign",meter_version=0),1000))
        self.assertTrue(traffic_allowed(dict(traffic_mode="foreign",meter_version=1),0))
        self.assertTrue(traffic_allowed(dict(traffic_mode="foreign",meter_version=1),1000))
    def test_iran_requires_quota_and_worker(self):
        self.assertFalse(traffic_allowed(dict(traffic_mode="iran",meter_version=1),0))
        self.assertFalse(traffic_allowed(dict(traffic_mode="iran",meter_version=0),1000))
        self.assertTrue(traffic_allowed(dict(traffic_mode="iran",meter_version=1),1000))
