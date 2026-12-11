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
                              (signed(100, token, 1000, user={"id":"100"}), token, 1000)]:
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
