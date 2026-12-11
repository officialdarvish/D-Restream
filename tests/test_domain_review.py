import os, unittest
from unittest.mock import patch
import test_portal
from test_portal import app,connect,PH,digest
from domain_review import safe_legacy_ingest,node_url

class DomainReviewTests(unittest.TestCase):
    def test_helpers_hide_credentials(self):
        for value in ("rtmps://example.com/live/secret","rtmps://user:pass@example.com/live","rtmps://example.com/live?key=secret","rtmp://127.0.0.1/live"):
            self.assertIsNone(safe_legacy_ingest(value))
        self.assertEqual(node_url("node.example.com",11936),"rtmps://node.example.com:11936/live")
    def test_owner_preview_read_only(self):
        t=test_portal.PortalTest();t.setUp()
        path="/admin/settings/domain"
        self.assertNotEqual(t.client.get(path,base_url=t.base).status_code,200)
        for username,role in (("domainqauser","user"),("domainqaadmin","admin")):
            with connect() as db:
                db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created,role) VALUES (?,?,?,?,?,?,?,?)",(username,"QA","Fixture","2000-01-01",username+"@example.invalid",PH.hash("test-user-password"),1,role))
            t.client=app.test_client()
            self.assertEqual(t.sign_in(username,"test-user-password").status_code,303)
            self.assertEqual(t.client.get(path,base_url=t.base).status_code,403)
        t.client=app.test_client()
        self.assertEqual(t.sign_in("Darvish","test-admin-secret").status_code,303)
        with connect() as db:
            csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(t.client.get_cookie("dr_session").value),)).fetchone()[0]
            before=[tuple(r) for r in db.execute("SELECT id,domain,token_hash,ingest_port FROM nodes ORDER BY id")]
            settings=[tuple(r) for r in db.execute("SELECT key,value FROM tg_settings ORDER BY key")]
            streams=[tuple(r) for r in db.execute("SELECT * FROM cluster_streams ORDER BY user_id")]
        with patch.dict(os.environ,{"PUBLIC_INGEST_URL":"rtmps://example.com/live/hidden-key"}):
            r=t.client.get(path,base_url=t.base)
            self.assertEqual(r.status_code,200)
            self.assertNotIn("hidden-key",r.get_data(as_text=True))
            self.assertEqual(r.headers["Cache-Control"],"no-store")
        payload={"csrf":csrf,"mode":"web","web":"https://next.example.com"}
        self.assertEqual(t.client.post(path,base_url=t.base,data={**payload,"csrf":"wrong"}).status_code,403)
        r=t.client.post(path,base_url=t.base,data=payload)
        self.assertEqual(r.status_code,200)
        self.assertIn("next.example.com",r.get_data(as_text=True))
        self.assertEqual(t.client.post(path,base_url=t.base,data={**payload,"action":"apply","digest":"fake","confirm":"yes"}).status_code,409)
        self.assertEqual(t.client.post(path,base_url=t.base,data={**payload,"web":"http://example.com"}).status_code,400)
        both={**payload,"mode":"both"}
        for row in before:
            if row[1]:both["node_"+str(row[0])]="qa-"+str(row[0])+".example.com"
        self.assertEqual(t.client.post(path,base_url=t.base,data=both).status_code,200)
        with connect() as db:
            self.assertEqual(before,[tuple(r) for r in db.execute("SELECT id,domain,token_hash,ingest_port FROM nodes ORDER BY id")])
            self.assertEqual(settings,[tuple(r) for r in db.execute("SELECT key,value FROM tg_settings ORDER BY key")])
            self.assertEqual(streams,[tuple(r) for r in db.execute("SELECT * FROM cluster_streams ORDER BY user_id")])
