import sqlite3,unittest,time,secrets
from cryptography.fernet import Fernet
from billing import init_billing,catalog
from telegram_payments import init_telegram,create_code,consume_code,put,new_order,attach_receipt,review,record_usage,history,financial_period
class TelegramTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,role TEXT,wallet_toman INTEGER,subscription_start INTEGER,subscription_end INTEGER)")
        init_billing(self.db);init_telegram(self.db)
        self.db.execute("INSERT INTO users VALUES (1,'owner',0,NULL,NULL,NULL,0,0)")
        self.db.execute("INSERT INTO users VALUES (2,'user',0,NULL,NULL,NULL,0,0)")
        self.db.execute("CREATE TABLE nodes(traffic_mode TEXT,meter_version INTEGER,relay_ready INTEGER,maintenance INTEGER,last_seen INTEGER)")
        self.db.execute("CREATE TABLE cluster_streams(user_id INTEGER,node_id INTEGER)")
        self.db.execute("CREATE TABLE cluster_destinations(id INTEGER,user_id INTEGER,enabled INTEGER)")
        self.box=Fernet(Fernet.generate_key())
        consume_code(self.db,create_code(self.db,1),12345)
        for k,v in (("card","1234567890123456"),("enabled","1"),("bot_name","testbot")):put(self.db,k,v)
    def tearDown(self):self.db.close()
    def test_link_single_use(self):
        c=create_code(self.db,2)
        self.assertEqual(consume_code(self.db,c,45678),2)
        with self.assertRaises(ValueError):consume_code(self.db,c,45679)
    def test_plan_receipt_and_review(self):
        consume_code(self.db,create_code(self.db,2),45678)
        with self.assertRaises(ValueError):new_order(self.db,2,"wallet","",100000,secrets.token_urlsafe(24))
        row=new_order(self.db,2,"plan","bronze",0,secrets.token_urlsafe(24))
        oid=row["id"]
        attach_receipt(self.db,self.box,2,oid,"file","unique",100)
        with self.assertRaises(PermissionError):review(self.db,2,oid,True)
        review(self.db,1,oid,True)
        with self.assertRaises(ValueError):review(self.db,1,oid,True)
        self.assertEqual(self.db.execute("SELECT plan FROM users WHERE id=2").fetchone()[0],"bronze")
        self.assertEqual(self.db.execute("SELECT wallet_toman FROM users WHERE id=2").fetchone()[0],0)
        self.assertEqual(history(self.db,2)[0]["status"],"approved")
    def test_legacy_payment_cannot_credit_balance(self):
        self.db.execute("INSERT INTO payment_orders(user_id,kind,product,amount,card,status,created,nonce) VALUES (2,'wallet','',100000,'1234567890123456','pending',1,'legacy_wallet_order')")
        oid=self.db.execute("SELECT id FROM payment_orders WHERE nonce='legacy_wallet_order'").fetchone()[0]
        with self.assertRaises(ValueError):review(self.db,1,oid,True)
        self.assertEqual(self.db.execute("SELECT wallet_toman FROM users WHERE id=2").fetchone()[0],0)
        self.assertEqual(self.db.execute("SELECT status FROM payment_orders WHERE id=?",(oid,)).fetchone()[0],"pending")
    def test_traffic_disabled(self):
        with self.assertRaises(ValueError):new_order(self.db,2,"traffic","10",0,secrets.token_urlsafe(24))
    def test_iran_balance(self):
        self.db.execute("INSERT INTO cluster_streams VALUES (2,1)")
        self.db.execute("UPDATE users SET traffic_bytes=1000 WHERE id=2")
        item=dict(uid=2,session="b"*36,bytes=400)
        record_usage(self.db,1,[item],1,metered=True);record_usage(self.db,1,[item],2,metered=True)
        self.assertEqual(self.db.execute("SELECT traffic_bytes FROM users WHERE id=2").fetchone()[0],600)
        item["bytes"]=900;record_usage(self.db,1,[item],3,metered=False)
        self.assertEqual(self.db.execute("SELECT traffic_bytes FROM users WHERE id=2").fetchone()[0],600)
    def test_traffic_purchase(self):
        self.db.execute("INSERT INTO nodes VALUES ('iran',1,1,0,?)",(int(time.time()),))
        row=new_order(self.db,2,"traffic","10",0,secrets.token_urlsafe(24))
        self.assertEqual(row["amount"],60000)
        attach_receipt(self.db,self.box,2,row["id"],"file","trafficunique",100)
        review(self.db,1,row["id"],True)
        self.assertEqual(self.db.execute("SELECT traffic_bytes FROM users WHERE id=2").fetchone()[0],10*10**9)
        with self.assertRaises(ValueError):review(self.db,1,row["id"],True)
    def test_financial_period_no_double_count(self):
        for kind,amount,ts in (("topup",300000,100),("subscription",-250000,110),("card_traffic",-60000,120),("card_wallet",100000,130),("subscription",-350000,200)):
            self.db.execute("INSERT INTO wallet_entries(user_id,kind,amount,reference,created) VALUES (?,?,?,?,?)",(2,kind,amount,str(ts),ts))
        report=financial_period(self.db,100,200)
        self.assertEqual(report["subscriptions"],250000)
        self.assertEqual(report["traffic"],60000)
        self.assertEqual(report["sales"],310000)
        self.assertEqual(report["topups"],400000)
        self.assertEqual(report["cash_received"],460000)
        self.assertEqual(financial_period(self.db,200,300)["sales"],350000)
        self.assertEqual(financial_period(self.db,0,100)["sales"],0)
        self.assertEqual(len(history(self.db,2,1,100,200)),1)
    def test_usage_dedup(self):
        self.db.execute("INSERT INTO cluster_streams VALUES (2,1)")
        item=dict(uid=2,session="a"*36,bytes=1000)
        record_usage(self.db,1,[item],1);record_usage(self.db,1,[item],2)
        item["bytes"]=1200;record_usage(self.db,1,[item],3)
        self.assertEqual(self.db.execute("SELECT ingress_bytes FROM usage_totals WHERE user_id=2").fetchone()[0],1200)


    def test_ingress_quota_counts_once_across_nodes(self):
        from billing import quota_state,GB
        self.db.execute("UPDATE users SET plan='bronze',subscription_start=1,subscription_end=1000 WHERE id=2")
        self.db.execute("INSERT INTO cluster_streams VALUES (2,1)")
        item=dict(uid=2,session="a"*36,bytes=70*GB)
        record_usage(self.db,1,[item],10)
        record_usage(self.db,1,[item],11)
        record_usage(self.db,9,[item],12)
        self.assertEqual(quota_state(self.db,2)["remaining"],130*GB)
        item["bytes"]=100*GB
        record_usage(self.db,1,[item],13)
        self.db.execute("UPDATE cluster_streams SET node_id=2 WHERE user_id=2")
        self.db.execute("UPDATE users SET traffic_bytes=? WHERE id=2",(150*GB,))
        record_usage(self.db,2,[dict(uid=2,session="b"*36,bytes=100*GB)],14,metered=True)
        self.assertEqual(quota_state(self.db,2),dict(total=200*GB,used=200*GB,remaining=0))
        self.assertEqual(self.db.execute("SELECT traffic_bytes FROM users WHERE id=2").fetchone()[0],50*GB)
