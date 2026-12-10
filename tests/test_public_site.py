import unittest
from test_portal import app,init_db,connect
class PublicSiteTests(unittest.TestCase):
    def setUp(self):
        init_db()
        self.client=app.test_client()
        self.base="https://servicegaming.ir"
    def test_public_and_private_root(self):
        r=self.client.get("/",base_url=self.base)
        self.assertEqual(r.status_code,200)
        html=r.get_data(as_text=True)
        self.assertIn("پخش هم‌زمان روی چند پلتفرم",html)
        self.assertIn('rel="canonical" href="https://servicegaming.ir/"',html)
        self.assertNotIn("X-Robots-Tag",r.headers)
        for script in ("dashboard.js","overview.js","hls.min.js","notices.js","portal.css"):
            self.assertNotIn(script,html)
        self.assertEqual(self.client.get("/dashboard",base_url=self.base).status_code,302)
        self.assertEqual(self.client.get("/",base_url="https://stream.botgiftshop.ir").status_code,302)
        self.assertEqual(self.client.get("/api/status",base_url=self.base).status_code,401)
        self.assertEqual(self.client.get("/login",base_url=self.base).headers["X-Robots-Tag"],"noindex, nofollow")
    def test_public_routes_and_canonical(self):
        for path in ("/features/","/guide/"):
            r=self.client.get(path,base_url=self.base)
            self.assertEqual(r.status_code,200)
            self.assertIn('rel="canonical" href="'+self.base+path+'"',r.get_data(as_text=True))
            self.assertEqual(self.client.get(path,base_url="https://stream.botgiftshop.ir").location,self.base+path)
        self.assertEqual(self.client.get("/missing-public-page",base_url=self.base).status_code,404)
    def test_plans_and_unapproved_trust(self):
        r=self.client.get("/plans/",base_url=self.base)
        self.assertEqual(r.status_code,200)
        with connect() as db:
            from billing import catalog
            for key,plan in catalog(db)[0].items():
                self.assertIn(format(plan["price"],","),r.get_data(as_text=True))
                self.assertIn("/purchase/"+key+"/",r.get_data(as_text=True))
        for kind in ("about","contact","terms","privacy","refund","complaints"):
            r=self.client.get("/legal/"+kind+"/",base_url=self.base)
            self.assertEqual(r.status_code,200)
            self.assertIn("noindex",r.headers["X-Robots-Tag"])
        self.assertIn("plan=gold",self.client.get("/purchase/gold/",base_url=self.base).location)
        self.assertEqual(self.client.get("/purchase/bad/",base_url=self.base).status_code,404)
    def test_selected_plan_login(self):
        import secrets,time
        from portal import PH
        user="pub"+secrets.token_hex(4)
        password="test-public-password"
        with connect() as db:
            db.execute("INSERT INTO users(username,first_name,last_name,birth_date,email,password_hash,created,role) VALUES (?,?,?,?,?,?,?,'user')",(user,"QA","Fixture","2000-01-01",user+"@example.invalid",PH.hash(password),int(time.time())))
            count=db.execute("SELECT count(*) FROM payment_orders").fetchone()[0]
        self.client.get("/login?plan=gold",base_url=self.base)
        token=self.client.get_cookie("dr_guest").value
        response=self.client.post("/login?plan=gold",base_url=self.base,data={"username":user,"password":password,"csrf":token})
        self.assertEqual(response.location,"/purchase/gold/")
        r=self.client.get(response.location,base_url=self.base)
        self.assertEqual(r.status_code,200)
        self.assertIn("noindex",r.headers["X-Robots-Tag"])
        self.assertEqual(self.client.get("/",base_url=self.base).status_code,200)
        self.assertEqual(self.client.get("/dashboard",base_url=self.base).status_code,200)
        with connect() as db:self.assertEqual(db.execute("SELECT count(*) FROM payment_orders").fetchone()[0],count)
if __name__=="__main__":unittest.main()
