"""Sanitized actual SSR from disposable DB; never contact live hosts."""
import json,os,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_portal import PortalTest,app,connect,PH
from render_audit_fixture import snapshot
from site_content import open_content,save_article
def main():
    out=Path("/tmp/store-layout")
    t=PortalTest();t.setUp()
    base="https://servicegaming.ir"
    with open_content(app.config["PUBLIC_CONTENT_DB"]) as db:
        row=dict(db.execute("SELECT * FROM articles WHERE slug='obs-multistream'").fetchone())
        save_article(db,row["id"],{**row,"revision":str(row["revision"]),"author":"QA fixture — not a published author","state":"published","image":"","alt":""})
        aid=row["id"]
    guest=app.test_client()
    manifest=[]
    def record(client,name,path):
        r=client.get(path,base_url=base)
        assert r.status_code==200,(name,r.status_code)
        file="site-"+name+".html"
        (out/file).write_text(snapshot(r.get_data(as_text=True)),encoding="utf-8")
        manifest.append(dict(name=name,file=file))
    for name,path in (("home","/"),("plans","/plans/"),("blog","/blog/"),("article","/blog/obs-multistream/"),("guide","/guide/"),("features","/features/"),("trust","/legal/terms/")):
        record(guest,name,path)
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
    owner=signin("Darvish",os.environ["PANEL_PASSWORD"])
    record(owner,"editor","/admin/site/articles/"+str(aid))
    (out/"site-manifest.json").write_text(json.dumps(manifest),encoding="utf-8")
if __name__=="__main__":main()
