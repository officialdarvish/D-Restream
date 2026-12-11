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

    def test_owner_confirm_migration_and_rollback_fixture(self):
        import json,re,secrets,tempfile,time
        from app import BOX
        from platform_chat import digest_token
        from domain_state import proposal
        from telegram_payments import config
        t=test_portal.PortalTest();t.setUp()
        self.assertEqual(t.sign_in("Darvish","test-admin-secret").status_code,303)
        owner=t.client
        path="/admin/settings/domain"
        token=secrets.token_urlsafe(32)
        user="migration"+secrets.token_hex(4)
        password="fixture-only-password"
        now=int(time.time())
        with connect() as db:
            actor=db.execute("SELECT id FROM users WHERE role='owner'").fetchone()[0]
            uid=db.execute("INSERT INTO users(username,first_name,last_name,birth_date,email,password_hash,created,role,plan,subscription_start,subscription_end) VALUES (?,?,?,?,?,?,?,'user','bronze',?,?)",(user,"QA","Fixture","2000-01-01",user+"@example.invalid",PH.hash(password),now,now-30,now+86400)).lastrowid
            nid=db.execute("INSERT INTO nodes(name,region,capacity,token_hash,domain,traffic_mode,relay_ready,last_seen) VALUES (?,?,?,?,?,'foreign',1,?)",("Migration fixture","",100,digest(secrets.token_hex(32)),"migrate-node.example.invalid",now)).lastrowid
            secret=secrets.token_urlsafe(32)
            db.execute("INSERT INTO cluster_streams(user_id,node_id,secret,expires) VALUES (?,?,?,?)",(uid,nid,BOX.encrypt(secret.encode()),now+3600))
            cid=db.execute("INSERT INTO platform_chat_links(user_id,platform,slug,token_hash,token) VALUES (?,'kick','migration-fixture',?,?)",(actor,digest_token(token),BOX.encrypt(token.encode()))).lastrowid
            csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(owner.get_cookie("dr_session").value),)).fetchone()[0]
        self.addCleanup(self.cleanup_migration_fixture,uid,nid,cid)
        t.client=app.test_client()
        self.assertEqual(t.sign_in(user,password).status_code,303)
        customer=t.client
        old="https://servicegaming.ir";new="https://web-next.example.invalid"
        def ready_file(p,file):
            keys="apex_dns www_dns https_apex https_www old_web old_docks login no_worker_restart payment_unchanged old_ingest new_rtmps node_heartbeat synthetic_publish reconnect same_node_identity".split()
            with open(file,"w") as f:json.dump(dict(proposal=p["digest"],verified_at=int(time.time()),downtime_seconds=0,checks={k:True for k in keys}),f)
        def confirm(p,file,mode,web,changes=None):
            ready_file(p,file)
            data={"csrf":csrf,"action":"apply","mode":mode,"web":web,"digest":p["digest"],"confirm":"yes"}
            if changes:data.update({"node_"+k:v for k,v in changes.items()})
            return owner.post(path,base_url=t.base,data=data)
        def assert_stream(host):
            html=customer.get("/my-stream",base_url=t.base).get_data(as_text=True)
            self.assertIn("rtmps://"+host+":11936/live",html)
            self.assertIn(secret,html)
            self.assertNotIn(secret,owner.get(path,base_url=t.base).get_data(as_text=True))
        assert_stream("migrate-node.example.invalid")
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"DOMAIN_READINESS_FILE":tmp+"/evidence.json"}):
            file=tmp+"/evidence.json"
            with connect() as db:p=proposal(db,new)
            self.assertEqual(confirm(p,file,"web",new).status_code,303)
            self.assertEqual(confirm(p,file,"web",new).status_code,409)
            guest=app.test_client()
            self.assertEqual(guest.get("/",base_url=old).location,new+"/")
            self.assertIn(new+"/",guest.get("/sitemap.xml",base_url=new).get_data(as_text=True))
            self.assertIn('rel="canonical" href="'+new+'/"',guest.get("/",base_url=new).get_data(as_text=True))
            self.assertEqual(guest.get("/chat-dock",base_url=old).status_code,200)
            with patch("platform_chat.room_snapshot",return_value={"state":"connected","version":"qa","messages":[]}):
                for base in (old,new):self.assertEqual(guest.post("/api/chat-dock",base_url=base,json={"token":token}).status_code,200)
            self.assertIn(new+"/chat-dock#"+token,owner.get("/platform-chat",base_url=t.base).get_data(as_text=True))
            with connect() as db:
                self.assertEqual(config(db)["site"],new)
                changes={str(r[0]):r[1] for r in db.execute("SELECT id,domain FROM nodes WHERE domain IS NOT NULL")}
                changes[str(nid)]="migrate-alias.example.invalid"
                p=proposal(db,new,changes)
            assert_stream("migrate-node.example.invalid")
            self.assertEqual(confirm(p,file,"both",new,changes).status_code,303)
            assert_stream("migrate-alias.example.invalid")
            with connect() as db:p=proposal(db,"",rollback=True)
            self.assertEqual(confirm(p,file,"rollback",new).status_code,303)
            assert_stream("migrate-node.example.invalid")
            with connect() as db:
                self.assertEqual(BOX.decrypt(db.execute("SELECT secret FROM cluster_streams WHERE user_id=?",(uid,)).fetchone()[0]).decode(),secret)
                self.assertEqual(db.execute("SELECT domain FROM nodes WHERE id=?",(nid,)).fetchone()[0],"migrate-node.example.invalid")
                self.assertEqual(db.execute("SELECT count(*) FROM domain_history").fetchone()[0],3)

    def cleanup_migration_fixture(self,uid,nid,cid):
        with connect() as db:
            db.execute("DELETE FROM domain_history")
            db.execute("DELETE FROM domain_active")
            db.execute("DELETE FROM platform_chat_links WHERE id=?",(cid,))
            db.execute("DELETE FROM cluster_streams WHERE user_id=?",(uid,))
            db.execute("DELETE FROM web_sessions WHERE user_id=?",(uid,))
            db.execute("DELETE FROM users WHERE id=?",(uid,))
            db.execute("DELETE FROM nodes WHERE id=?",(nid,))
