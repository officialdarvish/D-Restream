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
        # Each test has its own authentication window. Keep production limits
        # enabled, and reset counters only in this suite's temporary database.
        with connect() as db:
            database=db.execute("PRAGMA database_list").fetchone()[2]
            self.assertEqual(os.path.realpath(database),os.path.realpath(tmp.name+"/panel.db"))
            db.execute("DELETE FROM auth_limits")
        self.client=app.test_client()
        self.base="https://localhost"
    def sign_in(self, username, password):
        self.client.get("/login",base_url=self.base)
        token=self.client.get_cookie("dr_guest").value
        return self.client.post("/login",base_url=self.base,data={"username":username,"password":password,"csrf":token})
    def test_notification_contract_for_session_and_bot_errors(self):
        from unittest.mock import patch
        headers={"Accept":"application/json"}
        r=self.client.post("/admin/prices?lang=en",base_url=self.base,headers=headers)
        self.assertEqual(r.status_code,401)
        self.assertEqual(r.json["error"],"http_401")
        self.assertEqual(r.json["action"],"/login")
        self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
        with connect() as db:
            csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session").value),)).fetchone()[0]
        for path,data,code in (("/audience/add",{"url":"invalid"},"audience_invalid"),("/admin/nodes/1/rename",{"name":" "},"node_name_invalid"),("/destinations/1/edit",{"platform":"invalid"},"destination_invalid")):
            r=self.client.post(path+"?lang=en",base_url=self.base,headers=headers,data={"csrf":csrf,**data})
            self.assertEqual(r.status_code,400,(path,r.get_data(as_text=True)))
            self.assertEqual(r.json["error"],code)
        with patch("telegram_bot.OPENER.open",side_effect=RuntimeError("secret-token-example")):
            for lang in ("fa","en"):
                r=self.client.post("/admin/telegram?lang="+lang,base_url=self.base,headers=headers,data={"csrf":csrf,"token":"12345:"+"a"*30,"site":"https://example.com"})
                self.assertEqual(r.status_code,400)
                self.assertEqual(r.json["error"],"bot_token_invalid")
                self.assertEqual(r.json["action"],"/admin/telegram")
                self.assertNotIn("secret-token-example",r.get_data(as_text=True))
                self.assertIn("توکن" if lang=="fa" else "token",r.json["message"])
    def test_traffic_admin_package_editing(self):
        import secrets
        self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
        with connect() as db:
            csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session").value),)).fetchone()[0]
            ids=[db.execute("INSERT INTO nodes(name,region,capacity,token_hash,domain) VALUES (?,?,?,?,?)",("qa-package-"+secrets.token_hex(4),"",100,digest(secrets.token_hex(32)),secrets.token_hex(6)+".example.com")).lastrowid for _ in range(3)]
        headers={"Accept":"application/json"}
        def post(data):
            return self.client.post("/admin/traffic?lang=fa",base_url=self.base,headers=headers,data={"csrf":csrf,**data})
        self.assertEqual(post({"action":"add","gb":"100","price":"120000","nodes":ids[:2],"enabled":"1"}).status_code,303)
        with connect() as db:
            pid=db.execute("SELECT max(id) FROM traffic_packages").fetchone()[0]
        self.assertEqual(post({"action":"edit","id":pid,"revision":1,"gb":200,"price":180000,"nodes":ids[1:],"enabled":"1"}).status_code,303)
        with connect() as db:
            row=db.execute("SELECT * FROM traffic_packages WHERE id=?",(pid,)).fetchone()
            self.assertEqual((row["gb"],row["price"],row["enabled"],row["revision"]),(200,180000,1,2))
            self.assertEqual([r[0] for r in db.execute("SELECT node_id FROM traffic_package_nodes WHERE package_id=? ORDER BY node_id",(pid,))],ids[1:])
        self.assertEqual(post({"action":"edit","id":pid,"revision":1,"gb":1,"price":1000,"nodes":ids[:1],"enabled":"1"}).json["error"],"traffic_package_conflict")
        self.assertEqual(post({"action":"edit","id":pid,"revision":2,"gb":200,"price":180000,"enabled":"1"}).json["error"],"traffic_package_invalid")
        self.assertEqual(post({"action":"edit","id":pid,"revision":2,"gb":200,"price":180000,"nodes":[9223372036854775807],"enabled":"1"}).status_code,400)
        self.assertEqual(post({"action":"edit","id":pid,"revision":2,"gb":200,"price":180000}).status_code,303)
        self.assertEqual(post({"action":"enable","id":pid,"revision":3}).status_code,400)
        self.assertEqual(post({"action":"edit","id":pid,"revision":3,"gb":200,"price":180000,"nodes":ids}).status_code,303)
        self.assertEqual(post({"action":"enable","id":pid,"revision":4}).status_code,303)
        self.assertEqual(post({"action":"disable","id":pid,"revision":5}).status_code,303)
        for lang in ("fa","en"):
            r=self.client.get("/admin/traffic?lang="+lang,base_url=self.base)
            self.assertEqual(r.status_code,200)
            self.assertIn('data-package-id="'+str(pid)+'"',r.get_data(as_text=True))
            self.assertIn("traffic-admin.css?v=0843",r.get_data(as_text=True))
        self.assertEqual(self.client.post("/admin/traffic",base_url=self.base,headers=headers,data={"csrf":"wrong","action":"enable","id":pid,"revision":6}).status_code,403)
        username="pkgcustomer"+secrets.token_hex(4)
        with connect() as db:
            db.execute("INSERT INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",(username,"QA","User","2000-01-01",username+"@example.com",PH.hash("test-user-password"),1))
        self.client=app.test_client()
        self.assertEqual(self.sign_in(username,"test-user-password").status_code,303)
        self.assertEqual(self.client.get("/admin/traffic",base_url=self.base).status_code,403)
        self.assertEqual(self.client.post("/admin/traffic",base_url=self.base,headers=headers,data={"action":"enable","id":pid,"revision":6}).status_code,403)
    def test_login_rate_limit_is_enforced(self):
        # The limiter must still count requests across browser sessions and
        # case variants of the same username within one test.
        for _ in range(8):
            self.client=app.test_client()
            with self.sign_in("RateLimitProbe","invalid-test-password") as response:
                self.assertEqual(response.status_code,401)
        self.client=app.test_client()
        with self.sign_in("ratelimitprobe","invalid-test-password") as response:
            self.assertEqual(response.status_code,429)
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
                    self.assertIn('portal.css?v=0828',html)
                    self.assertIn('v0.8.36',html)
                    self.assertIn('auth.js?v=0839',html)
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
    def test_media_usage_isolation_and_dashboard(self):
        import time
        from traffic_stats import add_daily
        with connect() as db:
            for username in ("usageone","usagetwo"):
                db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",(username,"A","B","2000-01-01",username+"@example.com",PH.hash("test-user-password"),1))
            one=db.execute("SELECT id FROM users WHERE username='usageone'").fetchone()[0]
            two=db.execute("SELECT id FROM users WHERE username='usagetwo'").fetchone()[0]
            now=int(time.time())
            add_daily(db,one,now,egress=123456)
            add_daily(db,two,now,egress=999999)
        self.assertEqual(self.client.get("/api/media-usage",base_url=self.base).status_code,401)
        self.assertEqual(self.sign_in("usageone","test-user-password").status_code,303)
        response=self.client.get("/api/media-usage?user_id="+str(two),base_url=self.base)
        self.assertEqual(response.status_code,200)
        data=response.get_json()
        self.assertEqual(data["lifetime"]["egress"],123456)
        self.assertEqual(len(data["days"]),10)
        self.assertEqual(data["days"][-1]["egress"],123456)
        self.assertEqual(self.client.get("/api/media-usage?day=9999-12-31",base_url=self.base).status_code,400)
        for lang in ("fa","en"):
            html=self.client.get("/?lang="+lang,base_url=self.base).get_data(as_text=True)
            self.assertIn('id="media-usage"',html)
            self.assertIn("/static/media-usage.js?v=0839",html)
        self.client=app.test_client()
        self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
        self.assertEqual(self.client.get("/api/media-usage",base_url=self.base).get_json()["scope"],"shared_admin")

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
        self.assertIn('class="panel-ui"',html)
        self.assertIn("/static/panel.css?v=0811",html)
        self.assertIn("membership-orbit",html)
        for label in ("dashuser","Bronze","<strong>6</strong>","days remaining"):
            self.assertIn(label,html)
        self.assertNotIn("Message bank",html)
        with connect() as db:
            db.execute("UPDATE users SET subscription_start=NULL,subscription_end=NULL,wallet_toman=0 WHERE username='dashuser'")
        self.assertIn("No subscription",self.client.get("/?lang=en",base_url=self.base).get_data(as_text=True))
    def test_direct_payment_only(self):
        import secrets
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",("buyeruser","A","B","2000-01-01","buyer@example.com",PH.hash("test-user-password"),1))
        self.assertEqual(self.sign_in("buyeruser","test-user-password").status_code,303)
        for path in ("/subscriptions","/traffic","/profile"):
            r=self.client.get(path+"?lang=en",base_url=self.base)
            self.assertEqual(r.status_code,200)
            self.assertNotIn("/wallet",r.get_data(as_text=True))
        with connect() as db:
            csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session").value),)).fetchone()[0]
        for path in ("/wallet/request","/subscriptions/buy/bronze","/traffic/buy/10"):
            self.assertIn(self.client.post(path,base_url=self.base,data={"csrf":csrf,"nonce":secrets.token_urlsafe(24)}).status_code,(403,404,405))
        self.assertEqual(self.client.post("/card/order",base_url=self.base,data={"csrf":csrf,"kind":"wallet","amount":"100000","nonce":secrets.token_urlsafe(24)}).status_code,303)
    def test_velocity_static_compression(self):
        import gzip
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from prepare_assets import prepare
        with TemporaryDirectory() as folder:
            p=Path(folder)/"test.css"
            p.write_text(".sample{color:#fff}"*200)
            count,before,after=prepare(folder)
            self.assertEqual(count,1)
            self.assertLess(after,before)
            self.assertEqual(gzip.decompress(Path(str(p)+".gz").read_bytes()),p.read_bytes())
        url="/static/tiers/bronze.svg?v=0830"
        with self.client.get(url,base_url=self.base,headers={"Accept-Encoding":"identity"}) as plain:
            original=plain.data
            self.assertEqual(plain.status_code,200)
            self.assertIn("Accept-Encoding",plain.headers["Vary"])
            self.assertNotIn("Content-Encoding",plain.headers)
            self.assertLess(len(original),2048)
        if (Path(app.static_folder)/"tiers/bronze.svg.gz").is_file():
            with self.client.get(url,base_url=self.base,headers={"Accept-Encoding":"gzip"}) as packed:
                self.assertEqual(packed.status_code,200)
                self.assertEqual(packed.headers["Content-Encoding"],"gzip")
                self.assertEqual(packed.mimetype,"image/svg+xml")
                self.assertEqual(gzip.decompress(packed.data),original)
                self.assertLess(len(packed.data),len(original))
        with self.client.get("/login",base_url=self.base,headers={"Accept-Encoding":"gzip"}) as page:
            self.assertEqual(page.headers["Cache-Control"],"no-store")
            self.assertNotIn("Content-Encoding",page.headers)

    def test_webp_asset_headers_and_ranges(self):
        for name in ("bronze","silver","gold","platinum"):
            url="/static/tiers/"+name+".webp?v=0833"
            with self.subTest(asset=name):
                with self.client.get(url,base_url=self.base) as asset:
                    self.assertEqual(asset.status_code,200)
                    self.assertEqual(asset.mimetype,"image/webp")
                    self.assertEqual(asset.headers["X-Content-Type-Options"],"nosniff")
                    self.assertTrue(asset.data.startswith(b"RIFF"))
                    self.assertEqual(asset.data[8:12],b"WEBP")
                    size=len(asset.data)
                    self.assertEqual(int(asset.headers["Content-Length"]),size)
                with self.client.head(url,base_url=self.base) as head:
                    self.assertEqual(head.status_code,200)
                    self.assertEqual(head.mimetype,"image/webp")
                    self.assertEqual(int(head.headers["Content-Length"]),size)
                    self.assertEqual(head.data,b"")
                with self.client.get(url,base_url=self.base,headers={"Range":"bytes=0-11"}) as part:
                    self.assertEqual(part.status_code,206)
                    self.assertEqual(part.mimetype,"image/webp")
                    self.assertEqual(part.data[:4],b"RIFF")
                    self.assertEqual(part.data[8:12],b"WEBP")
        with self.client.get("/static/tiers/missing-qa-test.webp",base_url=self.base) as missing:
            self.assertEqual(missing.status_code,404)
            self.assertEqual(missing.headers["Cache-Control"],"no-store")

    def test_velocity_membership_and_guides(self):
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",("velocityuser","A","B","2000-01-01","velocity@example.com",PH.hash("test-user-password"),1))
        self.assertEqual(self.sign_in("velocityuser","test-user-password").status_code,303)
        for lang in ("fa","en"):
            with self.client.get("/subscriptions?lang="+lang,base_url=self.base) as response:
                self.assertEqual(response.status_code,200)
                html=response.get_data(as_text=True)
                self.assertIn("/static/velocity.css?v=0833",html)
                self.assertIn("/static/subscription-store.css?v=0837",html)
                self.assertIn("premium-store-header",html)
                self.assertIn("rank-quota",html)
                self.assertIn("subscription-catalog",html)
                self.assertEqual(html.count('class="plan-top"'),4)
                self.assertNotIn("/static/media-usage.css",html)
                for key in ("bronze","silver","gold","platinum"):
                    self.assertIn("/static/tiers/"+key+".webp?v=0833",html)
                    self.assertIn('name="product" value="'+key+'"',html)
                self.assertIn('action="/card/order"',html)
                for key in ("bronze","silver","gold","platinum"):
                    with self.client.get("/static/tiers/"+key+".webp?v=0833",base_url=self.base) as asset:
                        self.assertEqual(asset.status_code,200)
                        self.assertEqual(asset.mimetype,"image/webp")
                        self.assertEqual(asset.data[:4],b"RIFF")
                        self.assertEqual(asset.data[8:12],b"WEBP")
                        self.assertLess(len(asset.data),6000)
            with self.client.get("/audience?lang="+lang,base_url=self.base) as response:
                self.assertEqual(response.status_code,200)
                html=response.get_data(as_text=True)
                for value in ("https://kick.com/settings/developer","https://dev.twitch.tv/console/apps/create","https://console.cloud.google.com/apis/library/youtube.googleapis.com","https://console.cloud.google.com/apis/credentials","https://obsproject.com/download"):
                    self.assertIn(value,html)
                self.assertLess(html.index('id="audience-setup"'),html.index('id="audience-add"'))
                self.assertIn('name="kick_secret" type="password"',html)
                self.assertIn("Custom Browser Docks",html)
                self.assertIn("/api/audience/kick-webhook",html)
            with self.client.get("/?lang="+lang,base_url=self.base) as response:
                html=response.get_data(as_text=True)
                self.assertIn("/static/media-usage.css",html)
                self.assertNotIn("/static/velocity.css",html)
                self.assertNotIn("/static/hls.min.js",html)

    def test_static_cache_only(self):
        with self.client.get("/static/portal.css?v=0828",base_url=self.base) as r:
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
        expected_user=["home","servers","user_destinations","my_stream","audience","subscriptions","traffic_shop","telegram_link","transactions","profile"]
        expected_admin=["home","servers","destinations","telegram_link","transactions","billing_admin","traffic_admin","profile","stream","audience","subscription_admin"]
        for username,password,expected in (("navcustomer","test-user-password",expected_user),("navadmin","test-user-password",expected_admin),("Darvish","test-admin-secret",expected_admin+["user_directory","telegram_settings"])):
            self.client=app.test_client()
            self.assertEqual(self.sign_in(username,password).status_code,303)
            for lang in ("fa","en"):
                response=self.client.get("/?lang="+lang,base_url=self.base)
                self.assertEqual(response.status_code,200)
                html=response.get_data(as_text=True)
                self.assertEqual(re.findall(r'data-nav="([^"]+)"',html),expected)
                for endpoint in expected:
                    with app.test_request_context():
                        from flask import url_for
                        path=url_for("index",page=endpoint) if endpoint in ("stream","destinations") else url_for(endpoint)
                    with self.subTest(role=username,lang=lang,path=path):
                        page_response=self.client.get(path,base_url=self.base,query_string={"lang":lang})
                        self.assertEqual(page_response.status_code,200)
                        page_html=page_response.get_data(as_text=True)
                        self.assertNotIn('class="workspace-topbar"',page_html)
                        self.assertNotIn('id="workspace-clock"',page_html)
                        self.assertIn('class="page-title-sr"',page_html)
                        self.assertIn('id="menu"',page_html)
                        self.assertIn('/static/precision.css?v=0823',page_html)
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
    def test_bundled_typography(self):
        for lang,font in (("fa","noto-sans-arabic-arabic-wght-normal.woff2"),("en","noto-sans-latin-wght-normal.woff2")):
            r=self.client.get("/login?lang="+lang,base_url=self.base)
            self.assertEqual(r.status_code,200)
            html=r.get_data(as_text=True)
            self.assertIn("/static/typography.css?v=0837",html)
            self.assertIn('/static/fonts/'+font+'?v=088',html)
            self.assertNotIn("iranian-sans.ttf",html)
        for font in ("noto-sans-arabic-arabic-wght-normal.woff2","noto-sans-arabic-latin-wght-normal.woff2","noto-sans-latin-wght-normal.woff2"):
            with self.client.get("/static/fonts/"+font+"?v=088",base_url=self.base) as r:
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.data[:4],b"wOF2")
                self.assertIn("public",r.headers["Cache-Control"])
        with self.client.get("/static/typography.css?v=0837",base_url=self.base) as r:
            self.assertEqual(r.status_code,200)
            css=r.get_data(as_text=True)
        import re
        # CSS whitespace around declarations has no semantic significance.
        faces=re.findall(r"@font-face\s*\{([^}]+)\}",css)
        self.assertEqual(len(faces),3)
        for face in faces:
            self.assertRegex(face,r"(?:^|;)\s*font-display\s*:\s*swap\s*(?:;|$)")
        tokens={"--type-h1":"28px","--type-h2":"24px","--type-h3":"18px","--type-h4":"16px","--type-h5":"14px","--type-h6":"12px","--type-card":"18px","--type-body":"14px","--type-caption":"12px","--type-stat":"32px","--weight-regular":"400","--weight-medium":"500","--weight-semibold":"600","--weight-bold":"700"}
        for name,value in tokens.items():
            self.assertRegex(css,re.escape(name)+r"\s*:\s*"+re.escape(value)+r"\s*(?:;|})")
        self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
        profile=self.client.get("/profile",base_url=self.base).get_data(as_text=True)
        self.assertNotIn("/admin/appearance/font",profile)
        self.assertIn("/static/typography.css?v=0837",profile)
    def test_audience_and_extension_permissions(self):
        import secrets,time
        from audience import init_audience
        from billing import extend_subscriptions
        with connect() as db:
            for username in ("audienceone","audiencetwo"):
                db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",(username,"A","B","2000-01-01",username+"@example.com",PH.hash("test-user-password"),1))
            one=db.execute("SELECT id FROM users WHERE username='audienceone'").fetchone()[0]
            two=db.execute("SELECT id FROM users WHERE username='audiencetwo'").fetchone()[0]
            db.execute("INSERT OR IGNORE INTO audience_channels(user_id,platform,channel) VALUES (?,'youtube','abcdefghijk')",(two,))
            cid=db.execute("SELECT id FROM audience_channels WHERE user_id=?",(two,)).fetchone()[0]
        self.assertEqual(self.sign_in("audienceone","test-user-password").status_code,303)
        self.assertEqual(self.client.get("/admin/subscriptions",base_url=self.base).status_code,403)
        self.assertEqual(self.client.get("/api/audience/"+str(cid),base_url=self.base).status_code,404)
        self.assertEqual(self.client.get("/audience",base_url=self.base).status_code,200)
        with connect() as db:
            with self.assertRaises(PermissionError):extend_subscriptions(db,one,"single",two,5,secrets.token_urlsafe(24),"bronze")
        self.client=app.test_client()
        self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
        self.assertEqual(self.client.get("/admin/subscriptions?q=audiencetwo",base_url=self.base).status_code,200)
        with connect() as db:
            token=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session").value),)).fetchone()[0]
            db.execute("UPDATE users SET plan='bronze',subscription_start=?,subscription_end=? WHERE id=?",(int(time.time())-10,int(time.time())+86400,two))
            old=db.execute("SELECT subscription_end FROM users WHERE id=?",(two,)).fetchone()[0]
        data={"csrf":token,"scope":"single","target":str(two),"days":"5","nonce":secrets.token_urlsafe(24)}
        for _ in range(2):
            response=self.client.post("/admin/subscriptions",base_url=self.base,data=data,follow_redirects=True)
            self.assertEqual(response.status_code,200)
            self.assertIn("notice good",response.get_data(as_text=True))
        with connect() as db:
            self.assertEqual(db.execute("SELECT subscription_end FROM users WHERE id=?",(two,)).fetchone()[0],old+5*86400)
            self.assertEqual(db.execute("SELECT count(*) FROM extension_audit WHERE batch=?",(data["nonce"],)).fetchone()[0],1)
        self.assertEqual(self.client.post("/admin/subscriptions",base_url=self.base,data={"csrf":token,"scope":"all","days":"5","nonce":secrets.token_urlsafe(24)}).status_code,400)
    def test_precision_dashboard_scope(self):
        from app import BOX
        import time
        with connect() as db:
            for username in ("precisionone","precisiontwo"):
                db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",(username,"A","B","2000-01-01",username+"@example.com",PH.hash("test-user-password"),1))
            ids=[db.execute("SELECT id FROM users WHERE username=?",(u,)).fetchone()[0] for u in ("precisionone","precisiontwo")]
            target=BOX.encrypt(b"rtmps://abc.global-contribute.live-video.net:443/app/hidden-test-key")
            for uid,name in zip(ids,("Precision own destination","Precision other destination")):
                db.execute("INSERT INTO cluster_destinations(user_id,platform,target,enabled,name) VALUES (?,?,?,?,?)",(uid,"kick",target,1,name))
        self.assertEqual(self.sign_in("precisionone","test-user-password").status_code,303)
        for lang in ("fa","en"):
            html=self.client.get("/?lang="+lang,base_url=self.base).get_data(as_text=True)
            self.assertIn('id="overview-live"',html)
            self.assertIn('id="overview-outputs"',html)
            self.assertIn("Precision own destination",html)
            self.assertNotIn("Precision other destination",html)
            self.assertNotIn("hidden-test-key",html)
            self.assertNotIn('id="overview-preview"',html)
            self.assertIn('/static/overview.js?v=0844',html)
        self.client=app.test_client()
        self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
        html=self.client.get("/",base_url=self.base).get_data(as_text=True)
        self.assertIn('id="overview-preview"',html)
        self.assertNotIn("Precision own destination",html)
        self.assertNotIn("hidden-test-key",html)
    def test_sidebar_profile_roles_and_entitlement(self):
        import time
        now=int(time.time())
        with connect() as db:
            for username,role in (("sidebaractive","user"),("sidebarexpired","user"),("sidebaradmin","admin")):
                db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created,role) VALUES (?,?,?,?,?,?,?,?)",(username,"A","B","2000-01-01",username+"@example.com",PH.hash("test-user-password"),1,role))
            db.execute("UPDATE users SET plan='gold',subscription_start=?,subscription_end=? WHERE username='sidebaractive'",(now-60,now+7*86400))
            db.execute("UPDATE users SET plan='gold',subscription_start=?,subscription_end=? WHERE username='sidebarexpired'",(now-86400,now-1))
        for username,password,role,state,days,limit in (
            ("sidebaractive","test-user-password","user","active","7","4"),
            ("sidebarexpired","test-user-password","user","inactive","0","0"),
            ("sidebaradmin","test-user-password","admin","management","—",str(app.config["ADMIN_MAX_DESTINATIONS"])),
            ("Darvish","test-admin-secret","owner","management","—",str(app.config["ADMIN_MAX_DESTINATIONS"])),
        ):
            self.client=app.test_client()
            self.assertEqual(self.sign_in(username,password).status_code,303)
            for lang in ("fa","en"):
                html=self.client.get("/?lang="+lang,base_url=self.base).get_data(as_text=True)
                self.assertIn('data-profile-role="'+role+'"',html)
                self.assertIn('data-profile-state="'+state+'"',html)
                self.assertIn('data-profile-days="'+days+'"',html)
                self.assertIn('data-profile-limit="'+limit+'"',html)
                self.assertIn("/static/sidebar-profile.css?v=0819",html)
                self.assertLess(html.index('id="sidebar-account-card"'),html.index('action="/logout"'))
                if state=="management":
                    self.assertIn("Shared output limit" if lang=="en" else "سقف مشترک خروجی",html)
                if username=="sidebaractive":
                    self.assertIn("Gold" if lang=="en" else "طلایی",html)
                    self.assertNotIn("sidebarexpired@example.com",html)
    def test_aurora_panel_styles(self):
        with self.client.get("/static/panel.css?v=0811",base_url=self.base) as r:
            self.assertEqual(r.status_code,200)
            self.assertIn(".panel-ui",r.get_data(as_text=True))
            self.assertIn("public",r.headers["Cache-Control"])
        self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
        for lang in ("fa","en"):
            for path in ("/","/servers","/manage/stream","/manage/destinations","/audience","/admin/subscriptions","/admin/billing","/admin/users","/admin/telegram","/transactions","/telegram","/profile"):
                with self.subTest(path=path,lang=lang):
                    r=self.client.get(path+"?lang="+lang,base_url=self.base)
                    self.assertEqual(r.status_code,200)
                    html=r.get_data(as_text=True)
                    self.assertIn('class="panel-ui"',html)
                    self.assertIn("/static/panel.css?v=0811",html)
                    self.assertIn('id="panel-sidebar"',html)
                    self.assertIn('class="sidebar-profile"',html)
                    self.assertIn('/static/precision.css?v=0823',html)
                    self.assertNotIn('class="workspace-topbar"',html)
                    self.assertNotIn('id="workspace-clock"',html)
                    self.assertNotIn('/static/precision.js',html)
                    self.assertIn('class="page-title-sr"',html)
                    self.assertIn('id="menu"',html)
                    self.assertNotIn('class="panel-header"',html)
                    self.assertNotIn('class="dash-identity"',html)
    def test_server_rename_and_new_subscription_result(self):
        import secrets,time
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",("renamecustomer","A","B","2000-01-01","renamecustomer@example.com",PH.hash("test-user-password"),1))
            uid=db.execute("SELECT id FROM users WHERE username='renamecustomer'").fetchone()[0]
            db.execute("UPDATE users SET plan=NULL,subscription_start=NULL,subscription_end=NULL WHERE id=?",(uid,))
            node=db.execute("INSERT INTO nodes(name,region,capacity,token_hash,domain) VALUES (?,?,?,?,?)",("rename-test-"+secrets.token_hex(4),"",100,digest(secrets.token_hex(32)),"rename-"+secrets.token_hex(4)+".example.com")).lastrowid
            original=db.execute("SELECT domain,token_hash FROM nodes WHERE id=?",(node,)).fetchone()
        self.assertEqual(self.sign_in("renamecustomer","test-user-password").status_code,303)
        with connect() as db:
            csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session").value),)).fetchone()[0]
        self.assertEqual(self.client.post("/admin/nodes/"+str(node)+"/rename",base_url=self.base,data={"csrf":csrf,"name":"Forbidden"}).status_code,403)
        self.client=app.test_client()
        self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
        with connect() as db:
            csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session").value),)).fetchone()[0]
        self.assertIn("node_notice=invalid",self.client.post("/admin/nodes/"+str(node)+"/rename",base_url=self.base,data={"csrf":csrf,"name":"  "}).location)
        flag_name="🇫🇮 Finland · "+str(node)
        response=self.client.post("/admin/nodes/"+str(node)+"/rename",base_url=self.base,data={"csrf":csrf,"name":flag_name},follow_redirects=True)
        self.assertEqual(response.status_code,200)
        with connect() as db:
            updated=db.execute("SELECT name,domain,token_hash FROM nodes WHERE id=?",(node,)).fetchone()
            self.assertEqual(updated["name"],flag_name)
            self.assertEqual((updated["domain"],updated["token_hash"]),tuple(original))
        nodes=self.client.get("/api/nodes",base_url=self.base).get_json()["nodes"]
        self.assertEqual(next(n["name"] for n in nodes if n["id"]==node),flag_name)
        for lang in ("fa","en"):
            with self.client.get("/servers?lang="+lang,base_url=self.base) as page:
                self.assertIn("/static/country-flags.css?v=1",page.get_data(as_text=True))
                self.assertIn('id="node-rename-name" name="name" dir="auto"',page.get_data(as_text=True))
        with self.client.get("/static/country-flags.css?v=1",base_url=self.base) as css:
            self.assertEqual(css.status_code,200)
            self.assertIn("U+1F1E6-1F1FF",css.get_data(as_text=True))
        with self.client.get("/static/fonts/TwemojiCountryFlags.woff2?v=1",base_url=self.base) as font:
            self.assertEqual(font.status_code,200)
            self.assertEqual(font.data[:4],b"wOF2")
        data={"csrf":csrf,"scope":"single","target":str(uid),"days":"7","fallback":"gold","nonce":secrets.token_urlsafe(24),"q":"renamecustomer"}
        for lang in ("fa","en"):
            response=self.client.post("/admin/subscriptions?lang="+lang,base_url=self.base,data=data,follow_redirects=True)
            self.assertEqual(response.status_code,200)
            self.assertIn("notice good",response.get_data(as_text=True))
        with connect() as db:
            row=db.execute("SELECT plan,subscription_start,subscription_end FROM users WHERE id=?",(uid,)).fetchone()
            self.assertEqual(row["plan"],"gold")
            self.assertEqual(row["subscription_end"]-row["subscription_start"],7*86400)
    def test_admin_destination_edit(self):
        from app import BOX,jobs,retry
        from unittest.mock import Mock
        self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
        with connect() as db:
            csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session").value),)).fetchone()[0]
            target=BOX.encrypt(b"rtmps://old-ingest.global-contribute.live-video.net:443/app/old-secret-key")
            i=db.execute("INSERT INTO destinations(name,platform,target,enabled) VALUES (?,?,?,1)",("Edit test","kick",target)).lastrowid
            other=db.execute("INSERT INTO destinations(name,platform,target,enabled) VALUES (?,?,?,1)",("Other test","twitch",BOX.encrypt(b"rtmp://live.twitch.tv/app/other-secret"))).lastrowid
        path="/destinations/"+str(i)+"/edit"
        job,other_job=Mock(),Mock()
        job.usage_id="a"*32
        job.usage_bytes.return_value=12345
        jobs[i]=job;jobs[other]=other_job
        try:
            html=self.client.get("/manage/destinations?lang=en",base_url=self.base).get_data(as_text=True)
            self.assertIn(path,html)
            self.assertNotIn('name="name"',html)
            self.assertIn("/static/destination-form.css?v=0830",html)
            self.assertNotIn("old-secret-key",html)
            data={"csrf":csrf,"name":"Renamed","platform":"kick","server":"","key":""}
            self.assertEqual(self.client.post(path,base_url=self.base,data={**data,"csrf":"wrong"}).status_code,403)
            r=self.client.post(path,base_url=self.base,data=data,follow_redirects=True)
            self.assertEqual(r.status_code,200)
            self.assertIn("Destination updated.",r.get_data(as_text=True))
            job.stop.assert_not_called()
            self.assertIn(i,jobs)
            with connect() as db:
                row=db.execute("SELECT * FROM destinations WHERE id=?",(i,)).fetchone()
                self.assertEqual((row["name"],row["target"],row["enabled"]),("Edit test",target,1))
            for invalid in ({"platform":"twitch"},{"server":"rtmps://example.com/app"},{"server":"https://example.com","key":"bad"},{"server":"rtmps://example.com/new","key":"replacement-secret"},{"server":"rtmps://new-ingest.global-contribute.live-video.net:443/wrong","key":"replacement-secret"}):
                self.assertIn("edit_notice=invalid",self.client.post(path,base_url=self.base,data={**data,**invalid}).location)
            job.stop.assert_not_called()
            self.assertIn(i,jobs)
            with connect() as db:
                self.assertEqual(db.execute("SELECT target FROM destinations WHERE id=?",(i,)).fetchone()[0],target)
            r=self.client.post(path,base_url=self.base,data={**data,"server":"rtmps://new-ingest.global-contribute.live-video.net/","key":"replacement-secret"},follow_redirects=True)
            self.assertEqual(r.status_code,200)
            self.assertIn("Destination updated.",r.get_data(as_text=True))
            self.assertNotIn("replacement-secret",r.get_data(as_text=True))
            job.stop.assert_called_once()
            other_job.stop.assert_not_called()
            self.assertNotIn(i,jobs)
            with connect() as db:
                row=db.execute("SELECT * FROM destinations WHERE id=?",(i,)).fetchone()
                self.assertEqual(BOX.decrypt(row["target"]),b"rtmps://new-ingest.global-contribute.live-video.net:443/app/replacement-secret")
                self.assertEqual(row["enabled"],1)
                self.assertEqual(row["name"],"Kick")
                self.assertEqual(db.execute("SELECT bytes FROM media_usage_cursors WHERE scope=0 AND source='admin-output' AND session=?",(job.usage_id,)).fetchone()[0],12345)
        finally:
            jobs.pop(i,None);jobs.pop(other,None);retry.pop(i,None);retry.pop(other,None)
            with connect() as db:db.execute("DELETE FROM destinations WHERE id IN (?,?)",(i,other))
    def test_customer_destination_edit(self):
        import time
        from app import BOX
        now=int(time.time())
        with connect() as db:
            for username in ("desteditone","destedittwo"):
                db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",(username,"A","B","2000-01-01",username+"@example.com",PH.hash("test-user-password"),1))
            uid=db.execute("SELECT id FROM users WHERE username='desteditone'").fetchone()[0]
            other=db.execute("SELECT id FROM users WHERE username='destedittwo'").fetchone()[0]
            db.execute("UPDATE users SET plan='bronze',subscription_start=?,subscription_end=? WHERE id=?",(now-10,now+86400,uid))
            target=BOX.encrypt(b"rtmps://a.rtmps.youtube.com/live2/old-secret")
            i=db.execute("INSERT INTO cluster_destinations(user_id,platform,target,enabled) VALUES (?,?,?,0)",(uid,"youtube",target)).lastrowid
            other_id=db.execute("INSERT INTO cluster_destinations(user_id,platform,target) VALUES (?,?,?)",(other,"youtube",target)).lastrowid
        self.assertEqual(self.sign_in("desteditone","test-user-password").status_code,303)
        path="/my-stream/destinations/"+str(i)+"/edit"
        with connect() as db:
            csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session").value),)).fetchone()[0]
        page=self.client.get("/my-destinations?lang=en",base_url=self.base).get_data(as_text=True)
        for p in ("aparat","kick","youtube","telelive","twitch"):
            self.assertIn('value="'+p+'"',page)
        health=self.client.get("/api/my-stream/outputs",base_url=self.base).get_json()["destinations"]
        self.assertIn(str(i),health)
        self.assertNotIn(str(other_id),health)
        data={"csrf":csrf,"name":"My stream","platform":"youtube","server":"","key":""}
        html=self.client.get("/my-destinations?lang=en",base_url=self.base).get_data(as_text=True)
        self.assertIn(path,html);self.assertNotIn("old-secret",html)
        self.assertNotIn('name="name"',html)
        self.assertIn("/static/destination-form.css?v=0830",html)
        self.assertIn('class="destination-fields"',html)
        self.assertNotIn("/my-stream/destinations/"+str(other_id)+"/edit",html)
        self.assertEqual(self.client.post("/my-stream/destinations/"+str(other_id)+"/edit",base_url=self.base,data=data).status_code,404)
        self.assertEqual(self.client.post("/destinations/1/edit",base_url=self.base,data=data).status_code,403)
        self.assertEqual(self.client.post(path,base_url=self.base,data={**data,"csrf":"bad"}).status_code,403)
        for invalid in ({"platform":"kick"},{"server":"rtmp://127.0.0.1/app","key":"abc"},{"key":"abc"}):
            self.assertIn("edit_notice=invalid",self.client.post(path,base_url=self.base,data={**data,**invalid}).location)
        self.assertEqual(self.client.post(path,base_url=self.base,data=data,follow_redirects=True).status_code,200)
        with connect() as db:
            row=db.execute("SELECT * FROM cluster_destinations WHERE id=?",(i,)).fetchone()
            self.assertEqual((row["name"],row["target"],row["enabled"]),("",target,0))
        data.update(platform="twitch",server="rtmp://live.twitch.tv/app",key="new-key")
        response=self.client.post(path,base_url=self.base,data=data,follow_redirects=True)
        self.assertEqual(response.status_code,200)
        self.assertNotIn("new-key",response.get_data(as_text=True))
        with connect() as db:
            row=db.execute("SELECT * FROM cluster_destinations WHERE id=?",(i,)).fetchone()
            self.assertEqual((row["platform"],BOX.decrypt(row["target"]),row["enabled"]),("twitch",b"rtmp://live.twitch.tv/app/new-key",0))
            self.assertEqual(row["name"],"Twitch")
        # A new destination needs only platform, URL and key.
        r=self.client.post("/my-stream/destinations",base_url=self.base,data={"csrf":csrf,"platform":"youtube","server":"rtmps://a.rtmps.youtube.com/live2","key":"second-key"})
        self.assertEqual(r.status_code,303)
        with connect() as db:
            added=db.execute("SELECT id,name FROM cluster_destinations WHERE user_id=? AND id!=?",(uid,i)).fetchone()
            self.assertEqual(added["name"],"YouTube")
            db.execute("DELETE FROM cluster_destinations WHERE id=?",(added["id"],))
        endpoint="/my-stream/destinations"
        aparat={"csrf":csrf,"platform":"aparat","server":" rtmp://rtmp.cdn.asset.aparat.com/event/ ","key":" sample.key?token=abc&event=9 "}
        for lang in ("fa","en"):
            for field,value,code in (("server","rtmp://127.0.0.1/event","aparat_server"),("key","secret/path","aparat_key")):
                result=self.client.post(endpoint+"?lang="+lang,base_url=self.base,data={**aparat,field:value},headers={"Accept":"application/json"})
                self.assertEqual(result.status_code,400)
                self.assertEqual(result.json["error"],code)
                self.assertIn("آپارات" if lang=="fa" else "Aparat",result.json["message"])
                self.assertNotIn("secret/path",result.get_data(as_text=True))
            result=self.client.post(endpoint+"?lang="+lang,base_url=self.base,data={**aparat,"server":"rtmp://127.0.0.1/event"})
            self.assertEqual(result.status_code,400)
            html=result.get_data(as_text=True)
            self.assertIn('class="dr-notice-title"',html)
            self.assertIn("notices.css?v=0839",html)
            self.assertIn("آپارات" if lang=="fa" else "Aparat",html)
        result=self.client.post(endpoint,base_url=self.base,data=aparat)
        self.assertEqual(result.status_code,303)
        with connect() as db:
            added=db.execute("SELECT id,target FROM cluster_destinations WHERE user_id=? AND platform='aparat'",(uid,)).fetchone()
            self.assertEqual(BOX.decrypt(added["target"]),b"rtmp://rtmp.cdn.asset.aparat.com:443/event/sample.key?token=abc&event=9")
            db.execute("DELETE FROM cluster_destinations WHERE id=?",(added["id"],))
            db.execute("UPDATE users SET subscription_end=? WHERE id=?",(now-1,uid))
        self.assertEqual(self.client.post(path,base_url=self.base,data=data).status_code,403)
        with connect() as db:db.execute("DELETE FROM cluster_destinations WHERE id IN (?,?)",(i,other_id))
    def test_verified_combined_obs_dock(self):
        from unittest.mock import patch
        from app import BOX
        import time
        with connect() as db:
            for username in ("dockone","docktwo"):
                db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",(username,"A","B","2000-01-01",username+"@example.com",PH.hash("test-user-password"),1))
            uid,other=[db.execute("SELECT id FROM users WHERE username=?",(u,)).fetchone()[0] for u in ("dockone","docktwo")]
            cid=db.execute("INSERT INTO audience_channels(user_id,platform,channel) VALUES (?,'kick','dock-test')",(uid,)).lastrowid
            other_cid=db.execute("INSERT INTO audience_channels(user_id,platform,channel) VALUES (?,'kick','other-dock')",(other,)).lastrowid
        self.assertEqual(self.sign_in("dockone","test-user-password").status_code,303)
        with connect() as db:
            csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session").value),)).fetchone()[0]
        path="/audience/"+str(cid)+"/dock"
        self.assertEqual(self.client.post(path,base_url=self.base,data={"csrf":"wrong","action":"verify"}).status_code,403)
        self.assertEqual(self.client.post("/audience/"+str(other_cid)+"/dock",base_url=self.base,data={"csrf":csrf,"action":"verify"}).status_code,404)
        failure=self.client.post(path,base_url=self.base,data={"csrf":csrf,"action":"verify"})
        self.assertIn("dock_credentials",failure.location)
        self.assertEqual(self.client.get(failure.location,base_url=self.base).status_code,200)
        with connect() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM audience_docks WHERE channel_id=?",(cid,)).fetchone())
            db.execute("DELETE FROM audience_dock_attempts WHERE user_id=?",(uid,))
            for k,v in (("kick_client","test-client"),("kick_secret","hidden-test-secret")):
                db.execute("INSERT INTO audience_credentials VALUES (?,?,?)",(uid,k,BOX.encrypt(v.encode())))
        from audience import DockVerificationError
        from diagnostics import LOCAL
        with patch("audience.verify_dock_channel",side_effect=DockVerificationError("subscription_create","authentication",403)),patch.object(LOCAL,"add") as log:
            response=self.client.post(path,base_url=self.base,headers={"Accept":"application/json"},data={"csrf":csrf,"action":"verify"})
            self.assertEqual(response.status_code,400)
            self.assertEqual(response.json["error"],"dock_blocked")
            log.assert_called_once_with("audience_verification_failed",platform="kick",reason="authentication",api_stage="subscription_create",status=403)
        with connect() as db:db.execute("DELETE FROM audience_dock_attempts WHERE user_id=?",(uid,))
        with patch("audience.verify_dock_channel",return_value=(123,"subscription-test")) as verify:
            result=self.client.post(path,base_url=self.base,data={"csrf":csrf,"action":"verify"})
            self.assertIn("dock_ready",result.location)
            verify.assert_called_once_with("kick","dock-test",{"kick_client":"test-client","kick_secret":"hidden-test-secret"})
        with connect() as db:
            token=BOX.decrypt(db.execute("SELECT token FROM audience_docks WHERE channel_id=?",(cid,)).fetchone()[0]).decode()
        guest=app.test_client()
        dock="/obs/dock/"+token
        status="/api/obs/dock/"+token
        messages=status+"/messages"
        response=guest.get(dock,base_url=self.base)
        self.assertEqual(response.status_code,200)
        self.assertIn("no-store",response.headers["Cache-Control"])
        html=response.get_data(as_text=True)
        self.assertIn('id="dock-chat"',html)
        chat_only=dock+"/chat"
        self.assertIn('id="dock-count"',html)
        for lang in ("fa","en"):
            panel=self.client.get("/audience?lang="+lang,base_url=self.base)
            self.assertEqual(panel.status_code,200)
            self.assertIn("frame-src 'self'",panel.headers["Content-Security-Policy"])
            self.assertIn('data-chat="'+chat_only+"?lang="+lang+'"',panel.get_data(as_text=True))
            self.assertIn(self.base.rstrip("/")+chat_only,panel.get_data(as_text=True))
            for url in (chat_only,chat_only+"/"):
                resp=guest.get(url+"?lang="+lang,base_url=self.base)
                self.assertEqual(resp.status_code,200)
                self.assertIn("frame-ancestors 'self'",resp.headers["Content-Security-Policy"])
                self.assertEqual(resp.headers["Referrer-Policy"],"no-referrer")
                self.assertIn("no-store",resp.headers["Cache-Control"])
                body=resp.get_data(as_text=True)
                self.assertIn('data-chat-only="1"',body)
                self.assertIn('id="dock-chat"',body)
                self.assertNotIn('id="dock-count"',body)
                self.assertNotIn("hidden-test-secret",body)
        self.assertEqual(guest.get("/obs/dock/invalid/chat",base_url=self.base).status_code,404)
        self.assertEqual(guest.get("/api/obs/dock/invalid/messages",base_url=self.base).json["error"],"dock_link_invalid")
        self.assertEqual(guest.get("/api/obs/malformed",base_url=self.base).status_code,404)
        self.assertNotIn("hidden-test-secret",html)
        self.assertEqual(guest.get("/api/status",base_url=self.base).status_code,401)
        with patch("audience.measure",return_value={"state":"live","viewers":23}):
            self.assertEqual(guest.get(status,base_url=self.base).json["viewers"],23)
        hook="/api/audience/kick-webhook"
        headers={"Kick-Event-Type":"chat.message.sent","Kick-Event-Version":"1","Kick-Event-Subscription-Id":"subscription-test"}
        event={"broadcaster":{"user_id":123,"channel_slug":"dock-test"},"message_id":"message-test","sender":{"username":"viewer"},"content":"<script>test</script>"}
        with patch("audience.verify_kick_event",return_value=False):
            self.assertEqual(guest.post(hook,base_url=self.base,headers=headers,json=event).status_code,403)
        self.assertEqual(guest.get(messages,base_url=self.base).json["messages"],[])
        with patch("audience.verify_kick_event",return_value=True):
            for _ in range(2):
                self.assertEqual(guest.post(hook,base_url=self.base,headers=headers,json=event).status_code,204)
            wrong={**event,"message_id":"wrong-message","broadcaster":{"user_id":124,"channel_slug":"dock-test"}}
            self.assertEqual(guest.post(hook,base_url=self.base,headers=headers,json=wrong).status_code,204)
        result=guest.get(messages,base_url=self.base).json["messages"]
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["content"],"<script>test</script>")
        self.assertEqual(self.client.post(path,base_url=self.base,data={"csrf":csrf,"action":"revoke"}).status_code,303)
        for url in (dock,status,messages,chat_only,chat_only+"/"):
            self.assertEqual(guest.get(url,base_url=self.base).status_code,404)
        with connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM audience_dock_messages WHERE channel_id=?",(cid,)).fetchone()[0],0)

    def test_managed_kick_popout_shared_credentials_and_revocation(self):
        from unittest.mock import patch
        from app import BOX
        import secrets,time
        from audience import effective_credentials,overlay_digest
        def csrf(client):
            with connect() as db:
                return db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(client.get_cookie("dr_session").value),)).fetchone()[0]
        self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
        owner=self.client
        route="/audience/shared-kick"
        secret="shared-test-secret"
        self.assertEqual(owner.post(route,base_url=self.base,data={"csrf":"wrong","enabled":"1"}).status_code,403)
        self.assertEqual(owner.post(route,base_url=self.base,data={"csrf":csrf(owner),"kick_client":"shared-client","kick_secret":secret,"enabled":"1"}).status_code,303)
        def cleanup():
            with connect() as db:
                db.execute("DELETE FROM audience_docks WHERE channel_id IN (SELECT channel_id FROM audience_shared_docks)")
                db.execute("DELETE FROM audience_shared_kick")
        self.addCleanup(cleanup)
        with connect() as db:
            self.assertNotEqual(db.execute("SELECT secret FROM audience_shared_kick").fetchone()[0],secret.encode())
            for name in ("managedkickone","managedkicktwo"):
                db.execute("INSERT INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",(name,"A","B","2000-01-01",name+"@example.com",PH.hash("test-user-password"),1))
        guests=[];ids=[];tokens=[];clients=[]
        for name in ("managedkickone","managedkicktwo"):
            self.client=app.test_client()
            self.assertEqual(self.sign_in(name,"test-user-password").status_code,303)
            clients.append(self.client)
            self.assertEqual(self.client.post(route,base_url=self.base,data={"csrf":csrf(self.client),"enabled":"1"}).status_code,403)
            with patch("audience.verify_dock_channel",return_value=(123,"managed-sub")) as verify:
                response=self.client.post("/audience/add",base_url=self.base,data={"csrf":csrf(self.client),"url":"https://kick.com/popout/darviishh/chat"})
                self.assertIn("dock_ready",response.location)
                verify.assert_called_once_with("kick","darviishh",{"kick_client":"shared-client","kick_secret":secret})
            with connect() as db:
                row=db.execute("SELECT c.id,c.user_id,d.token FROM audience_channels c JOIN users u ON u.id=c.user_id JOIN audience_docks d ON d.channel_id=c.id WHERE u.username=?",(name,)).fetchone()
                ids.append(row["id"])
                tokens.append(BOX.decrypt(row["token"]).decode())
                self.assertEqual(effective_credentials(db,row["user_id"],"kick")[0],"shared")
                self.assertEqual(db.execute("SELECT count(*) FROM audience_credentials WHERE user_id=?",(row["user_id"],)).fetchone()[0],0)
            for lang in ("fa","en"):
                page=self.client.get("/audience?lang="+lang,base_url=self.base).get_data(as_text=True)
                self.assertNotIn(secret,page)
                self.assertNotIn("shared-client",page)
                self.assertNotIn('id="managed-kick"',page)
                self.assertIn("/obs/dock/"+tokens[-1],page)
            guest=app.test_client();guests.append(guest)
            page=guest.get("/obs/dock/"+tokens[-1],base_url=self.base)
            self.assertEqual(page.status_code,200)
            self.assertNotIn("kick.com",page.get_data(as_text=True))
            self.assertIn('id="dock-count"',page.get_data(as_text=True))
            with patch("audience.measure",return_value={"state":"live","viewers":37}) as measure:
                self.assertEqual(guest.get("/api/obs/dock/"+tokens[-1],base_url=self.base).json["viewers"],37)
                measure.assert_called_once_with("kick","darviishh",{"kick_client":"shared-client","kick_secret":secret})
        self.assertNotEqual(tokens[0],tokens[1])
        headers={"Kick-Event-Type":"chat.message.sent","Kick-Event-Version":"1","Kick-Event-Subscription-Id":"managed-sub"}
        event={"broadcaster":{"user_id":123,"channel_slug":"darviishh"},"message_id":"managed-msg","sender":{"username":"viewer"},"content":"hi"}
        with patch("audience.verify_kick_event",return_value=True):
            self.assertEqual(guests[0].post("/api/audience/kick-webhook",base_url=self.base,headers=headers,json=event).status_code,204)
        for guest,token in zip(guests,tokens):
            self.assertEqual(guest.get("/api/obs/dock/"+token+"/messages",base_url=self.base).json["messages"][0]["content"],"hi")
        self.assertEqual(clients[0].post("/audience/"+str(ids[0])+"/dock",base_url=self.base,data={"csrf":csrf(clients[0]),"action":"revoke"}).status_code,303)
        self.assertEqual(guests[0].get("/obs/dock/"+tokens[0],base_url=self.base).status_code,404)
        self.assertEqual(guests[1].get("/obs/dock/"+tokens[1],base_url=self.base).status_code,200)
        # A personal credential set remains independent of the shared app.
        with connect() as db:
            uid=db.execute("SELECT user_id FROM audience_channels WHERE id=?",(ids[0],)).fetchone()[0]
            db.executemany("INSERT INTO audience_credentials VALUES (?,?,?)",[(uid,"kick_client",BOX.encrypt(b"own-client")),(uid,"kick_secret",BOX.encrypt(b"own-secret"))])
            self.assertEqual(effective_credentials(db,uid,"kick")[0],"own")
            own=secrets.token_urlsafe(32)
            db.execute("INSERT INTO audience_docks VALUES (?,?,?,?,?,?)",(ids[0],overlay_digest(own),BOX.encrypt(own.encode()),int(time.time()),123,"personal-sub"))
        self.assertEqual(owner.post(route,base_url=self.base,data={"csrf":csrf(owner)}).status_code,303)
        self.assertEqual(guests[1].get("/obs/dock/"+tokens[1],base_url=self.base).status_code,404)
        self.assertEqual(guests[0].get("/obs/dock/"+own,base_url=self.base).status_code,200)

    def test_kick_developer_shortcut_both_roles(self):
        with connect() as db:
            db.execute("INSERT INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",("kickguideqa","A","B","2000-01-01","kickguideqa@example.com",PH.hash("test-user-password"),1))
        for username,password,expected in (("Darvish","test-admin-secret",2),("kickguideqa","test-user-password",1)):
            self.client=app.test_client()
            self.assertEqual(self.sign_in(username,password).status_code,303)
            for lang in ("fa","en"):
                result=self.client.get("/audience?lang="+lang,base_url=self.base)
                self.assertEqual(result.status_code,200)
                # The exact direct link is identical in each localized role.
                html=result.get_data(as_text=True)
                self.assertEqual(html.count('data-kick-create href="https://kick.com/settings/developer" target="_blank" rel="noopener noreferrer"'),expected)
                self.assertEqual(html.count('href="https://docs.kick.com/getting-started/kick-apps-setup"'),expected)
                self.assertIn("2FA",html)

    def test_obs_viewer_link(self):
        from unittest.mock import patch
        from app import BOX
        import re
        self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
        with connect() as db:
            uid=db.execute("SELECT id FROM users WHERE role='owner'").fetchone()[0]
            csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session").value),)).fetchone()[0]
            db.execute("INSERT OR IGNORE INTO audience_channels(user_id,platform,channel) VALUES (?,'kick','obs-test')",(uid,))
            cid=db.execute("SELECT id FROM audience_channels WHERE user_id=? AND channel='obs-test'",(uid,)).fetchone()[0]
        path="/audience/"+str(cid)+"/overlay"
        self.assertEqual(self.client.post(path,base_url=self.base,data={"csrf":"wrong"}).status_code,403)
        self.assertEqual(self.client.post(path,base_url=self.base,data={"csrf":csrf,"action":"generate"}).status_code,303)
        with connect() as db:
            token=BOX.decrypt(db.execute("SELECT token FROM audience_overlays WHERE channel_id=?",(cid,)).fetchone()[0]).decode()
        guest=app.test_client()
        self.assertEqual(guest.get("/obs/viewers/"+token,base_url=self.base).status_code,200)
        self.assertEqual(guest.get("/obs/chat/"+token,base_url=self.base).status_code,404)
        with patch("audience.measure",return_value={"state":"live","viewers":23}):
            r=guest.get("/api/obs/viewers/"+token,base_url=self.base)
            self.assertEqual(r.json["viewers"],23)
        self.assertEqual(self.client.post(path,base_url=self.base,data={"csrf":csrf,"action":"revoke"}).status_code,303)
        self.assertEqual(guest.get("/api/obs/viewers/"+token,base_url=self.base).status_code,404)
        with connect() as db:db.execute("DELETE FROM audience_channels WHERE id=?",(cid,))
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
        self.assertEqual(display_birth("2024-03-20","fa"),"1403/01/01")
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
        self.assertIn("1403/01/01",self.client.get("/profile?lang=fa",base_url=self.base).get_data(as_text=True))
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
            r=self.client.post("/api/cluster/poll",base_url=self.base,headers=headers,json={"rx":10,"tx":10,"cpu":52,"ram":10,"ready":True,"active":[],"max_outputs":5,"meter_version":1})
            self.assertEqual(r.status_code,200)
            with connect() as db:
                db.execute("INSERT OR IGNORE INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",("allocuser","A","B","2000-01-01","alloc@example.com",PH.hash("test-user-password"),1))
            with connect() as db:
                import time
                db.execute("UPDATE users SET plan='platinum',subscription_start=?,subscription_end=? WHERE username='allocuser'",(int(time.time())-1,int(time.time())+86400))
            self.assertEqual(self.sign_in("allocuser","test-user-password").status_code,303)
            with connect() as db:
                csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session").value),)).fetchone()[0]
            node_id=int(token.split(".")[0])
            data=self.client.get("/api/nodes",base_url=self.base).get_json()
            node=next(n for n in data["nodes"] if n["id"]==node_id)
            self.assertEqual(node["load"],0)
            self.assertEqual(node["free_mbps"],90)
            self.assertTrue(node["selectable"])
            self.assertFalse(node["full"])
            self.assertNotIn("cpu",node)
            self.assertNotIn("ram",node)
            self.assertEqual(self.client.post("/my-stream/allocate",base_url=self.base,data={"csrf":csrf,"node":str(node_id)}).status_code,303)
            self.assertEqual(self.client.get("/my-stream",base_url=self.base).status_code,200)
            r=self.client.post("/api/cluster/poll",base_url=self.base,headers=headers,json={"rx":10,"tx":10,"cpu":52,"ram":10,"ready":True,"active":[],"max_outputs":5,"meter_version":1})
            self.assertEqual(len(r.get_json()["streams"]),1)
            self.assertEqual(r.get_json()["streams"][0]["username"],"allocuser")
            self.assertEqual(r.json["streams"][0]["remaining_bytes"],350*10**9)
            self.assertTrue(r.json["streams"][0]["metered"])
            uid=r.json["streams"][0]["id"]
            # Idle allocation alone does not increase pressure.
            self.assertEqual(r.json["load"],0)
            self.assertTrue(r.json["admission_open"])
            load_payload={"rx":10,"tx":82,"cpu":52,"ram":10,"ready":True,"active":[uid],"max_outputs":5,"meter_version":1}
            r=self.client.post("/api/cluster/poll",base_url=self.base,headers=headers,json=load_payload)
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.json["load"],80)
            self.assertFalse(r.json["admission_open"])
            self.assertEqual(len(r.json["streams"]),1) # Existing broadcast is not revoked.
            node=next(n for n in self.client.get("/api/nodes",base_url=self.base).json["nodes"] if n["id"]==node_id)
            self.assertTrue(node["full"])
            self.assertFalse(node["selectable"])
            for lang in ("fa","en"):
                result=self.client.post("/my-stream/allocate?lang="+lang,base_url=self.base,data={"csrf":csrf,"node":str(node_id)},headers={"Accept":"application/json"})
                self.assertEqual(result.status_code,409)
                self.assertEqual(result.json["error"],"assigned_unavailable")
                self.assertIn("سرور" if lang=="fa" else "server",result.json["message"])
            result=self.client.post("/my-stream/allocate?lang=fa",base_url=self.base,data={"csrf":csrf,"node":str(node_id)})
            self.assertEqual(result.status_code,409)
            self.assertIn('role="alert"',result.get_data(as_text=True))
            self.assertNotIn("A conflict happened",result.get_data(as_text=True))
            r=self.client.post("/api/cluster/poll",base_url=self.base,headers=headers,json={**load_payload,"tx":81})
            self.assertTrue(r.json["admission_open"])
            node=next(n for n in self.client.get("/api/nodes",base_url=self.base).json["nodes"] if n["id"]==node_id)
            self.assertFalse(node["full"])
            self.assertTrue(node["selectable"])
            payload={"rx":10,"tx":10,"cpu":52,"ram":10,"ready":True,"active":[uid],"max_outputs":5,"meter_version":1,
                     "usage":[{"uid":uid,"session":"c"*36,"bytes":350*10**9}]}
            r=self.client.post("/api/cluster/poll",base_url=self.base,headers=headers,json=payload)
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.json["streams"],[])
            result=self.client.get("/api/my-stream/outputs",base_url=self.base).json
            self.assertTrue(result["quota_exhausted"])
            self.assertEqual(result["quota"]["remaining"],0)
            r=self.client.post("/my-stream/allocate?lang=en",base_url=self.base,data={"csrf":csrf,"node":str(node_id)},headers={"Accept":"application/json"})
            self.assertEqual(r.status_code,409)
            self.assertEqual(r.json["error"],"quota_exhausted")
            self.client=app.test_client()
            self.assertEqual(self.sign_in("Darvish","test-admin-secret").status_code,303)
            node=next(n for n in self.client.get("/api/nodes",base_url=self.base).json["nodes"] if n["id"]==node_id)
            self.assertEqual(node["cpu"],52)
            self.assertEqual(node["ram"],10)
        finally:
            self.client.post("/api/cluster/remove",base_url=self.base,headers=headers,json={})
        self.assertEqual(self.client.post("/api/cluster/poll",base_url=self.base,headers=headers,json={}).status_code,401)
    def test_no_node_token(self):
        self.assertEqual(self.client.post("/api/nodes/heartbeat",base_url=self.base,json={}).status_code,401)
if __name__=="__main__": unittest.main()
