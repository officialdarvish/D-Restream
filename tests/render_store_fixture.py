"""Render actual authenticated Flask views from a disposable test database."""
import sys,time,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_portal import PortalTest,app,connect,PH
from billing import save_quota,PLANS,GB
def main():
    t=PortalTest();t.setUp()
    with connect() as db:
        uid=db.execute("INSERT INTO users(username,first_name,last_name,birth_date,email,password_hash,created) VALUES (?,?,?,?,?,?,?)",("layoutqa","Test","User","2000-01-01","layoutqa@example.com",PH.hash("test-user-password"),1)).lastrowid
    assert t.sign_in("layoutqa","test-user-password").status_code==303
    out=Path("/tmp/store-layout");out.mkdir()
    shutil.copytree(app.static_folder,out/"static")
    now=int(time.time())
    for tier in ("none","bronze","silver","gold","platinum"):
        with connect() as db:
            if tier=="none":
                db.execute("UPDATE users SET plan=NULL,subscription_start=NULL,subscription_end=NULL WHERE id=?",(uid,))
            else:
                db.execute("UPDATE users SET plan=?,subscription_start=?,subscription_end=? WHERE id=?",(tier,now-60,now+86400,uid))
                total=PLANS[tier]["ingress_gb"]*GB
                save_quota(db,uid,now-60,tier,total,total if tier=="gold" else total//4)
        for lang in ("fa","en"):
            for name,route in ([("store","/subscriptions")]+([("home","/"),("profile","/profile"),("stream","/my-stream")] if tier=="bronze" else [])):
                r=t.client.get(route+"?lang="+lang,base_url=t.base)
                assert r.status_code==200,(name,tier,lang,r.status_code)
                (out/(name+"-"+tier+"-"+lang+".html")).write_text(r.get_data(as_text=True),encoding="utf-8")
    for lang in ("fa","en"):
        guest=app.test_client()
        guest.get("/login?lang="+lang,base_url=t.base)
        r=guest.post("/login?lang="+lang,base_url=t.base,data={"username":"qa-invalid","password":"invalid-password","csrf":guest.get_cookie("dr_guest").value})
        assert r.status_code==401
        (out/("auth-error-"+lang+".html")).write_text(r.get_data(as_text=True),encoding="utf-8")
if __name__=="__main__":main()
