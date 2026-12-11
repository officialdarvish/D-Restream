"""Sanitized actual SSR from disposable DB; never contact live hosts."""
import json,os,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_portal import PortalTest,app,connect,PH
from render_audit_fixture import snapshot
from site_content import open_content,save_article,APPROVED_OBS_BODY,APPROVED_OBS_TITLE,APPROVED_OBS_SEO,APPROVED_OBS_DESCRIPTION
def main():
    out=Path("/tmp/store-layout")
    t=PortalTest();t.setUp()
    base="https://servicegaming.ir"
    with open_content(app.config["PUBLIC_CONTENT_DB"]) as db:
        row=dict(db.execute("SELECT * FROM articles WHERE slug='obs-multistream'").fetchone())
        save_article(db,row["id"],{**row,"revision":str(row["revision"]),"author":"QA fixture — not a published author","state":"published","image":"guide-obs","alt":"نمای اتصال OBS در پنل آزمایشی"})
        aid=row["id"]
        # Reproduce the legacy Windows line endings in the disposable DB,
        # bypassing the new save normalizer deliberately.
        db.execute("UPDATE articles SET body=?,title=?,seo_title=?,description=?,published=1700000000,updated=1700000001 WHERE id=?",(APPROVED_OBS_BODY.replace("\n","\r\n"),APPROVED_OBS_TITLE,APPROVED_OBS_SEO,APPROVED_OBS_DESCRIPTION,aid))
    guest=app.test_client()
    manifest=[]
    def record(client,name,path,status=200):
        r=client.get(path,base_url=base)
        assert r.status_code==status,(name,r.status_code)
        file="site-"+name+".html"
        (out/file).write_text(snapshot(r.get_data(as_text=True)),encoding="utf-8")
        manifest.append(dict(name=name,file=file))
    for name,path in (("home","/"),("plans","/plans/"),("blog","/blog/"),("article","/blog/obs-multistream/"),("guide","/guide/"),("features","/features/"),("trust","/legal/terms/")):
        record(guest,name,path)
    for kind in ("about","contact","privacy","refund","complaints"):
        record(guest,"trust-"+kind,"/legal/"+kind+"/")
    username="publicqa"
    password="fixture-password-only"
    with connect() as db:
        db.execute("INSERT INTO users(username,first_name,last_name,birth_date,email,password_hash,created,role) VALUES (?,?,?,?,?,?,?,'user')",(username,"QA","Fixture","2000-01-01","publicqa@example.invalid",PH.hash(password),int(time.time())))
    def signin(username,password):
        c=app.test_client()
        c.get("/login",base_url=base)
        r=c.post("/login",base_url=base,data={"username":username,"password":password,"csrf":c.get_cookie("dr_guest",domain="servicegaming.ir").value})
        assert r.status_code==303
        return c
    customer=signin(username,password)
    record(customer,"purchase","/purchase/gold/")
    record(guest,"guest-plan","/purchase/gold/")
    record(guest,"not-found","/missing-responsive-audit-page",404)
    # Capture actual UI using a disposable account, synthetic node and redacted key.
    from app import BOX
    from portal import digest
    now=int(time.time())
    with connect() as db:
        uid=db.execute("SELECT id FROM users WHERE username=?",(username,)).fetchone()[0]
        db.execute("UPDATE users SET plan='bronze',subscription_start=?,subscription_end=? WHERE id=?",(now-60,now+86400,uid))
        nid=db.execute("INSERT INTO nodes(name,region,capacity,token_hash,domain,traffic_mode,relay_ready,last_seen) VALUES (?,?,?,?,?,'foreign',1,?)",("سرور نمونه","",20,digest("qa-only"),"guide.example.invalid",now)).lastrowid
        db.execute("INSERT INTO cluster_streams(user_id,node_id,secret,expires) VALUES (?,?,?,?)",(uid,nid,BOX.encrypt(b"fixture-only-not-a-real-key"),now+86400))
    # Read-only Mini App screenshot data, from this disposable account only.
    from miniapp import account_snapshot
    from billing import save_quota,GB,add_traffic_package
    from traffic_stats import add_daily
    with connect() as db:
        save_quota(db,uid,now-60,"bronze",200*GB,47*GB)
        add_daily(db,uid,now,ingress=2*GB,egress=4*GB)
        db.execute("INSERT INTO usage_totals(user_id,ingress_bytes,updated) VALUES(?,?,?)",(uid,47*GB,now))
        db.execute("INSERT INTO tg_support_tickets(user_id,request_ref,body,created,topic) VALUES(?,?,?,?,?)",(uid,"fixture-ticket",BOX.encrypt(b"fixture only"),now,"stream"))
        # No payment calls. Synthetic historical rows, not financial activity.
        db.execute("UPDATE nodes SET meter_version=1,name=? WHERE id=?",("سرور آزمایشی برای بررسی نمایش نام طولانی در موبایل",nid))
        pid=add_traffic_package(db,25,120000,[nid])
        oid=db.execute("INSERT INTO payment_orders(user_id,kind,product,amount,card,status,created,nonce,traffic_gb_snapshot) VALUES(?,?,?,?,?,'approved',?,?,?)",(uid,"traffic","pkg:"+str(pid),120000,"fixture-no-real-card",now-3600,"fixture-grant",25)).lastrowid
        db.execute("INSERT INTO traffic_order_nodes VALUES (?,?)",(oid,nid))
        db.execute("INSERT INTO traffic_grants VALUES(?,?,?,?)",(oid,uid,25*GB,15*GB))
        db.execute("INSERT INTO payment_orders(user_id,kind,product,amount,card,status,created,nonce,receipt) VALUES(?,?,?,?,?,'pending',?,?,?)",(uid,"plan","silver",100000,"fixture-no-real-card",now,"fixture-pending",BOX.encrypt(b"fixture-not-real-receipt")))
        data=account_snapshot(db,uid,now)
    # Compare actual HTTP endpoints for the same disposable customer.
    # This token and signed initData are synthetic; never contact Telegram.
    from telegram_payments import put
    from test_miniapp import signed
    with connect() as db:
        put(db,"enabled","1")
        put(db,"token",BOX.encrypt(b"fixture-miniapp-token"))
        db.execute("INSERT INTO tg_links(user_id,telegram_id) VALUES(?,?)",(uid,987654321))
    app.config["TELEGRAM_MINIAPP_ENABLED"]=True
    mini=guest.post("/api/telegram/miniapp/overview",base_url=base,json={"init_data":signed(987654321,"fixture-miniapp-token",int(time.time()))})
    assert mini.status_code==200,mini.status_code
    actual=mini.get_json()
    assert actual["quota"]==customer.get("/api/my-stream/outputs",base_url=base).get_json()["quota"]==data["quota"]
    assert actual["traffic"]["lifetime"]==customer.get("/api/media-usage",base_url=base).get_json()["lifetime"]
    assert actual["subscription"]==data["subscription"]
    assert actual["scoped"]==data["scoped"] and actual["orders"]==data["orders"] and actual["tickets"]==data["tickets"]
    traffic_page=customer.get("/traffic?lang=en",base_url=base)
    assert traffic_page.status_code==200
    assert "15.000 / 25 GB" in traffic_page.get_data(as_text=True)
    order_page=customer.get("/transactions?lang=en",base_url=base)
    assert order_page.status_code==200
    order_html=order_page.get_data(as_text=True)
    assert "Pending review" in order_html and "Successful" in order_html
    for order in actual["orders"]:assert f'#{order["id"]}' in order_html
    assert actual["purchases_enabled"] is False
    assert guest.post("/api/telegram/miniapp/overview",base_url=base,json={"init_data":signed(987654322,"fixture-miniapp-token",int(time.time()))}).status_code==403
    assert guest.post("/api/telegram/miniapp/overview",base_url=base,json={"init_data":signed(987654321,"fixture-miniapp-token",int(time.time())-301)}).status_code==401
    print("PASS same-account Mini App signed fixture HTTP vs portal quota, usage, scoped balance and orders; not native Telegram",flush=True)
    data=actual
    shell=guest.get("/telegram/miniapp",base_url=base)
    assert shell.status_code==200
    (out/"miniapp.html").write_text(shell.get_data(as_text=True),encoding="utf-8")
    (out/"miniapp-data.json").write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
    app.config["TELEGRAM_MINIAPP_ENABLED"]=False
    for name,path in (("obs","/my-stream"),("destinations","/my-destinations"),("chat","/platform-chat")):
        r=customer.get(path+"?lang=fa",base_url=base)
        assert r.status_code==200
        (out/("guide-source-"+name+".html")).write_text(snapshot(r.get_data(as_text=True)),encoding="utf-8")
    owner=signin("Darvish",os.environ["PANEL_PASSWORD"])
    record(owner,"editor","/admin/site/articles/"+str(aid))
    normal=owner.get("/admin/settings/domain",base_url=base)
    assert normal.status_code==200
    (out/"domain-normal.html").write_text(snapshot(normal.get_data(as_text=True)),encoding="utf-8")
    with connect() as db:csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(owner.get_cookie("dr_session",domain="servicegaming.ir").value),)).fetchone()[0]
    preview=owner.post("/admin/settings/domain",base_url=base,data={"csrf":csrf,"mode":"both","web":"https://next.example.invalid","node_"+str(nid):"next-node.example.invalid"})
    assert preview.status_code==200
    (out/"domain-preview.html").write_text(snapshot(preview.get_data(as_text=True)),encoding="utf-8")
    (out/"site-manifest.json").write_text(json.dumps(manifest),encoding="utf-8")
if __name__=="__main__":main()
