import unittest,sqlite3
from billing import PLANS,entitlement,init_billing,catalog
class BillingTests(unittest.TestCase):
    def test_prices(self):
        self.assertEqual([(v["outputs"],v["price"]) for v in PLANS.values()],[(2,250000),(3,350000),(4,450000),(5,550000)])
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row
        db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY)")
        init_billing(db)
        self.assertEqual(catalog(db)[1],{})
        db.close()
    def test_entitlement(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row
        db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,wallet_toman INTEGER,subscription_start INTEGER,subscription_end INTEGER)")
        init_billing(db)
        db.execute("INSERT INTO users VALUES (1,0,10,20,'gold',0,0)")
        self.assertEqual(entitlement(db,1,9)[1],0)
        self.assertEqual(entitlement(db,1,10)[1],4)
        self.assertEqual(entitlement(db,1,20)[1],0)
        db.close()


    def test_upgrade_quote_and_activation(self):
        from billing import plan_quote,activate_upgrade,activate_plan,PERIOD,UPGRADE_GIFT
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row
        db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,wallet_toman INTEGER,subscription_start INTEGER,subscription_end INTEGER)")
        init_billing(db)
        db.execute("CREATE TABLE cluster_streams(user_id INTEGER)")
        db.execute("CREATE TABLE cluster_destinations(id INTEGER PRIMARY KEY,user_id INTEGER,enabled INTEGER)")
        now=1000000;end=now+10*86400
        db.execute("INSERT INTO users VALUES (1,0,?,?,'bronze',0,0)",(now-86400,end))
        row,limit=entitlement(db,1,now)
        self.assertEqual(plan_quote(row,limit,PLANS,"gold"),dict(action="upgrade",amount=200000,gift=2))
        self.assertEqual(plan_quote(row,limit,PLANS,"bronze")["amount"],250000)
        self.assertEqual(activate_upgrade(db,1,"gold","bronze",row["subscription_start"],end,now),end+UPGRADE_GIFT)
        row,limit=entitlement(db,1,now)
        self.assertEqual(limit,4)
        self.assertEqual(row["subscription_end"],end+2*86400)
        self.assertIsNone(plan_quote(row,limit,PLANS,"silver")["amount"])
        with self.assertRaises(ValueError):activate_upgrade(db,1,"gold","bronze",now-86400,end,now)
        activate_plan(db,1,"gold",now)
        self.assertEqual(entitlement(db,1,now)[0]["subscription_end"],end+UPGRADE_GIFT+PERIOD)
        db.close()

    def test_upgrade_order_review(self):
        import time
        from telegram_payments import init_telegram,new_order,review,put
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row
        db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,role TEXT,subscription_start INTEGER,subscription_end INTEGER)")
        init_billing(db);init_telegram(db)
        now=int(time.time());start=now-86400;end=now+10*86400
        db.execute("INSERT INTO users(id,role,plan,subscription_start,subscription_end) VALUES (1,'user','bronze',?,?),(2,'owner',NULL,NULL,NULL)",(start,end))
        db.execute("INSERT INTO tg_links VALUES (2,123)")
        for k,v in (("card","1234567890123456"),("enabled","1"),("bot_name","testbot")):put(db,k,v)
        with self.assertRaises(ValueError):new_order(db,1,"plan","gold",1,"wrong_price_nonce_1234")
        order=new_order(db,1,"plan","gold",200000,"upgrade_order_nonce_123")
        self.assertEqual((order["amount"],order["upgrade_from"]),(200000,"bronze"))
        self.assertEqual(new_order(db,1,"plan","gold",200000,"upgrade_order_nonce_123")["id"],order["id"])
        with self.assertRaises(ValueError):new_order(db,1,"plan","silver",100000,"another_order_nonce_123")
        self.assertEqual(entitlement(db,1,now)[1],2)
        db.execute("UPDATE payment_orders SET status='pending' WHERE id=?",(order["id"],))
        db.execute("INSERT INTO billing_prices VALUES ('gold',600000)")
        review(db,2,order["id"],True)
        self.assertEqual(entitlement(db,1,now)[1],4)
        self.assertEqual(entitlement(db,1,now)[0]["subscription_end"],end+172800)
        self.assertEqual(db.execute("SELECT amount FROM wallet_entries WHERE reference=?",("card:"+str(order["id"]),)).fetchone()[0],-200000)
        with self.assertRaises(ValueError):review(db,2,order["id"],True)
        self.assertEqual(entitlement(db,1,now)[0]["subscription_end"],end+172800)
        db.close()


    def test_expired_upgrade_and_changed_subscription(self):
        from billing import activate_upgrade,plan_quote
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row
        db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,subscription_start INTEGER,subscription_end INTEGER)")
        init_billing(db)
        db.execute("INSERT INTO users(id,plan,subscription_start,subscription_end) VALUES (1,'silver',100,200)")
        with self.assertRaises(ValueError):activate_upgrade(db,1,"gold","bronze",100,200,150)
        with self.assertRaises(ValueError):activate_upgrade(db,1,"bronze","silver",100,200,150)
        self.assertEqual(activate_upgrade(db,1,"gold","silver",100,200,300),300+172800)
        row,limit=entitlement(db,1,300)
        self.assertEqual((row["subscription_start"],limit),(300,4))
        row,limit=entitlement(db,1,300+172800)
        self.assertEqual(plan_quote(row,limit,PLANS,"bronze"),dict(action="buy",amount=250000,gift=0))
        db.close()

    def test_upgrade_rejection_and_custom_prices(self):
        import time
        from telegram_payments import init_telegram,new_order,review,put,history
        from billing import catalog
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row
        db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,role TEXT,subscription_start INTEGER,subscription_end INTEGER)")
        init_billing(db);init_telegram(db)
        now=int(time.time());end=now+86400*12
        db.execute("INSERT INTO users(id,role,plan,subscription_start,subscription_end) VALUES (1,'user','silver',?,?),(2,'owner',NULL,NULL,NULL)",(now-86400,end))
        db.execute("INSERT INTO tg_links VALUES (2,123)")
        for k,v in (("card","1234567890123456"),("enabled","1"),("bot_name","testbot")):put(db,k,v)
        db.execute("INSERT INTO billing_prices VALUES ('silver',380000),('platinum',620000)")
        order=new_order(db,1,"plan","platinum",240000,"reject_upgrade_nonce_123")
        self.assertEqual(order["amount"],240000)
        db.execute("UPDATE payment_orders SET status='pending' WHERE id=?",(order["id"],))
        review(db,2,order["id"],False)
        row,limit=entitlement(db,1,now)
        self.assertEqual((row["plan"],row["subscription_end"],limit),("silver",end,3))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM wallet_entries").fetchone()[0],0)
        self.assertEqual(history(db,1)[0]["upgrade_from"],"silver")
        with self.assertRaises(ValueError):new_order(db,1,"plan","bronze",0,"downgrade_order_nonce_123")
        db.close()


    def test_ingress_quota_lifecycle(self):
        from billing import quota_state,charge_plan_usage,activate_upgrade,activate_plan,GB
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row
        db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,subscription_start INTEGER,subscription_end INTEGER)")
        init_billing(db)
        db.execute("CREATE TABLE cluster_streams(user_id INTEGER)")
        db.execute("CREATE TABLE cluster_destinations(id INTEGER,user_id INTEGER,enabled INTEGER)")
        self.assertEqual([p["ingress_gb"] for p in PLANS.values()],[200,250,300,350])
        db.execute("INSERT INTO users(id,plan,subscription_start,subscription_end) VALUES (1,'bronze',100,1000)")
        self.assertEqual(quota_state(db,1),dict(total=200*GB,used=0,remaining=200*GB))
        charge_plan_usage(db,1,160*GB,200)
        self.assertEqual(quota_state(db,1)["remaining"],40*GB)
        activate_upgrade(db,1,"gold","bronze",100,1000,200)
        self.assertEqual(quota_state(db,1),dict(total=300*GB,used=160*GB,remaining=140*GB))
        charge_plan_usage(db,1,141*GB,300)
        self.assertEqual(quota_state(db,1)["remaining"],0)
        activate_plan(db,1,"gold",300)
        self.assertEqual(quota_state(db,1),dict(total=600*GB,used=301*GB,remaining=299*GB))
        end=entitlement(db,1,300)[0]["subscription_end"]
        activate_plan(db,1,"silver",end+1)
        self.assertEqual(quota_state(db,1),dict(total=250*GB,used=0,remaining=250*GB))
        db.close()
