"""Read-only UI route snapshots from a disposable fixture database."""
import json, os, re, secrets, sys, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_portal import PortalTest,app,connect,PH
PUBLIC=["/login","/register"]
CUSTOMER=["/","/servers","/my-destinations","/my-stream","/platform-chat","/subscriptions","/traffic","/telegram","/transactions","/profile"]
OPERATOR=["/","/servers","/manage/destinations","/manage/stream","/platform-chat","/telegram","/transactions","/admin/billing","/admin/traffic","/admin/subscriptions","/profile"]
OWNER=OPERATOR+["/admin/users","/admin/telegram","/admin/settings/domain"]
def snapshot(html):
    # The browser matrix does not require credentials, order nonces or session values.
    def scrub(match):
        tag=match.group()
        if re.search(r'(?:name|id)="(?:csrf|nonce|token|card|password|confirm|cluster-key|ingest-key|cluster-url|ingest-url)"|type="password"',tag):
            tag=re.sub(r'\bvalue="[^"]*"','value=""',tag)
        return tag
    html=re.sub(r'<input\b[^>]*>',scrub,html)
    return re.sub(r'\bdata-csrf="[^"]*"','data-csrf=""',html)
def main():
    out=Path("/tmp/store-layout")
    t=PortalTest();t.setUp()
    users={}
    with connect() as db:
        for role in ("user","admin"):
            name="auditfixture"+role
            password=secrets.token_urlsafe(24)
            db.execute("INSERT INTO users(username,first_name,last_name,birth_date,email,password_hash,created,role) VALUES (?,?,?,?,?,?,?,?)",(name,"QA","Fixture","2000-01-01",name+"@example.invalid",PH.hash(password),int(time.time()),role))
            users[role]=(name,password)
    manifest=[]
    for role,paths in (("public",PUBLIC),("user",CUSTOMER),("admin",OPERATOR),("owner",OWNER)):
        t.client=app.test_client()
        if role!="public":
            pair=("Darvish",os.environ["PANEL_PASSWORD"]) if role=="owner" else users[role]
            assert t.sign_in(*pair).status_code==303,role
        for lang in ("fa","en"):
            for i,path in enumerate(paths):
                response=t.client.get(path,base_url=t.base,query_string={"lang":lang})
                assert response.status_code==200,(role,path,lang,response.status_code)
                file=f"audit-{role}-{lang}-{i}.html"
                (out/file).write_text(snapshot(response.get_data(as_text=True)),encoding="utf-8")
                manifest.append(dict(role=role,lang=lang,route=path,file=file))
    t.client=app.test_client()
    for lang in ("fa","en"):
        r=t.client.get("/register",base_url=t.base,query_string={"lang":lang,"plan":"gold"})
        assert r.status_code==200
        (out/("audit-plan-register-"+lang+".html")).write_text(snapshot(r.get_data(as_text=True)),encoding="utf-8")
    (out/"audit-manifest.json").write_text(json.dumps(manifest),encoding="utf-8")
if __name__=="__main__":main()
