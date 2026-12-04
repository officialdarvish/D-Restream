import os
import tempfile
import unittest
import sqlite3
from datetime import date
from cryptography.fernet import Fernet
os.environ.update(PANEL_PASSWORD="test-admin-secret",CSRF_SECRET="test-secret",READER_PASSWORD="reader",PUBLISH_PASSWORD="publish",ENCRYPTION_KEY=Fernet.generate_key().decode())
tmp=tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"]=tmp.name+"/panel.db"
from app import app,init_db,connect
from portal import username_valid, PH, digest, init_portal, parse_birth, display_birth

class PortalTest(unittest.TestCase):
    def setUp(self):
        init_db()
        self.client=app.test_client()
        self.base="https://localhost"
    def sign_in(self, username, password):
        self.client.get("/login",base_url=self.base)
        token=self.client.get_cookie("dr_guest").value
        return self.client.post("/login",base_url=self.base,data={"username":username,"password":password,"csrf":token})
    def test_auth_motion_both_languages(self):
        for route in ("/login", "/register"):
            for lang, spacing in (("fa", "0"), ("en", "0.7")):
                with self.subTest(route=route, lang=lang):
                    response=self.client.get(route+"?lang="+lang,base_url=self.base)
                    self.assertEqual(response.status_code,200)
                    full=response.get_data(as_text=True)
                    self.assertIn('id="auth-login-template"',full)
                    self.assertIn('id="auth-register-template"',full)
                    html=full.split('<template id="auth-login-template">',1)[0]+full.split("</template>",2)[-1]
                    self.assertIn('class="auth-motion-art"',html)
                    self.assertIn('class="auth-motion-art auth-motion-compact"',html)
                    self.assertIn('viewBox="0 0 360 374"',html)
                    self.assertIn('portal.css?v=084',html)
                    self.assertIn('v0.8.4',html)
                    self.assertIn('auth.js?v=084',html)
                    self.assertIn('class="auth-page auth-premium auth-spectrum"',html)
                    self.assertIn('class="wide auth-submit"',html)
                    self.assertIn('aria-current="page"',html)
                    self.assertIn('name="csrf"',html)
                    self.assertIn('name="username"',html)
                    self.assertIn('name="password"',html)
                    if route=="/register":
                        for name in ("first_name","last_name","birth_year","birth_month","birth_day","email","confirm","consent"):
                            self.assertIn('name="'+name+'"',html)
                        self.assertIn('id="password-strength"',html)
                        self.assertIn('class="consent-copy"',html)
                        self.assertNotIn("پخش پس از تخصیص نود فعال در دسترس است.",html)
                        self.assertNotIn("Broadcasting requires an available relay node.",html)
                    else:
                        self.assertNotIn('id="password-strength"',html)
                        self.assertNotIn('name="birth_year"',html)
                    self.assertEqual(html.count('class="packet out"'),6)
                    for label in ("OBS Studio","D Restream","YouTube","Kick","Twitch"):
                        self.assertIn(label,html)
                    self.assertIn('letter-spacing="'+spacing+'"',html)
                    self.assertIsNotNone(self.client.get_cookie("dr_guest"))
    def test_account_dashboard(self):
        import time
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",("dashuser","A","B","2000-01-01","dash@example.com",PH.hash("test-user-password"),1))
            now=int(time.time())
            db.execute("UPDATE users SET wallet_toman=125000,plan='bronze',subscription_start=?,subscription_end=? WHERE username='dashuser'",(now-86400,now+86400*5+3600))
        self.assertEqual(self.sign_in("dashuser","test-user-password").status_code,303)
        response=self.client.get("/?lang=en",base_url=self.base)
        self.assertEqual(response.status_code,200)
        html=response.get_data(as_text=True)
        for label in ("dashuser","Bronze","6 days"):
            self.assertIn(label,html)
        self.assertNotIn("Message bank",html)
        with connect() as db:
            db.execute("UPDATE users SET subscription_start=NULL,subscription_end=NULL,wallet_toman=0 WHERE username='dashuser'")
        self.assertIn("No subscription",self.client.get("/?lang=en",base_url=self.base).get_data(as_text=True))
    def test_purchase_and_topup(self):
        import time
        import secrets
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",("buyeruser","A","B","2000-01-01","buyer@example.com",PH.hash("test-user-password"),1))
            uid=db.execute("SELECT id FROM users WHERE username='buyeruser'").fetchone()[0]
            db.execute("UPDATE users SET wallet_toman=300000,plan=NULL,subscription_start=NULL,subscription_end=NULL WHERE id=?",(uid,))
        self.assertEqual(self.sign_in("buyeruser","test-user-password").status_code,303)
        def csrf():
            with connect() as db:
                return db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session").value),)).fetchone()[0]
        self.assertEqual(self.client.get("/admin/billing",base_url=self.base).status_code,403)
        self.assertEqual(self.client.get("/subscriptions",base_url=self.base).status_code,200)
        self.assertEqual(self.client.get("/traffic",base_url=self.base).status_code,200)
        nonce=secrets.token_urlsafe(24)
        for _ in range(2):
            self.assertEqual(self.client.post("/subscriptions/buy/bronze",base_url=self.base,data={"csrf":csrf(),"nonce":nonce}).status_code,303)
        with connect() as db:
            row=db.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
            self.assertEqual(row["wallet_toman"],50000)
            self.assertEqual(row["subscription_end"]-row["subscription_start"],30*86400)
            self.assertEqual(row["plan"],"bronze")
        self.assertEqual(self.client.post("/wallet/request",base_url=self.base,data={"csrf":csrf(),"amount":"100000"}).status_code,303)
        with connect() as db:
            topup=db.execute("SELECT max(id) FROM topups WHERE user_id=?",(uid,)).fetchone()[0]
        self.assertEqual(self.client.post("/admin/billing/"+str(topup)+"/approve",base_url=self.base,data={"csrf":csrf()}).status_code,403)
        self.client.post("/logout",base_url=self.base,data={"csrf":csrf()})
        self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
        self.assertEqual(self.client.post("/admin/billing/"+str(topup)+"/approve",base_url=self.base,data={"csrf":csrf()}).status_code,303)
        self.assertEqual(self.client.post("/admin/billing/"+str(topup)+"/approve",base_url=self.base,data={"csrf":csrf()}).status_code,409)
        with connect() as db:
            self.assertEqual(db.execute("SELECT wallet_toman FROM users WHERE id=?",(uid,)).fetchone()[0],150000)
    def test_static_cache_only(self):
        r=self.client.get("/static/portal.css?v=084",base_url=self.base)
        self.assertEqual(r.status_code,200)
        self.assertIn("public",r.headers["Cache-Control"])
        self.assertIn("max-age=604800",r.headers["Cache-Control"])
        self.assertIn("app;dur=",r.headers["Server-Timing"])
        r=self.client.get("/login",base_url=self.base)
        self.assertEqual(r.headers["Cache-Control"],"no-store")
    def test_role_navigation_order(self):
        import re
        with connect() as db:
            for username,role in (("navcustomer","user"),("navadmin","admin")):
                db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created,role) VALUES (?,?,?,?,?,?,?,?)",(username,"A","B","2000-01-01",username+"@example.com",PH.hash("test-user-password"),1,role))
        expected_user=["home","servers","user_destinations","my_stream","telegram_link","transactions","profile"]
        expected_admin=["home","servers","destinations","telegram_link","transactions","billing_admin","profile","stream"]
        for username,password,expected in (("navcustomer","test-user-password",expected_user),("navadmin","test-user-password",expected_admin),("Darvish","test-admin-secret",expected_admin+["user_directory","telegram_settings"])):
            self.client=app.test_client()
            self.assertEqual(self.sign_in(username,password).status_code,303)
            for lang in ("fa","en"):
                response=self.client.get("/?lang="+lang,base_url=self.base)
                self.assertEqual(response.status_code,200)
                self.assertEqual(re.findall(r'data-nav="([^"]+)"',response.get_data(as_text=True)),expected)
            if username=="navcustomer":
                for path in ("/my-stream","/my-destinations","/profile","/transactions"):
                    self.assertEqual(self.client.get(path,base_url=self.base).status_code,200)
                self.assertEqual(self.client.get("/admin/billing",base_url=self.base).status_code,403)
                html=self.client.get("/my-destinations",base_url=self.base).get_data(as_text=True)
                self.assertNotIn('id="cluster-key"',html)
            else:
                self.assertEqual(self.client.get("/admin/billing",base_url=self.base).status_code,200)
                self.assertEqual(self.client.get("/admin/billing?period=1",base_url=self.base).status_code,200)
                self.assertEqual(self.client.get("/my-destinations",base_url=self.base).status_code,403)
    def test_font_permission(self):
        import io
        self.assertEqual(self.client.get("/assets/iranian-sans.ttf",base_url=self.base).status_code,404)
        self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
        with connect() as db:
            token=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session").value),)).fetchone()[0]
        self.assertEqual(self.client.post("/admin/appearance/font",base_url=self.base,data={"csrf":token,"font":(io.BytesIO(b"bad"),"font.ttf")}).status_code,400)
        response=self.client.post("/admin/appearance/font",base_url=self.base,data={"csrf":token,"font_permission":"yes","font":(io.BytesIO(b"bad"),"font.ttf")})
        self.assertEqual(response.status_code,303)
        self.assertIn("font=invalid",response.location)
    def test_guest_and_owner(self):
        self.assertEqual(self.client.get("/",base_url=self.base).status_code,302)
        self.assertEqual(self.client.get("/api/status",base_url=self.base).status_code,401)
        self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
        self.assertEqual(self.client.get("/manage/stream",base_url=self.base).status_code,200)
        self.assertEqual(self.client.get("/servers",base_url=self.base).status_code,200)
        self.assertEqual(self.client.get("/manage/comments",base_url=self.base).status_code,404)
        self.assertNotIn("suggestion",self.client.get("/api/status",base_url=self.base).get_json())
    def test_user_isolation(self):
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",("testuser","A","B","2000-01-01","user@example.com",PH.hash("test-user-password"),1))
        self.assertEqual(self.sign_in("testuser","test-user-password").status_code,303)
        for route in ["/manage/stream","/api/status","/preview/anything/index.m3u8"]:
            self.assertEqual(self.client.get(route,base_url=self.base).status_code,403)
        self.assertEqual(self.client.get("/api/nodes",base_url=self.base).status_code,200)
        self.assertEqual(self.client.get("/profile",base_url=self.base).status_code,200)
    def test_node_token_and_preference(self):
        token="a"*43
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO nodes(name,region,capacity,token_hash) VALUES (?,?,?,?)",("Test node","Test",1000,digest(token)))
            node_id=db.execute("SELECT id FROM nodes WHERE name='Test node'").fetchone()[0]
        r=self.client.post("/api/nodes/heartbeat",base_url=self.base,headers={"Authorization":"Bearer "+str(node_id)+"."+token},json={"rx":10,"tx":20,"cpu":5,"ram":10})
        self.assertEqual(r.status_code,200)
        self.sign_in("Darvish","test-admin-secret")
        data=self.client.get("/api/nodes",base_url=self.base).get_json()
        self.assertIsNone(data["recommended"])
        self.assertEqual(data["nodes"][0]["load"],10.0)
        self.assertNotIn("token_hash",data["nodes"][0])
    def test_calendars(self):
        today=date(2026,12,4)
        self.assertEqual(parse_birth("۱۴۰۳","۱","۱","fa",today),date(2024,3,20))
        self.assertEqual(parse_birth("2024","2","29","en",today),date(2024,2,29))
        self.assertEqual(display_birth("2024-03-20","fa"),"۱۴۰۳/۰۱/۰۱")
        for parts in [("1402","12","30","fa"),("2023","2","29","en"),("2027","1","1","en")]:
            with self.assertRaises(ValueError): parse_birth(*parts,today=today)
        for lang,marker in [("fa","فروردین"),("en","January")]:
            r=self.client.get("/register?lang="+lang,base_url=self.base)
            self.assertEqual(r.status_code,200)
            self.assertIn(marker,r.get_data(as_text=True))
            self.assertNotIn('name="national_id"',r.get_data(as_text=True))
    def test_registration_persian_roundtrip(self):
        self.client.get("/register?lang=fa",base_url=self.base)
        csrf=self.client.get_cookie("dr_guest").value
        data={"csrf":csrf,"username":"calendaruser","first_name":"Test","last_name":"Calendar","email":"calendar@example.com","birth_year":"۱۴۰۳","birth_month":"۱","birth_day":"۱","password":"calendar-test-password","confirm":"calendar-test-password","consent":"yes","role":"owner"}
        response=self.client.post("/register?lang=fa",base_url=self.base,data=data)
        self.assertEqual(response.status_code,303)
        with connect() as db:
            row=db.execute("SELECT * FROM users WHERE username='calendaruser'").fetchone()
            self.assertEqual(row["birth_date"],"2024-03-20")
            self.assertEqual(row["role"],"user")
            self.assertNotIn("national_id",row.keys())
            self.assertTrue(row["password_hash"].startswith("$argon2id$"))
        self.assertEqual(self.sign_in("calendaruser","calendar-test-password").status_code,303)
        self.assertIn("۱۴۰۳/۰۱/۰۱",self.client.get("/profile?lang=fa",base_url=self.base).get_data(as_text=True))
        self.assertIn("2024-03-20",self.client.get("/profile?lang=en",base_url=self.base).get_data(as_text=True))
    def test_username_and_owner(self):
        for value in ("Darvish","darvish","admin","user_1","a!"):
            self.assertFalse(username_valid(value))
        self.assertTrue(username_valid("Stream_user"))
        self.client.get("/register",base_url=self.base)
        csrf=self.client.get_cookie("dr_guest").value
        for name,expected in [("Darvish",False),("dArViSh",False),("freshuser",True)]:
            data=self.client.post("/api/auth/check-username",base_url=self.base,data={"username":name,"csrf":csrf}).get_json()
            self.assertEqual(data["available"],expected)
        with connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users WHERE role='owner'").fetchone()[0],1)
    def test_legacy_migration(self):
        db=sqlite3.connect(":memory:")
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY, first_name TEXT NOT NULL,last_name TEXT NOT NULL,birth_date TEXT NOT NULL,national_id BLOB NOT NULL,email TEXT NOT NULL UNIQUE,password_hash TEXT NOT NULL,created INTEGER NOT NULL,preferred_node INTEGER)")
        db.execute("CREATE TABLE web_sessions(token_hash TEXT PRIMARY KEY,user_id INTEGER REFERENCES users(id),is_admin INTEGER,csrf TEXT,expires INTEGER)")
        db.execute("INSERT INTO users VALUES (7,'A','B','2000-01-01',X'00','old@example.com','oldhash',1,NULL)")
        db.execute("INSERT INTO web_sessions VALUES ('token',7,0,'csrf',9999999999)")
        db.commit()
        init_portal(db,"existing-admin-password")
        row=db.execute("SELECT * FROM users WHERE id=7").fetchone()
        self.assertEqual(row["username"],"user_7")
        self.assertEqual(row["password_hash"],"oldhash")
        self.assertEqual(row["role"],"user")
        self.assertNotIn("national_id",row.keys())
        self.assertEqual(db.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0],0)
        db.commit()
        db.close()
    def test_cluster_enrollment_and_allocation(self):
        from cluster import issue_code
        code=issue_code(connect)
        payload={"code":code,"domain":"node-test.example.com","capacity":100}
        r=self.client.post("/api/cluster/enroll",base_url=self.base,json=payload)
        self.assertEqual(r.status_code,200)
        token=r.get_json()["token"]
        headers={"Authorization":"Bearer "+token}
        try:
            self.assertEqual(self.client.post("/api/cluster/enroll",base_url=self.base,json=payload).status_code,403)
            r=self.client.post("/api/cluster/poll",base_url=self.base,headers=headers,json={"rx":0,"tx":0,"cpu":5,"ram":10,"ready":True,"active":[]})
            self.assertEqual(r.status_code,200)
            with connect() as db:
                db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",("allocuser","A","B","2000-01-01","alloc@example.com",PH.hash("test-user-password"),1))
            with connect() as db:
                import time
                db.execute("UPDATE users SET plan='bronze',subscription_start=?,subscription_end=? WHERE username='allocuser'",(int(time.time())-1,int(time.time())+86400))
            self.assertEqual(self.sign_in("allocuser","test-user-password").status_code,303)
            with connect() as db:
                csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session").value),)).fetchone()[0]
            self.assertEqual(self.client.post("/my-stream/allocate",base_url=self.base,data={"csrf":csrf,"node":"auto"}).status_code,303)
            self.assertEqual(self.client.get("/my-stream",base_url=self.base).status_code,200)
            r=self.client.post("/api/cluster/poll",base_url=self.base,headers=headers,json={"rx":0,"tx":0,"cpu":5,"ram":10,"ready":True,"active":[]})
            self.assertEqual(len(r.get_json()["streams"]),1)
            self.assertEqual(r.get_json()["streams"][0]["username"],"allocuser")
        finally:
            self.client.post("/api/cluster/remove",base_url=self.base,headers=headers,json={})
        self.assertEqual(self.client.post("/api/cluster/poll",base_url=self.base,headers=headers,json={}).status_code,401)
    def test_no_node_token(self):
        self.assertEqual(self.client.post("/api/nodes/heartbeat",base_url=self.base,json={}).status_code,401)
if __name__=="__main__": unittest.main()
