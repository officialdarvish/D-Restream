"""Master-side authenticated node enrollment, leases and isolated stream allocation."""
import hashlib
import hmac
import math
import re
import secrets
import time
from urllib.parse import urlsplit
from flask import abort, g, jsonify, redirect, render_template, request, url_for

RESERVE=8.0
MAX_OUTPUTS=3
# Conservative per-user reservation: ingress plus up to three outputs.
BUDGET=RESERVE*MAX_OUTPUTS*1.1
LEASE=1800

def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()

def domain_ok(s):
    return isinstance(s,str) and len(s)<=253 and bool(re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",s))

def init_cluster(db):
    columns={r["name"] for r in db.execute("PRAGMA table_info(nodes)")}
    for name,decl in (("domain","TEXT"),("relay_ready","INTEGER NOT NULL DEFAULT 0"),("active_users","INTEGER NOT NULL DEFAULT 0")):
        if name not in columns:
            db.execute("ALTER TABLE nodes ADD COLUMN "+name+" "+decl)
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS node_domain_unique ON nodes(domain) WHERE domain IS NOT NULL")
    db.execute("CREATE TABLE IF NOT EXISTS enrollment_codes (digest TEXT PRIMARY KEY, expires INTEGER NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS cluster_streams (
        user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        node_id INTEGER NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
        secret BLOB NOT NULL, expires INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 0)""")
    db.execute("CREATE INDEX IF NOT EXISTS cluster_node_streams ON cluster_streams(node_id)")
    db.execute("""CREATE TABLE IF NOT EXISTS cluster_destinations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        platform TEXT NOT NULL,target BLOB NOT NULL, enabled INTEGER NOT NULL DEFAULT 1)""")

def issue_code(connect):
    value=secrets.token_urlsafe(32)
    with connect() as db:
        db.execute("DELETE FROM enrollment_codes WHERE expires<=?",(int(time.time()),))
        db.execute("INSERT INTO enrollment_codes VALUES (?,?)",(digest(value),int(time.time())+900))
    return value

def output_url(platform, server, key):
    # No arbitrary outbound targets for public accounts; restrict ports/hosts.
    if not isinstance(server,str) or not isinstance(key,str) or len(server)+len(key)>800 or any(c.isspace() or ord(c)<32 or ord(c)==127 for c in server):
        raise ValueError()
    if not re.fullmatch(r"[A-Za-z0-9_=-]+",key):
        raise ValueError()
    p=urlsplit(server)
    host=p.hostname or ""
    if p.scheme not in ("rtmp","rtmps") or p.username or p.password or p.query or p.fragment:
        raise ValueError()
    if p.port not in (None,1935 if p.scheme=="rtmp" else 443):
        raise ValueError()
    ok=(platform=="youtube" and host in ("a.rtmp.youtube.com","b.rtmp.youtube.com","a.rtmps.youtube.com","b.rtmps.youtube.com") and p.path.rstrip("/")=="/live2"
        or platform=="twitch" and (host=="live.twitch.tv" or re.fullmatch(r"live-[a-z0-9-]+\.twitch\.tv",host) or re.fullmatch(r"[a-z0-9-]+(?:\.global-contribute|\.contribute)\.live-video\.net",host)) and p.path.rstrip("/")=="/app"
        or platform=="kick" and p.scheme=="rtmps" and re.fullmatch(r"[a-z0-9-]+\.global-contribute\.live-video\.net",host) and p.path.rstrip("/")=="/app")
    if not ok:
        raise ValueError()
    return server.rstrip("/")+"/"+key

def candidates(db, now):
    rows=db.execute("""SELECT n.*, (SELECT count(*) FROM cluster_streams s WHERE s.node_id=n.id AND s.expires>?) AS reserved
                     FROM nodes n WHERE n.domain IS NOT NULL AND n.relay_ready=1 AND n.maintenance=0 AND n.last_seen>?""",(now,now-20)).fetchall()
    return sorted([r for r in rows if r["rx"] is not None and r["tx"] is not None and r["cpu"] is not None and r["ram"] is not None
                   and r["cpu"]<85 and r["ram"]<85 and r["reserved"]<10 and max(r["rx"],r["tx"])+(r["reserved"]+1)*BUDGET<=r["capacity"]*.8],
                  key=lambda r:((max(r["rx"],r["tx"])+r["reserved"]*BUDGET)/r["capacity"],r["id"]))

def install_cluster(app, connect, box):
    def node_auth(db):
        match=re.fullmatch(r"Bearer ([0-9]{1,12})\.([A-Za-z0-9_-]{40,100})",request.headers.get("Authorization",""))
        if not match: abort(401)
        row=db.execute("SELECT * FROM nodes WHERE id=? AND domain IS NOT NULL",(int(match[1]),)).fetchone()
        if not row or not hmac.compare_digest(row["token_hash"],digest(match[2])): abort(401)
        return row

    @app.post("/admin/cluster/enrollment")
    def create_enrollment():
        if not g.admin: abort(403)
        return render_template("portal.html",page="enroll",node_token=issue_code(connect))

    @app.post("/api/cluster/enroll")
    def cluster_enroll():
        data=request.get_json(silent=True) or {}
        if not isinstance(data,dict): abort(400)
        domain=data.get("domain")
        code=data.get("code")
        cap=data.get("capacity")
        if not domain_ok(domain) or not isinstance(code,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",code) or type(cap) not in (float,int) or not math.isfinite(cap) or not 1<=cap<=100000:
            abort(400)
        now=int(time.time())
        token=secrets.token_urlsafe(32)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("DELETE FROM enrollment_codes WHERE digest=? AND expires>?",(digest(code),now)).rowcount: abort(403)
            if db.execute("SELECT 1 FROM nodes WHERE domain=? OR name=?",(domain,domain)).fetchone(): abort(409)
            cur=db.execute("INSERT INTO nodes(name,region,capacity,token_hash,domain) VALUES (?,?,?,?,?)",(domain,"",cap,digest(token),domain))
            nid=cur.lastrowid
        return jsonify(token=str(nid)+"."+token)

    @app.post("/api/cluster/poll")
    def cluster_poll():
        data=request.get_json(silent=True)
        if not isinstance(data,dict): abort(400)
        def number(name,cap):
            x=data.get(name)
            if type(x) not in (int,float) or not math.isfinite(x) or not 0<=x<=cap: abort(400)
            return x
        active=data.get("active",[])
        if not isinstance(active,list) or len(active)>1000 or any(type(x) is not int or x<1 or x>2**63-1 for x in active): abort(400)
        now=int(time.time())
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            node=node_auth(db)
            nid=node["id"]
            db.execute("DELETE FROM cluster_streams WHERE expires<=?",(now,))
            db.execute("UPDATE cluster_streams SET active=0 WHERE node_id=?",(nid,))
            for uid in set(active):
                db.execute("UPDATE cluster_streams SET active=1,expires=? WHERE node_id=? AND user_id=?",(now+LEASE,nid,uid))
            count=db.execute("SELECT count(*) FROM cluster_streams WHERE node_id=? AND active=1",(nid,)).fetchone()[0]
            db.execute("UPDATE nodes SET last_seen=?,rx=?,tx=?,cpu=?,ram=?,relay_ready=?,active_users=? WHERE id=?",
                (now,number("rx",1000000),number("tx",1000000),number("cpu",100),number("ram",100),int(data.get("ready") is True),count,nid))
            streams=[]
            for row in db.execute("SELECT s.*,u.username FROM cluster_streams s JOIN users u ON u.id=s.user_id WHERE s.node_id=? AND s.expires>?",(nid,now)):
                targets=[{"id":r["id"],"url":box.decrypt(r["target"]).decode()} for r in db.execute("SELECT id,target FROM cluster_destinations WHERE user_id=? AND enabled=1",(row["user_id"],))]
                streams.append(dict(id=row["user_id"],username=row["username"],key=box.decrypt(row["secret"]).decode(),targets=targets))
        return jsonify(streams=streams)

    @app.post("/api/cluster/domain")
    def cluster_domain():
        data=request.get_json(silent=True) or {}
        if not isinstance(data,dict) or not domain_ok(data.get("domain")): abort(400)
        with connect() as db:
            row=node_auth(db)
            if db.execute("SELECT 1 FROM nodes WHERE id!=? AND (domain=? OR name=?)",(row["id"],data["domain"],data["domain"])).fetchone(): abort(409)
            db.execute("UPDATE nodes SET domain=?,name=?,relay_ready=0,last_seen=NULL WHERE id=?",(data["domain"],data["domain"],row["id"]))
        return jsonify(ok=True)

    @app.post("/api/cluster/remove")
    def cluster_remove():
        with connect() as db:
            row=node_auth(db)
            db.execute("UPDATE users SET preferred_node=NULL WHERE preferred_node=?",(row["id"],))
            db.execute("DELETE FROM nodes WHERE id=?",(row["id"],))
        return jsonify(ok=True)

    @app.get("/my-stream")
    def my_stream():
        if not g.user or g.admin: abort(403)
        with connect() as db:
            row=db.execute("SELECT s.*,n.domain,COALESCE(n.last_seen,0) AS last_seen FROM cluster_streams s JOIN nodes n ON n.id=s.node_id WHERE user_id=? AND expires>?",(g.user["id"],int(time.time()))).fetchone()
            outputs=db.execute("SELECT id,platform,enabled FROM cluster_destinations WHERE user_id=?",(g.user["id"],)).fetchall()
        return render_template("cluster.html",page="my_stream",assignment=row,key=box.decrypt(row["secret"]).decode() if row else "",outputs=outputs,now=int(time.time()))

    @app.post("/my-stream/allocate")
    def allocate_stream():
        if not g.user or g.admin: abort(403)
        uid=g.user["id"]
        desired=request.form.get("node","auto")
        now=int(time.time())
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM cluster_streams WHERE expires<=?",(now,))
            old=db.execute("SELECT * FROM cluster_streams WHERE user_id=?",(uid,)).fetchone()
            if old:
                # A lease is sticky; never silently move a broadcast.
                if desired in ("auto",str(old["node_id"])):
                    db.execute("UPDATE cluster_streams SET expires=? WHERE user_id=?",(now+LEASE,uid))
                    return redirect(url_for("my_stream"),303)
                abort(409)
            rows=candidates(db,now)
            if desired!="auto": rows=[r for r in rows if str(r["id"])==desired]
            if not rows: abort(409)
            nid=rows[0]["id"]
            db.execute("INSERT INTO cluster_streams(user_id,node_id,secret,expires) VALUES (?,?,?,?)",(uid,nid,box.encrypt(secrets.token_urlsafe(32).encode()),now+LEASE))
            db.execute("UPDATE users SET preferred_node=? WHERE id=?",(nid,uid))
        return redirect(url_for("my_stream"),303)

    @app.post("/my-stream/release")
    def release_stream():
        if not g.user or g.admin: abort(403)
        with connect() as db:
            db.execute("DELETE FROM cluster_streams WHERE user_id=?",(g.user["id"],))
        return redirect(url_for("my_stream"),303)

    @app.post("/my-stream/destinations")
    def stream_destination():
        if not g.user or g.admin: abort(403)
        platform=request.form.get("platform","")
        try: target=output_url(platform,request.form.get("server",""),request.form.get("key",""))
        except (ValueError,TypeError): abort(400)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM cluster_destinations WHERE user_id=?",(g.user["id"],)).fetchone()[0]>=MAX_OUTPUTS: abort(409)
            db.execute("INSERT INTO cluster_destinations(user_id,platform,target) VALUES (?,?,?)",(g.user["id"],platform,box.encrypt(target.encode())))
        return redirect(url_for("my_stream"),303)

    @app.post("/my-stream/destinations/<int:i>/<action>")
    def stream_destination_change(i,action):
        if not g.user or g.admin: abort(403)
        with connect() as db:
            if action=="delete": result=db.execute("DELETE FROM cluster_destinations WHERE id=? AND user_id=?",(i,g.user["id"]))
            elif action in ("enable","disable"): result=db.execute("UPDATE cluster_destinations SET enabled=? WHERE id=? AND user_id=?",(int(action=="enable"),i,g.user["id"]))
            else: abort(404)
            if not result.rowcount: abort(404)
        return redirect(url_for("my_stream"),303)
