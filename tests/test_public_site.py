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
if __name__=="__main__":unittest.main()
