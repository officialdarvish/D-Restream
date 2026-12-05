import contextlib
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch,Mock
from cryptography.fernet import Fernet
import diagnostics as d
from telegram_bot import send_log_document

class DiagnosticsTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        d.init(self.db)
        self.db.execute("CREATE TABLE nodes(id INTEGER PRIMARY KEY,domain TEXT,last_seen INTEGER,relay_ready INTEGER,maintenance INTEGER,cpu REAL,ram REAL,rx REAL,tx REAL,active_users INTEGER)")
        self.db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,role TEXT)")
        self.db.execute("CREATE TABLE tg_links(user_id INTEGER,telegram_id INTEGER)")
        self.db.execute("CREATE TABLE tg_settings(key TEXT PRIMARY KEY,value BLOB)")
        self.db.executemany("INSERT INTO users VALUES (?,?)",[(1,"owner"),(2,"user")])
        self.db.executemany("INSERT INTO tg_links VALUES (?,?)",[(1,12345),(2,56789)])
        self.box=Fernet(Fernet.generate_key())
        self.now=int(time.time())
        self.token="12345:"+"a"*30
        self.db.executemany("INSERT INTO tg_settings VALUES (?,?)",[("enabled","1"),("token",self.box.encrypt(self.token.encode()))])
        self.db.commit()
        self.buffer=d.EventBuffer()

    def tearDown(self):
        self.db.close()

    @contextlib.contextmanager
    def connect(self):
        with self.db:yield self.db

    def test_persistent_buffer_and_duplicate_ack(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"pending.json"
            b=d.EventBuffer(path)
            b.add("relay_failed",platform="kick",destination=1,reason="closed",stage="output",secret="PRIVATE")
            recovered=d.EventBuffer(path)
            batch=recovered.batch()
            self.assertEqual(len(batch),1)
            self.assertNotIn("PRIVATE",path.read_text())
            self.assertEqual(d.record(self.db,7,batch,self.now),d.record(self.db,7,batch,self.now))
            self.assertEqual(self.db.execute("SELECT count(*) FROM operational_events").fetchone()[0],1)
            recovered.ack([batch[0]["id"]])
            self.assertEqual(d.EventBuffer(path).batch(),[])

    def test_allowlist_and_optional_telemetry(self):
        self.buffer.add("relay_failed",platform="https://secret",reason="TOKEN",stage="input",exit=1,url="PRIVATE",destination=8)
        row=self.buffer.batch()[0]
        self.assertNotIn("platform",row)
        self.assertNotIn("url",row)
        self.assertEqual(row["reason"],"unknown")
        self.db.execute("DROP TABLE operational_events")
        self.assertEqual(d.record_optional(self.db,1,[row],self.now),[])
        self.db.execute("INSERT INTO users VALUES (3,'user')")

    def test_offline_transition_not_repeated_and_recovery(self):
        self.db.execute("INSERT INTO nodes VALUES (1,'node.example',?,1,0,20,30,1,2,1)",(self.now-40,))
        d.scan_nodes(self.db,self.now)
        d.scan_nodes(self.db,self.now+1)
        self.db.execute("UPDATE nodes SET last_seen=?",(self.now+2,))
        d.scan_nodes(self.db,self.now+2)
        events=[json.loads(r[0])["kind"] for r in self.db.execute("SELECT payload FROM operational_events ORDER BY seq")]
        self.assertEqual(events,["node_offline","node_online"])

    def test_owner_only_delivery_retry_and_throttle(self):
        self.buffer.add("relay_failed",platform="aparat",destination=9,reason="closed",stage="output",frames=123,bytes=456)
        sender=Mock(side_effect=RuntimeError("secret"))
        with patch.object(d,"LOCAL",self.buffer):
            self.assertFalse(d.flush_once(self.connect,self.box,sender,self.now))
            self.assertEqual(self.db.execute("SELECT sent FROM operational_events").fetchone()[0],0)
            sender.side_effect=None
            self.assertFalse(d.flush_once(self.connect,self.box,sender,self.now+30))
            self.assertTrue(d.flush_once(self.connect,self.box,sender,self.now+60))
            token,chat,filename,content,count=sender.call_args.args
            self.assertEqual((token,chat,count),(self.token,12345,1))
            self.assertIn(b"platform=aparat",content)
            self.assertNotIn(self.token.encode(),content)
            self.assertNotIn(b"56789",content)
            self.assertTrue(filename.endswith(".log"))
            self.assertEqual(self.db.execute("SELECT sent FROM operational_events").fetchone()[0],1)
            self.buffer.add("relay_recovered",platform="aparat",destination=9)
            self.db.execute("DELETE FROM tg_links WHERE user_id=1");self.db.commit()
            self.assertFalse(d.flush_once(self.connect,self.box,sender,self.now+120))
            self.assertEqual(sender.call_count,2)

    def test_multipart_document(self):
        response=Mock()
        response.__enter__=Mock(return_value=response)
        response.__exit__=Mock(return_value=False)
        response.read.return_value=b'{"ok":true,"result":{}}'
        with patch("telegram_bot.OPENER.open",return_value=response) as op:
            send_log_document(self.token,12345,"d-restream-20261205-190000Z.log",b"sample",1)
            req=op.call_args.args[0]
            self.assertTrue(req.full_url.endswith("/sendDocument"))
            self.assertIn(b'name="chat_id"',req.data)
            self.assertIn(b'name="document"',req.data)
            self.assertIn(b"sample",req.data)
            self.assertIn("multipart/form-data",req.get_header("Content-type"))
            with self.assertRaises(ValueError):send_log_document(self.token,-100,"d-restream-20261205-190000Z.log",b"sample",1)

    def test_relay_tags_and_media_clock_are_allowlisted(self):
        self.buffer.add("relay_failed",reason="closed",tags=["broken_pipe","tls_pull","secret-key"],media_ms=7000,first_frame_ms=900,progress_age_ms=1000)
        e=self.buffer.batch()[0]
        self.assertEqual(e["tags"],["broken_pipe","tls_pull"])
        self.assertEqual(e["media_ms"],7000)
        d.record(self.db,1,[e],self.now)
        rows=self.db.execute("SELECT * FROM operational_events").fetchall()
        report=d.report(rows,[],self.now)
        self.assertIn(b"media_ms=7000",report)
        self.assertIn(b"tags=broken_pipe,tls_pull",report)
        self.assertNotIn(b"secret-key",report)
