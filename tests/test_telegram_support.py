import sqlite3
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from cryptography.fernet import Fernet

import telegram_bot as bot
from telegram_payments import init_telegram


class TelegramSupportTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        with self.db:
            self.db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY, role TEXT, username TEXT)")
            self.db.executemany("INSERT INTO users VALUES (?,?,?)", [
                (1, "user", "alice"), (2, "user", "bob"), (3, "owner", "staff")])
            init_telegram(self.db)
            self.db.executemany("INSERT INTO tg_links VALUES (?,?)", [(1, 101), (2, 102), (3, 103)])
        self.box = Fernet(Fernet.generate_key())
        self.payload = []
        self.calls = []
        self.cfg = patch.object(bot, "config", return_value={"site": "https://servicegaming.ir", "support": ""})
        self.cat = patch.object(bot, "catalog", return_value=({}, {}))
        self.network = patch.object(bot, "api", side_effect=self.api)
        for p in (self.cfg, self.cat, self.network):
            p.start()
            self.addCleanup(p.stop)

    def api(self, token, method, data):
        self.calls.append((method, data))
        if method != "answerCallbackQuery":
            self.payload.append(data)
        return {"message_id": 321}

    @contextmanager
    def connect(self):
        with self.db:
            yield self.db

    def request(self, tid, action=None, text="", reply=None, private=True):
        message = {"chat": {"id": tid, "type": "private" if private else "group"},
                   "from": {"id": tid}, "message_id": 8, "text": text}
        if reply is not None:
            message["reply_to_message"] = {"message_id": reply}
        u = {"update_id": 8, "message": message}
        if action:
            u = {"update_id": 8, "callback_query": {"id": "test", "from": {"id": tid},
                                                   "message": message, "data": action}}
        bot.handle(self.connect, self.box, "test-token", u)

    def confirm_action(self):
        return self.payload[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]

    def ticket_count(self):
        return self.db.execute("SELECT COUNT(*) FROM tg_support_tickets").fetchone()[0]

    def test_miniapp_button_requires_feature_exact_origin_and_linked_private_customer(self):
        def buttons(tid, origin, flag):
            with patch.dict(bot.os.environ, {"TELEGRAM_MINIAPP_ENABLED": flag}), patch.object(
                    bot, "config", return_value={"site": origin, "support": ""}):
                self.request(tid, text="/start")
            return [button["web_app"]["url"]
                    for row in self.payload[-1]["reply_markup"]["inline_keyboard"]
                    for button in row if "web_app" in button]
        origin = "https://servicegaming.ir"
        self.assertEqual(buttons(101, origin, "1"), [origin + "/telegram/miniapp"])
        for site in ("http://servicegaming.ir", "https://www.servicegaming.ir",
                     "https://servicegaming.ir.evil.invalid", origin + "/x", origin + "?q=1"):
            self.assertEqual(buttons(101, site, "1"), [])
        self.assertEqual(buttons(101, origin, "0"), [])
        self.assertEqual(buttons(103, origin, "1"), [])
        self.assertEqual(buttons(104, origin, "1"), [])
        with patch.dict(bot.os.environ, {"TELEGRAM_MINIAPP_ENABLED": "1"}):
            count = len(self.payload)
            self.request(101, text="/start", private=False)
            self.assertEqual(len(self.payload), count)

    def test_support_link_unlinked_and_group_ignored(self):
        self.request(104, text="/support")
        rows = self.payload[-1]["reply_markup"]["inline_keyboard"]
        self.assertEqual(rows[0][0]["url"], "https://t.me/itsme_Darvish")
        count = len(self.payload)
        self.request(101, "ticket:new", private=False)
        self.assertEqual(len(self.payload), count)

    def test_contact_notice_and_full_private_ticket_lifecycle(self):
        for tid in (101,104):
            for command in ("/start","/support","/paysupport"):
                self.request(tid,text=command)
                message=self.payload[-1]
                urls=[b.get("url") for row in message["reply_markup"]["inline_keyboard"] for b in row]
                self.assertIn("https://t.me/itsme_Darvish",urls)
                self.assertIn(bot.CONTACT_NOTICE,message["text"])
        self.request(101,"ticket:new")
        self.request(101,"ticket:topic:payment")
        self.request(101,text="controlled fixture request",reply=321)
        action=self.confirm_action()
        self.assertIn("controlled fixture request",self.payload[-1]["text"])
        self.request(101,action)
        self.request(101,action)
        self.assertEqual(self.ticket_count(),1)
        self.assertIn("SG-000001",self.payload[-1]["text"])
        self.request(103,"ticket:reply:1")
        self.request(103,text="controlled fixture response",reply=321)
        reply=self.confirm_action()
        self.request(103,reply)
        self.request(103,reply)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM tg_support_replies").fetchone()[0],1)
        self.request(101,"ticket:message:1")
        self.assertIn("controlled fixture response",self.payload[-1]["text"])
        self.request(102,"ticket:message:1")
        self.assertNotIn("controlled fixture response",self.payload[-1]["text"])
        self.request(102,"ticket:read:1")
        self.assertNotIn("controlled fixture request",self.payload[-1]["text"])
        self.request(103,"ticket:close:1")
        self.assertEqual(self.db.execute("SELECT status FROM tg_support_tickets").fetchone()[0],"closed")
        self.request(101,"ticket:reply:1")
        self.assertIn("در دسترس نیست",self.payload[-1]["text"])
        self.assertEqual(self.ticket_count(),1)

    def test_confirmation_delivery_history_and_owner_close(self):
        self.request(101, "ticket:new")
        self.request(101, "ticket:topic:stream")
        self.request(101, text="نامرتبط", reply=12)
        self.assertEqual(self.ticket_count(), 0)
        body = "شرح خصوصی مشکل پخش"
        self.request(101, text=body, reply=321)
        action = self.confirm_action()
        self.assertIn(body,self.payload[-1]["text"])
        self.assertEqual(self.ticket_count(), 0)
        draft = self.db.execute("SELECT value FROM tg_state WHERE telegram_id=101").fetchone()[0]
        self.assertNotIn(body, draft)
        self.request(102, action)
        self.assertEqual(self.ticket_count(), 0)
        self.request(101, action)
        self.request(101, action)
        self.assertEqual(self.ticket_count(), 1)
        self.assertIn("SG-000001", self.payload[-1]["text"])
        row = self.db.execute("SELECT * FROM tg_support_tickets").fetchone()
        self.assertEqual(row["topic"],"stream")
        self.assertEqual(self.box.decrypt(row["body"]).decode(), body)
        self.assertNotIn(body.encode(), row["body"])
        notes = self.db.execute("SELECT target,text FROM tg_outbox").fetchall()
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["target"], 103)
        self.assertNotIn(body, notes[0]["text"])
        self.assertTrue(bot.ticket_notice_allowed(self.db,"ticket:1:103",103))
        self.assertFalse(bot.ticket_notice_allowed(self.db,"ticket:1:103",102))
        self.request(102, "ticket:read:1")
        self.assertNotIn(body, self.payload[-1]["text"])
        self.request(102, "ticket:staff:1")
        self.assertNotIn(body, self.payload[-1]["text"])
        self.request(102, "ticket:close:1")
        self.assertEqual(self.db.execute("SELECT status FROM tg_support_tickets").fetchone()[0], "open")
        self.request(101, "ticket:read:1")
        self.assertIn(body, self.payload[-1]["text"])
        self.request(103, "ticket:close:1")
        self.assertEqual(self.db.execute("SELECT status FROM tg_support_tickets").fetchone()[0], "closed")

    def test_owner_and_customer_can_exchange_replies_without_emailing_text(self):
        self.request(101, "ticket:new")
        self.request(101, "ticket:topic:stream")
        self.request(101, text="مشکل", reply=321)
        self.request(101, self.confirm_action())
        self.request(102, "ticket:reply:1")
        self.assertIn("در دسترس نیست", self.payload[-1]["text"])
        self.request(103, "ticket:reply:1")
        reply = "پاسخ خصوصی مدیر"
        self.request(103, text=reply, reply=321)
        action = self.confirm_action()
        self.request(103, action)
        self.request(103, action)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM tg_support_replies").fetchone()[0], 1)
        self.request(102, "ticket:message:1")
        self.assertNotIn(reply, self.payload[-1]["text"])
        self.request(101, "ticket:message:1")
        self.assertIn(reply, self.payload[-1]["text"])
        note = self.db.execute("SELECT target,text FROM tg_outbox WHERE ref LIKE 'ticket-reply:%'").fetchone()
        self.assertEqual(note["target"], 101)
        self.assertNotIn(reply, note["text"])
        self.request(103, "ticket:close:1")
        self.request(101, "ticket:reply:1")
        self.assertIn("در دسترس نیست", self.payload[-1]["text"])

    def test_unapproved_stars_is_rejected_without_grant(self):
        before=self.db.execute("SELECT count(*) FROM payment_orders").fetchone()[0]
        bot.handle(self.connect,self.box,"token",{"pre_checkout_query":{"id":"fixture","from":{"id":101},"currency":"XTR","total_amount":10,"invoice_payload":"unapproved"}})
        self.assertEqual(self.calls[-1][0],"answerPreCheckoutQuery")
        self.assertFalse(self.calls[-1][1]["ok"])
        bot.handle(self.connect,self.box,"token",{"message":{"chat":{"type":"private","id":101},"from":{"id":101},"successful_payment":{"currency":"XTR","total_amount":10,"invoice_payload":"unapproved"}}})
        self.assertIn("اضافه نشده",self.payload[-1]["text"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM payment_orders").fetchone()[0],before)

    def test_disabled_stale_purchase_callbacks_and_queue_isolation(self):
        for action in ("buy:bronze:100","buy_volume:1","volume:1"):
            with patch.object(bot,"new_order") as create:
                self.request(101,action)
                create.assert_not_called()
                self.assertIn("هنوز فعال نیست",self.payload[-1]["text"])
        with self.db:
            self.db.executemany("INSERT INTO tg_outbox(target,text,ref) VALUES (?,?,?)",[(101,"bad","bad"),(102,"good","good")])
        def delivery(token,method,data):
            if data["chat_id"]==101:raise bot.TelegramDeliveryError(403)
            return {"message_id":1}
        with patch.object(bot,"api",side_effect=delivery):
            bot.flush(self.connect,self.box,"token",100)
        bad,good=self.db.execute("SELECT * FROM tg_outbox ORDER BY id").fetchall()
        self.assertIsNotNone(bad["failed_at"]);self.assertEqual(good["sent"],1)
        updates=[{"update_id":10},{"update_id":11}]
        with patch.object(bot,"handle",side_effect=lambda *a: (_ for _ in ()).throw(ValueError()) if a[-1]["update_id"]==10 else None):
            self.assertFalse(bot.process_updates(self.connect,self.box,"token",100,updates))
            self.assertFalse(bot.process_updates(self.connect,self.box,"token",100,updates))
            self.assertTrue(bot.process_updates(self.connect,self.box,"token",100,updates))
        self.assertEqual(self.db.execute("SELECT value FROM tg_runtime WHERE key='offset'").fetchone()[0],"12")
        self.assertIsNotNone(self.db.execute("SELECT failed_at FROM tg_update_failures WHERE update_id=10").fetchone()[0])

    def test_cancel_expiry_and_identity_change(self):
        self.request(101, "ticket:new")
        self.request(101, "ticket:topic:stream")
        self.request(101, text="محتوای پیش نویس", reply=321)
        action = self.confirm_action()
        self.request(101, text="/cancel")
        self.request(101, action)
        self.assertEqual(self.ticket_count(), 0)
        self.request(101, "ticket:new")
        self.request(101, "ticket:topic:stream")
        with patch.object(bot.time, "time", return_value=9999999999):
            self.request(101, text="منقضی", reply=321)
        self.assertEqual(self.ticket_count(), 0)
        self.assertIn("مهلت", self.payload[-1]["text"])
        self.request(101, "ticket:new")
        self.request(101, "ticket:topic:stream")
        self.request(101, text="پیش‌نویس پیش از تعویض حساب", reply=321)
        action = self.confirm_action()
        with self.db:
            self.db.execute("DELETE FROM tg_links WHERE user_id IN (1,2)")
            self.db.execute("INSERT INTO tg_links VALUES (2,101)")
        self.request(101, action)
        self.assertEqual(self.ticket_count(), 0)


if __name__ == "__main__":
    unittest.main()
