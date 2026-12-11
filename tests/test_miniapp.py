import hashlib
import hmac
import json
import sqlite3
import time
import unittest
from urllib.parse import urlencode
from unittest.mock import patch

from flask import Flask
from miniapp import install_miniapp, telegram_identity


def signed(uid, token, ts, user=None, extra=None):
    info = {"auth_date": str(ts), "user": json.dumps({"id": uid, "first_name": "T+A=β"} if user is None else user)}
    info.update(extra or {})
    key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    msg = "\n".join(f"{k}={v}" for k, v in sorted(info.items())).encode()
    return urlencode(dict(info, hash=hmac.new(key, msg, hashlib.sha256).hexdigest()))


class TelegramIdentityTests(unittest.TestCase):
    def test_auth_accepts_encoded_fields(self):
        self.assertEqual(telegram_identity(signed(100, "test-credential", 1000, extra={"signature": "base64-urlvalue"}), "test-credential", 1010), 100)

    def test_rejects_tamper_expiry_duplicate_wrong_bot_and_malformed(self):
        token = "test-credential"
        ok = signed(100, token, 1000)
        for data, key, now in [(ok.replace("100%2C","101%2C"), token, 1000),
                              (ok, token, 1301), (ok, token, 969),
                              (ok+"&auth_date=1000", token, 1000),
                              (ok, "other-credential", 1000),
                              ("", token, 1000), ("x"*8200, token, 1000),
                              (signed(True, token, 1000), token, 1000),
                              (signed(100, token, 1000, user={"id":"100"}), token, 1000),
                              (signed(100,token,1000,extra={"chat_type":"group"}),token,1000)]:
            with self.subTest(data=data[:15], key=key, now=now), self.assertRaises(ValueError):
                telegram_identity(data, key, now)


class MiniAppRouteTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE tg_settings(key TEXT PRIMARY KEY, value BLOB);
            INSERT INTO tg_settings VALUES ('enabled', '1'), ('token', X'74657374');
            CREATE TABLE tg_links(telegram_id INTEGER PRIMARY KEY, user_id INTEGER);
            INSERT INTO tg_links VALUES (100, 8), (200, 9);
            CREATE TABLE users(id INTEGER PRIMARY KEY, role TEXT);
            INSERT INTO users VALUES (8, 'user'), (9, 'owner');
        """)
        self.addCleanup(self.db.close)
        app = Flask(__name__)
        class Box:
            def decrypt(self, value): return value
        app.config["TELEGRAM_MINIAPP_ENABLED"] = False
        install_miniapp(app, lambda: self.db, Box())
        self.app, self.client = app, app.test_client()
        self.path = "/api/telegram/miniapp/overview"

    def test_disabled_default_and_customer_binding(self):
        self.assertEqual(self.client.get("/telegram/miniapp").status_code, 404)
        self.assertEqual(self.client.post(self.path).status_code, 404)
        self.app.config["TELEGRAM_MINIAPP_ENABLED"] = True
        now = int(time.time())
        payload = {"init_data": signed(100,"test",now)}
        with patch("miniapp.account_snapshot", return_value={"quota":{"remaining":7}}) as snapshot:
            self.assertEqual(self.client.post(self.path, json=payload).get_json(), {"quota":{"remaining":7}})
            self.assertEqual(snapshot.call_args.args[1], 8)
            self.assertEqual(self.client.post(self.path, json=dict(payload, user_id=9)).status_code, 400)
            self.assertEqual(self.client.post(self.path, json={"init_data": signed(200,"test",now)}).status_code, 403)
            self.assertEqual(self.client.post(self.path, json={"init_data": signed(300,"test",now)}).status_code, 403)
            self.assertEqual(self.client.post(self.path, json={"init_data": signed(100,"wrong",now)}).status_code, 401)
            self.db.execute("DELETE FROM tg_links WHERE telegram_id=100")
            self.assertEqual(self.client.post(self.path, json=payload).status_code, 403)
            snapshot.assert_called_once()

    def test_snapshot_contains_only_this_accounts_balances_and_orders(self):
        from billing import init_billing, save_quota
        from telegram_payments import init_telegram
        from traffic_stats import add_daily

        now = int(time.time())
        self.db.executescript("""
            ALTER TABLE users ADD COLUMN subscription_start INTEGER;
            ALTER TABLE users ADD COLUMN subscription_end INTEGER;
            CREATE TABLE nodes(id INTEGER PRIMARY KEY, name TEXT);
            INSERT INTO nodes VALUES (1, 'Testing node');
            CREATE TABLE cluster_destinations(user_id INTEGER, enabled INTEGER);
            INSERT INTO cluster_destinations VALUES (8,1),(8,0),(9,1);
        """)
        init_billing(self.db)
        init_telegram(self.db)
        self.db.execute("UPDATE users SET plan='bronze',subscription_start=?,subscription_end=?,traffic_bytes=14 WHERE id=8", (now-10,now+1000))
        save_quota(self.db,8,now-10,"bronze",110,10)
        self.db.execute("INSERT INTO traffic_grants VALUES(1,8,80,40)")
        self.db.execute("INSERT INTO traffic_grants VALUES(2,9,180,140)")
        self.db.execute("INSERT INTO traffic_order_nodes VALUES(1,1)")
        self.db.executemany("INSERT INTO payment_orders(id,user_id,kind,product,amount,card,status,created,nonce,traffic_gb_snapshot) VALUES(?,?,'traffic','pkg:1',?,'do-not-expose','pending',?,?,2)", ((1,8,100,now,"stub1"),(2,9,999,now,"stub2")))
        add_daily(self.db,8,now,ingress=40,egress=50)
        add_daily(self.db,9,now,ingress=1000,egress=2000)
        self.db.execute("INSERT INTO usage_totals VALUES(8,40,?,0)", (now,))
        self.db.execute("INSERT INTO tg_support_tickets(user_id,request_ref,body,created,topic) VALUES(8,'ticket-a',X'00',?,'stream')",(now,))
        self.db.execute("INSERT INTO tg_support_tickets(user_id,request_ref,body,created,topic) VALUES(9,'ticket-b',X'00',?,'payment')",(now,))
        self.app.config["TELEGRAM_MINIAPP_ENABLED"] = True
        response = self.client.post(self.path, json={"init_data": signed(100,"test",now)})
        self.assertEqual(response.status_code, 200)
        value = response.get_json()
        self.assertEqual(value["subscription"]["outputs_used"], 1)
        self.assertEqual(value["quota"], {"total":110,"used":10,"remaining":100})
        self.assertEqual(value["legacy_iran_bytes"], 14)
        self.assertEqual(value["scoped"], [{"total":80,"remaining":40,"nodes":["Testing node"]}])
        self.assertEqual(value["traffic"]["lifetime"], {"ingress":40,"egress":50})
        self.assertEqual([x["amount"] for x in value["orders"]], [100])
        self.assertNotIn("do-not-expose", response.get_data(as_text=True))
        self.assertEqual([x["topic"] for x in value["tickets"]],["stream"])
        self.assertFalse(value["purchases_enabled"])
        self.assertTrue(all(x["ingress"] is None and x["egress"] is None for x in value["traffic"]["days"][:-1]))
        self.assertEqual(value["traffic"]["last_ingress_sample"],now)
        self.assertEqual(len(value["plans"]),4)
        self.assertNotIn("card",value["orders"][0])
        self.assertFalse(value["orders"][0]["receipt_received"])
        self.db.execute("UPDATE payment_orders SET receipt=X'00' WHERE id=1")
        pending=self.client.post(self.path,json={"init_data":signed(100,"test",now)}).get_json()["orders"][0]
        self.assertTrue(pending["receipt_received"])
        self.assertEqual(pending["status"],"pending")
        self.db.execute("DELETE FROM usage_totals WHERE user_id=8")
        self.db.execute("DELETE FROM media_usage_daily WHERE scope=8")
        missing=self.client.post(self.path,json={"init_data":signed(100,"test",now)}).get_json()["traffic"]
        self.assertIsNone(missing["lifetime"]["ingress"])
        self.assertIsNone(missing["lifetime"]["egress"])
        self.assertIsNone(missing["last_ingress_sample"])
        self.assertIsNone(missing["last_egress_day"])
        self.assertTrue(all(d["ingress"] is None and d["egress"] is None for d in missing["days"]))
