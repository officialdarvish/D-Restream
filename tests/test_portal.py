import os
import tempfile
import unittest
from cryptography.fernet import Fernet
os.environ.update(PANEL_PASSWORD="test-admin-secret",CSRF_SECRET="test-secret",READER_PASSWORD="reader",PUBLISH_PASSWORD="publish",ENCRYPTION_KEY=Fernet.generate_key().decode())
tmp=tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"]=tmp.name+"/panel.db"
from app import app,init_db,connect
from portal import national_id_valid

class PortalTest(unittest.TestCase):
    def setUp(self):
        init_db()
        self.client=app.test_client()
        self.base="https://localhost"
    def sign_in(self, email, password):
        self.client.get("/login",base_url=self.base)
        token=self.client.get_cookie("dr_guest").value
        return self.client.post("/login",base_url=self.base,data={"email":email,"password":password,"csrf":token})
    def test_guest_and_admin(self):
        self.assertEqual(self.client.get("/",base_url=self.base).status_code,302)
        self.assertEqual(self.client.get("/api/status",base_url=self.base).status_code,401)
        self.assertEqual(self.sign_in("admin","test-admin-secret").status_code,303)
        self.assertEqual(self.client.get("/manage/stream",base_url=self.base).status_code,200)
        self.assertEqual(self.client.get("/servers",base_url=self.base).status_code,200)
        self.assertEqual(self.client.post("/comments",base_url=self.base,data={}).status_code,403)
    def test_user_isolation(self):
        from portal import PH
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO users(first_name,last_name,birth_date,national_id,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",("A","B","2000-01-01",b"test","user@example.com",PH.hash("test-user-password"),1))
        self.assertEqual(self.sign_in("user@example.com","test-user-password").status_code,303)
        for route in ["/manage/stream","/api/status","/preview/anything/index.m3u8"]:
            self.assertEqual(self.client.get(route,base_url=self.base).status_code,403)
        self.assertEqual(self.client.get("/api/nodes",base_url=self.base).status_code,200)
        self.assertEqual(self.client.get("/profile",base_url=self.base).status_code,200)
    def test_node_token_and_preference(self):
        import time
        from portal import digest
        token="a"*43
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO nodes(name,region,capacity,token_hash) VALUES (?,?,?,?)",("Test node","Test",1000,digest(token)))
            node_id=db.execute("SELECT id FROM nodes WHERE name='Test node'").fetchone()[0]
        r=self.client.post("/api/nodes/heartbeat",base_url=self.base,headers={"Authorization":"Bearer "+str(node_id)+"."+token},json={"rx":10,"tx":20,"cpu":5,"ram":10})
        self.assertEqual(r.status_code,200)
        self.sign_in("admin","test-admin-secret")
        data=self.client.get("/api/nodes",base_url=self.base).get_json()
        self.assertEqual(data["recommended"],node_id)
        self.assertEqual(data["nodes"][0]["load"],2.0)
        self.assertNotIn("token_hash",data["nodes"][0])
    def test_calendar_conversion(self):
        from datetime import date
        from portal import parse_birth, display_birth
        today=date(2026,12,4)
        self.assertEqual(parse_birth("۱۴۰۳","۱","۱","fa",today),date(2024,3,20))
        self.assertEqual(parse_birth("2024","2","29","en",today),date(2024,2,29))
        self.assertEqual(display_birth("2024-03-20","fa"),"۱۴۰۳/۰۱/۰۱")
        self.assertEqual(display_birth("2024-03-20","en"),"2024-03-20")
        for parts in [("1402","12","30","fa"),("2023","2","29","en"),("2027","1","1","en")]:
            with self.assertRaises(ValueError): parse_birth(*parts,today=today)
    def test_registration_languages(self):
        for lang,marker in [("fa","فروردین"),("en","January")]:
            r=self.client.get("/register?lang="+lang,base_url=self.base)
            self.assertEqual(r.status_code,200)
            self.assertIn(marker,r.get_data(as_text=True))
            self.assertIn('name="birth_year"',r.get_data(as_text=True))
    def test_registration_persian_roundtrip(self):
        from portal import national_id_valid
        from cryptography.fernet import Fernet
        prefix="123456789"
        rem=sum(int(prefix[i])*(10-i) for i in range(9))%11
        national=prefix+str(rem if rem<2 else 11-rem)
        self.assertTrue(national_id_valid(national))
        self.client.get("/register?lang=fa",base_url=self.base)
        csrf=self.client.get_cookie("dr_guest").value
        response=self.client.post("/register?lang=fa",base_url=self.base,data={"csrf":csrf,"first_name":"Test","last_name":"Calendar","email":"calendar@example.com","national_id":national,"birth_year":"۱۴۰۳","birth_month":"۱","birth_day":"۱","password":"calendar-test-password","confirm":"calendar-test-password","consent":"yes"})
        self.assertEqual(response.status_code,303)
        with connect() as db:
            row=db.execute("SELECT birth_date,national_id,password_hash FROM users WHERE email='calendar@example.com'").fetchone()
            self.assertEqual(row["birth_date"],"2024-03-20")
            self.assertNotEqual(row["national_id"],national.encode())
            self.assertTrue(row["password_hash"].startswith("$argon2id$"))
        self.assertEqual(self.sign_in("calendar@example.com","calendar-test-password").status_code,303)
        self.assertIn("۱۴۰۳/۰۱/۰۱",self.client.get("/profile?lang=fa",base_url=self.base).get_data(as_text=True))
        self.assertIn("2024-03-20",self.client.get("/profile?lang=en",base_url=self.base).get_data(as_text=True))
    def test_invalid_id(self):
        self.assertFalse(national_id_valid("0000000000"))
    def test_no_node_token(self):
        self.assertEqual(self.client.post("/api/nodes/heartbeat",base_url=self.base,json={}).status_code,401)
if __name__=="__main__": unittest.main()
