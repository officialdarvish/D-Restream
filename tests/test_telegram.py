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
        self.db.execute("CREATE TABLE nodes(id INTEGER PRIMARY KEY,name TEXT,domain TEXT,traffic_mode TEXT,meter_version INTEGER,relay_ready INTEGER,maintenance INTEGER,last_seen INTEGER)")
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
    def test_order_keeps_transfer_identity_after_settings_change(self):
        from telegram_bot import payment_message
        put(self.db,"cardholder","Test Holder A")
        nonce=secrets.token_urlsafe(24)
        first=new_order(self.db,2,"plan","bronze",0,nonce)
        put(self.db,"card","6543210987654321")
        put(self.db,"cardholder","Test Holder B")
        retry=new_order(self.db,2,"plan","bronze",0,nonce)
        self.assertEqual((retry["id"],retry["amount"]),(first["id"],first["amount"]))
        self.assertEqual((retry["card"],retry["cardholder_snapshot"]),("1234567890123456","Test Holder A"))
        message=payment_message(retry,{"cardholder":"Test Holder B"})
        self.assertIn("Test Holder A",message)
        self.assertIn("1234567890123456",message)
        self.assertNotIn("Test Holder B",message)
        self.db.execute("UPDATE payment_orders SET status='cancelled' WHERE id=?",(first["id"],))
        second=new_order(self.db,2,"plan","bronze",0,secrets.token_urlsafe(24))
        self.assertEqual((second["card"],second["cardholder_snapshot"]),("6543210987654321","Test Holder B"))
    def test_migration_of_legacy_order_does_not_infer_holder(self):
        from telegram_bot import payment_message
        self.db.execute("ALTER TABLE payment_orders DROP COLUMN cardholder_snapshot")
        self.db.execute("INSERT INTO payment_orders(user_id,kind,product,amount,card,status,created,nonce) VALUES (2,'plan','bronze',1000,'1234567890123456','awaiting',1,'legacy_open_order')")
        put(self.db,"cardholder","Different Holder")
        init_telegram(self.db)
        init_telegram(self.db)
        order=self.db.execute("SELECT * FROM payment_orders WHERE nonce='legacy_open_order'").fetchone()
        self.assertIsNone(order["cardholder_snapshot"])
        message=payment_message(order,{"cardholder":"Different Holder"})
        self.assertIn("1234567890123456",message)
        self.assertNotIn("Different Holder",message)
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
        from billing import add_traffic_package,scoped_balance,node_allowance,entitlement,GB,save_quota
        now=int(time.time())
        for nid in (1,2,3):
            self.db.execute("INSERT INTO nodes VALUES (?,?,?,'foreign',1,1,0,?)",(nid,str(nid),f"n{nid}.example.com",now))
        pid=add_traffic_package(self.db,10,60000,[1,2])
        self.assertEqual(catalog(self.db)[1],{})
        with self.assertRaises(ValueError):new_order(self.db,2,"traffic","10",0,secrets.token_urlsafe(24))
        row=new_order(self.db,2,"traffic",f"pkg:{pid}",60000,secrets.token_urlsafe(24))
        self.assertEqual(row["amount"],60000)
        self.assertEqual(row["traffic_gb_snapshot"],10)
        self.db.execute("UPDATE traffic_packages SET enabled=0 WHERE id=?",(pid,))
        attach_receipt(self.db,self.box,2,row["id"],"file","trafficunique",100)
        review(self.db,1,row["id"],True)
        self.assertEqual(scoped_balance(self.db,2,1),10*GB)
        self.assertEqual(scoped_balance(self.db,2,2),10*GB)
        self.assertEqual(scoped_balance(self.db,2,3),0)
        self.db.execute("UPDATE users SET plan='bronze',subscription_start=?,subscription_end=? WHERE id=2",(now-10,now+1000))
        save_quota(self.db,2,now-10,"bronze",200*GB,199*GB)
        self.db.execute("INSERT INTO cluster_streams VALUES (2,1)")
        item=dict(uid=2,session="a"*36,bytes=4*GB)
        record_usage(self.db,1,[item],now);record_usage(self.db,1,[item],now)
        self.assertEqual(scoped_balance(self.db,2,1),7*GB)
        self.assertEqual(scoped_balance(self.db,2,2),7*GB)
        self.assertEqual(scoped_balance(self.db,2,3),0)
        self.db.execute("UPDATE cluster_streams SET node_id=2 WHERE user_id=2")
        record_usage(self.db,2,[dict(uid=2,session="b"*36,bytes=2*GB)],now)
        self.assertEqual(scoped_balance(self.db,2,1),5*GB)
        account,limit=entitlement(self.db,2,now)
        for nid in (1,2,3):
            node=self.db.execute("SELECT * FROM nodes WHERE id=?",(nid,)).fetchone()
            self.assertEqual(node_allowance(self.db,2,node,account),5*GB if nid!=3 else 0)
        with self.assertRaises(ValueError):review(self.db,1,row["id"],True)
    def test_edit_traffic_package_preserves_order_snapshots(self):
        from billing import add_traffic_package,edit_traffic_package,set_traffic_package_enabled,traffic_packages,scoped_balance,GB,PackageConflict
        now=int(time.time())
        for nid in (1,2,3):
            self.db.execute("INSERT INTO nodes VALUES (?,?,?,'foreign',1,1,0,?)",(nid,str(nid),f"n{nid}.example.com",now))
        pid=add_traffic_package(self.db,10,60000,[1,2])
        original=traffic_packages(self.db)[0]["quote_token"]
        old=new_order(self.db,2,"traffic",f"pkg:{pid}",60000,secrets.token_urlsafe(24),original)
        edit_traffic_package(self.db,pid,1,20,60000,[2,3],True)
        with self.assertRaises(PackageConflict):edit_traffic_package(self.db,pid,1,30,70000,[1],True)
        with self.assertRaises(ValueError):new_order(self.db,2,"traffic",f"pkg:{pid}",60000,secrets.token_urlsafe(24),original)
        updated=traffic_packages(self.db)[0]
        self.assertEqual((updated["gb"],updated["price"],updated["revision"]),(20,60000,2))
        self.assertEqual([n["id"] for n in updated["nodes"]],[2,3])
        newer=new_order(self.db,2,"traffic",f"pkg:{pid}",60000,secrets.token_urlsafe(24),updated["quote_token"])
        set_traffic_package_enabled(self.db,pid,2,False)
        self.assertEqual(traffic_packages(self.db),[])
        with self.assertRaises(ValueError):new_order(self.db,2,"traffic",f"pkg:{pid}",60000,secrets.token_urlsafe(24))
        self.assertEqual(old["traffic_gb_snapshot"],10)
        self.assertEqual(newer["traffic_gb_snapshot"],20)
        attach_receipt(self.db,self.box,2,old["id"],"file","old-package",100)
        review(self.db,1,old["id"],True)
        self.assertEqual([scoped_balance(self.db,2,n) for n in (1,2,3)],[10*GB,10*GB,0])
        attach_receipt(self.db,self.box,2,newer["id"],"file","new-package",100)
        review(self.db,1,newer["id"],True)
        self.assertEqual([scoped_balance(self.db,2,n) for n in (1,2,3)],[10*GB,30*GB,20*GB])
        set_traffic_package_enabled(self.db,pid,3,True)
        edit_traffic_package(self.db,pid,4,50,90000,[3],True)
        self.assertEqual([scoped_balance(self.db,2,n) for n in (1,2,3)],[10*GB,30*GB,20*GB])
    def test_web_order_has_receipt_prompt(self):
        from unittest.mock import patch
        from contextlib import contextmanager
        from telegram_bot import flush
        consume_code(self.db,create_code(self.db,2),45678)
        row=new_order(self.db,2,"plan","bronze",0,secrets.token_urlsafe(24))
        prompt=self.db.execute("SELECT * FROM tg_outbox WHERE prompt_order=?",(row["id"],)).fetchone()
        self.assertEqual(prompt["target"],45678)
        @contextmanager
        def connect():
            yield self.db
        with patch("telegram_bot.api") as api:
            flush(connect,self.box,"token",100)
            messages=[c.args[2] for c in api.call_args_list if c.args[1]=="sendMessage" and c.args[2]["chat_id"]==45678]
            self.assertTrue(any(any(b.get("callback_data")=="receipt:"+str(row["id"]) for line in m.get("reply_markup",{}).get("inline_keyboard",[]) for b in line) for m in messages))
        self.assertEqual(self.db.execute("SELECT sent FROM tg_outbox WHERE id=?",(prompt["id"],)).fetchone()[0],1)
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


    def test_receipt_prompt_binds_photo_to_order(self):
        from unittest.mock import patch
        from contextlib import contextmanager
        from telegram_bot import handle,flush
        consume_code(self.db,create_code(self.db,2),45678)
        put(self.db,"bot_id","100");put(self.db,"site","https://example.com")
        row=new_order(self.db,2,"plan","bronze",0,secrets.token_urlsafe(24))
        self.db.commit()
        @contextmanager
        def connect():
            try:
                yield self.db
                self.db.commit()
            except Exception:
                self.db.rollback()
                raise
        with patch("telegram_bot.api",return_value={"message_id":77}) as api:
            handle(connect,self.box,"token",{"callback_query":{"id":"q","from":{"id":45678},"data":"receipt:"+str(row["id"]),"message":{"message_id":5,"chat":{"type":"private","id":45678}}}})
            msg={"from":{"id":45678},"chat":{"type":"private","id":45678},"photo":[{"file_id":"file","file_unique_id":"unique-prompt"}]}
            handle(connect,self.box,"token",{"message":{**msg,"reply_to_message":{"message_id":76}}})
            self.assertEqual(self.db.execute("SELECT status FROM payment_orders WHERE id=?",(row["id"],)).fetchone()[0],"awaiting")
            handle(connect,self.box,"token",{"message":{**msg,"reply_to_message":{"message_id":77}}})
            self.assertEqual(self.db.execute("SELECT status FROM payment_orders WHERE id=?",(row["id"],)).fetchone()[0],"pending")
            flush(connect,self.box,"token",100)
            self.assertTrue(any(c.args[1]=="sendPhoto" and c.args[2]["chat_id"]==12345 and c.args[2]["photo"]=="file" for c in api.call_args_list))
