import unittest,sqlite3,secrets
from billing import init_billing,extend_subscriptions
class ExtensionTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,role TEXT,subscription_start INTEGER,subscription_end INTEGER)")
        init_billing(self.db)
        self.db.execute("CREATE TABLE cluster_streams(user_id INTEGER)")
        self.db.execute("CREATE TABLE cluster_destinations(id INTEGER,user_id INTEGER,enabled INTEGER)")
        self.db.executemany("INSERT INTO users(id,role,plan,subscription_start,subscription_end) VALUES (?,?,?,?,?)",[(1,"owner",None,None,None),(2,"admin",None,None,None),(3,"user","gold",10,200),(4,"user","silver",10,50),(5,"user",None,None,None)])
    def tearDown(self):self.db.close()
    def test_active_only_and_replay(self):
        nonce=secrets.token_urlsafe(24)
        for _ in range(2):self.assertEqual(extend_subscriptions(self.db,2,"active",None,7,nonce,now=100),1)
        self.assertEqual(self.db.execute("SELECT subscription_end FROM users WHERE id=3").fetchone()[0],200+7*86400)
        self.assertEqual(self.db.execute("SELECT subscription_end FROM users WHERE id=4").fetchone()[0],50)
    def test_all_requires_explicit_plan(self):
        with self.assertRaises(ValueError):extend_subscriptions(self.db,1,"all",None,5,secrets.token_urlsafe(24),now=100)
        self.assertEqual(self.db.execute("SELECT count(*) FROM extension_audit").fetchone()[0],0)
        self.assertEqual(extend_subscriptions(self.db,1,"all",None,5,secrets.token_urlsafe(24),"bronze",100),3)
        rows=self.db.execute("SELECT plan,subscription_end FROM users WHERE role='user' ORDER BY id").fetchall()
        self.assertEqual([tuple(r) for r in rows],[("gold",200+5*86400),("silver",100+5*86400),("bronze",100+5*86400)])
        self.assertIsNone(self.db.execute("SELECT subscription_end FROM users WHERE id=2").fetchone()[0])
