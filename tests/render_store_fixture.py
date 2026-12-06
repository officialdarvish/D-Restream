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
    from app import BOX,PLATFORMS
    from cluster import CUSTOMER_PLATFORMS
    with connect() as db:
        target=BOX.encrypt(b"rtmps://example.com/app/layout-only")
        for provider,name in CUSTOMER_PLATFORMS.items():
            db.execute("INSERT INTO cluster_destinations(user_id,platform,target,name,enabled) VALUES (?,?,?,?,0)",(uid,provider,target,name))
        for provider,name in PLATFORMS.items():
            db.execute("INSERT INTO destinations(name,platform,target,enabled) VALUES (?,?,?,0)",(name,provider,target))
    for lang in ("fa","en"):
        for name,route in (("brand-user-home","/"),("brand-user-destinations","/my-destinations"),("brand-user-telegram","/telegram")):
            r=t.client.get(route+"?lang="+lang,base_url=t.base)
            assert r.status_code==200,(name,r.status_code)
            (out/(name+"-"+lang+".html")).write_text(r.get_data(as_text=True),encoding="utf-8")
    from platform_chat import digest_token
    token="K"*43
    with connect() as db:db.execute("INSERT INTO platform_chat_links(user_id,platform,slug,token_hash,token) VALUES (?,'kick','layout-kick',?,?)",(uid,digest_token(token),BOX.encrypt(token.encode())))
    with connect() as db:db.execute("INSERT INTO platform_chat_links(user_id,platform,slug,token_hash,token) VALUES (?,'twitch','layout-kick',?,?)",(uid,digest_token("T"*43),BOX.encrypt(("T"*43).encode())))
    for lang in ("fa","en"):
        panel=t.client.get("/platform-chat?lang="+lang,base_url=t.base)
        dock=app.test_client().get("/chat-dock?lang="+lang,base_url=t.base)
        assert panel.status_code==dock.status_code==200
        (out/("platform-chat-"+lang+".html")).write_text(panel.get_data(as_text=True),encoding="utf-8")
        (out/("platform-chat-dock-"+lang+".html")).write_text(dock.get_data(as_text=True),encoding="utf-8")
    for lang in ("fa","en"):
        guest=app.test_client()
        guest.get("/login?lang="+lang,base_url=t.base)
        r=guest.post("/login?lang="+lang,base_url=t.base,data={"username":"qa-invalid","password":"invalid-password","csrf":guest.get_cookie("dr_guest").value})
        assert r.status_code==401
        (out/("auth-error-"+lang+".html")).write_text(r.get_data(as_text=True),encoding="utf-8")
    from portal import digest
    from billing import add_traffic_package
    with connect() as db:
        node_ids=[]
        for i,name in enumerate(("🇫🇮 Finland","🇩🇪 Germany","🇮🇷 Iran — a long server display name for wrapping")):
            node_ids.append(db.execute("INSERT INTO nodes(name,region,capacity,token_hash,domain,traffic_mode,meter_version,relay_ready,last_seen) VALUES (?,?,?,?,?,?,?,?,?)",(name,"",100,digest("qa-node-"+str(i)),f"qa-long-server-{i}.example.com","iran" if i==2 else "foreign",1,1,now)).lastrowid)
        add_traffic_package(db,100,150000,node_ids)
        add_traffic_package(db,100000,100000000,node_ids[:1])
        add_traffic_package(db,50,80000,[],False)
        add_traffic_package(db,250,300000,node_ids)
    t.client=app.test_client()
    assert t.sign_in("Darvish","test-admin-secret").status_code==303
    for lang in ("fa","en"):
        for name,route in (("brand-admin-home","/"),("brand-admin-studio","/manage/stream"),("brand-admin-destinations","/manage/destinations"),("brand-admin-telegram","/admin/telegram")):
            r=t.client.get(route+"?lang="+lang,base_url=t.base)
            assert r.status_code==200,(name,r.status_code)
            (out/(name+"-"+lang+".html")).write_text(r.get_data(as_text=True),encoding="utf-8")
        r=t.client.get("/admin/traffic?lang="+lang,base_url=t.base)
        assert r.status_code==200
        (out/("traffic-admin-"+lang+".html")).write_text(r.get_data(as_text=True),encoding="utf-8")
if __name__=="__main__":main()
