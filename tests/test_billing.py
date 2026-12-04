import unittest,sqlite3
from billing import PLANS,TRAFFIC,entitlement,init_billing
class BillingTests(unittest.TestCase):
    def test_prices(self):
        self.assertEqual([(v["outputs"],v["price"]) for v in PLANS.values()],[(2,250000),(3,350000),(4,450000),(5,550000)])
        self.assertEqual(TRAFFIC[200],900000)
    def test_entitlement(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row
        db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,wallet_toman INTEGER,subscription_start INTEGER,subscription_end INTEGER)")
        init_billing(db)
        db.execute("INSERT INTO users VALUES (1,0,10,20,'gold',0,0)")
        self.assertEqual(entitlement(db,1,9)[1],0)
        self.assertEqual(entitlement(db,1,10)[1],4)
        self.assertEqual(entitlement(db,1,20)[1],0)
        db.close()
