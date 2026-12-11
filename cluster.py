"""Master-side authenticated node enrollment, leases and isolated stream allocation."""
import hashlib
import hmac
import math
import re
import secrets
import time
from urllib.parse import urlsplit

MAX_OUTPUTS=5
LOAD_LIMIT=80
LEASE=1800
CUSTOMER_PLATFORMS={"aparat":"Aparat","kick":"Kick","youtube":"YouTube","telelive":"TeleLive","twitch":"Twitch"}

def customer_input_state(limit,node,active,now):
    """Use the same observed input state for the dashboard's initial render and polling."""
    if not limit:return "subscription_required"
    if not node:return "no_server"
    if not node["last_seen"] or now-node["last_seen"]>=20 or not node["relay_ready"] or node["maintenance"]:return "unknown"
    return "online" if active else "offline"

def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()

def domain_ok(s):
    return isinstance(s,str) and len(s)<=253 and bool(re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",s))

def init_cluster(db):
    columns={r["name"] for r in db.execute("PRAGMA table_info(nodes)")}
    for name,decl in (("domain","TEXT"),("relay_ready","INTEGER NOT NULL DEFAULT 0"),("active_users","INTEGER NOT NULL DEFAULT 0"),("ingest_port","INTEGER NOT NULL DEFAULT 11936"),("is_master","INTEGER NOT NULL DEFAULT 0"),("worker_outputs","INTEGER NOT NULL DEFAULT 3"),("traffic_mode","TEXT NOT NULL DEFAULT 'foreign'"),("meter_version","INTEGER NOT NULL DEFAULT 0"),("base_cpu","REAL"),("base_ram","REAL"),("base_rx","REAL"),("base_tx","REAL"),("load_active","INTEGER NOT NULL DEFAULT 0")):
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
        platform TEXT NOT NULL,target BLOB NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, name TEXT NOT NULL DEFAULT '')""")
    if "name" not in {r["name"] for r in db.execute("PRAGMA table_info(cluster_destinations)")}:
        db.execute("ALTER TABLE cluster_destinations ADD COLUMN name TEXT NOT NULL DEFAULT ''")
    db.execute("""CREATE TABLE IF NOT EXISTS cluster_output_health (
        destination INTEGER PRIMARY KEY REFERENCES cluster_destinations(id) ON DELETE CASCADE,
        node_id INTEGER NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
        state TEXT NOT NULL, fps REAL, kbps REAL, profile TEXT, error TEXT, updated INTEGER NOT NULL)""")

def issue_code(connect):
    value=secrets.token_urlsafe(32)
    with connect() as db:
        db.execute("DELETE FROM enrollment_codes WHERE expires<=?",(int(time.time()),))
        db.execute("INSERT INTO enrollment_codes VALUES (?,?)",(digest(value),int(time.time())+900))
    return value

class AparatTargetError(ValueError):
    """Safe, field-specific validation code; never contains a stream key."""

def aparat_target(server,key):
    if not isinstance(server,str) or not isinstance(key,str):
        raise AparatTargetError("aparat_server")
    server,key=server.strip(),key.strip()
    if not server or len(server)>400 or any(c.isspace() or ord(c)<32 or ord(c)==127 for c in server):
        raise AparatTargetError("aparat_server")
    try:
        p=urlsplit(server)
        host=p.hostname
        if (p.scheme!="rtmp" or host not in ("rtmp.cdn.asset.aparat.com","rtmp.asset.aparat.com")
                or p.username is not None or p.password is not None or p.query or p.fragment
                or p.port not in (None,443) or p.path.rstrip("/")!="/event"
                or not re.fullmatch(r"[A-Za-z0-9.-]+(?::443)?",p.netloc)):
            raise ValueError()
    except ValueError:
        raise AparatTargetError("aparat_server") from None
    # URI-safe single stream name, including common token/query punctuation.
    # No slashes, whitespace, fragments, controls or arbitrary FFmpeg options.
    if not 1<=len(key)<=min(600,800-len(server)) or not re.fullmatch(r"[A-Za-z0-9._~!$&'()*+,;=:@?%-]+",key):
        raise AparatTargetError("aparat_key")
    if re.search(r"%(?![0-9A-Fa-f]{2})|%(?:0[0-9a-f]|1[0-9a-f]|20|23|2f|5c|7f)",key,re.I):
        raise AparatTargetError("aparat_key")
    return "rtmp://"+host+":443/event/"+key

def output_url(platform, server, key):
    if platform=="aparat":return aparat_target(server,key)
    # No arbitrary outbound targets for public accounts; restrict ports/hosts.
    if not isinstance(server,str) or not isinstance(key,str) or len(server)+len(key)>800 or any(c.isspace() or ord(c)<32 or ord(c)==127 for c in server):
        raise ValueError()
    if not re.fullmatch(r"[A-Za-z0-9_=-]+",key):
        raise ValueError()
    if platform=="kick":
        from relay_engine import kick_server
        server=kick_server(server)
    p=urlsplit(server)
    host=p.hostname or ""
    if p.scheme not in ("rtmp","rtmps") or p.username or p.password or p.query or p.fragment:
        raise ValueError()
    ports=(None,1935 if p.scheme=="rtmp" else 443)
    if platform=="telelive" and p.scheme=="rtmps":ports=(1936,)
    if p.port not in ports:
        raise ValueError()
    ok=(platform=="telelive" and host=="live.telelivee.ir" and p.path.rstrip("/")=="/live"
        or platform=="youtube" and host in ("a.rtmp.youtube.com","b.rtmp.youtube.com","a.rtmps.youtube.com","b.rtmps.youtube.com") and p.path.rstrip("/")=="/live2"
        or platform=="twitch" and (host=="live.twitch.tv" or re.fullmatch(r"live-[a-z0-9-]+\.twitch\.tv",host) or re.fullmatch(r"[a-z0-9-]+(?:\.global-contribute|\.contribute)\.live-video\.net",host)) and p.path.rstrip("/")=="/app"
        or platform=="kick" and p.scheme=="rtmps" and re.fullmatch(r"[a-z0-9-]+\.global-contribute\.live-video\.net",host) and p.path.rstrip("/")=="/app")
    if not ok:
        raise ValueError()
    return server.rstrip("/")+"/"+key

def relative_load(value,baseline,capacity=100):
    if value>=capacity:return 100.0
    if baseline is None:return max(0.0,100*value/capacity)
    if baseline>=capacity:return 100.0
    return max(0.0,min(100.0,100*(value-baseline)/(capacity-baseline)))

def node_pressure(row):
    """Single admission/UI metric: highest fraction of idle headroom consumed."""
    if any(row[k] is None for k in ("rx","tx","cpu","ram")) or not row["capacity"] or row["capacity"]<=0:return None
    caps={"cpu":100,"ram":100,"rx":row["capacity"],"tx":row["capacity"]}
    # Raw saturation remains a physical stop even if the idle baseline is high.
    if any(row[k]>=cap for k,cap in caps.items()):return 100.0
    if not row["domain"]:return max(100*row[k]/cap for k,cap in caps.items())
    # Do not invent a baseline for existing nodes that have not yet been idle.
    if any(row["base_"+k] is None for k in caps):
        return max(100*row[k]/cap for k,cap in caps.items())
    if not row["load_active"]:return 0.0
    return max(relative_load(row[k],row["base_"+k],cap) for k,cap in caps.items())

def node_free_bandwidth(row):
    if row["rx"] is None or row["tx"] is None or not row["capacity"]:return None
    return max(0.0,row["capacity"]-max(row["rx"],row["tx"]))

def update_node_baseline(db,node,metrics,count,ready):
    # Recalibrate only on two consecutive idle polls. The first idle poll
    # after a broadcast can still contain the last interval's traffic.
    if ready and count==0 and not node["load_active"]:
        db.execute("UPDATE nodes SET base_cpu=?,base_ram=?,base_rx=?,base_tx=? WHERE id=?",
            (metrics["cpu"],metrics["ram"],metrics["rx"],metrics["tx"],node["id"]))
    db.execute("UPDATE nodes SET load_active=? WHERE id=?",(int(count>0),node["id"]))

def traffic_allowed(row,balance):
    return row["meter_version"]>=1 and (row["traffic_mode"]!="iran" or balance>0)
def candidates(db,now,outputs=2,balance=0,rows=None,uid=None,account=None):
    if rows is None:rows=db.execute("SELECT * FROM nodes WHERE domain IS NOT NULL AND relay_ready=1 AND maintenance=0 AND last_seen>?",(now-20,)).fetchall()
    eligible=[]
    for row in rows:
        if not row["domain"] or not row["relay_ready"] or row["maintenance"] or not row["last_seen"] or row["last_seen"]<=now-20:continue
        if uid is not None:
            from billing import account_node_allowance
            if not account_node_allowance(db,uid,row,account):continue
        elif not traffic_allowed(row,balance):continue
        pressure=node_pressure(row)
        if pressure is not None and pressure<LOAD_LIMIT and row["worker_outputs"]>=outputs:eligible.append((pressure,row))
    return [r for _,r in sorted(eligible,key=lambda v:(v[0],v[1]["id"]))]

def provision_master(connect,domain,capacity):
    if not domain_ok(domain):raise ValueError("Invalid domain")
    token=secrets.token_urlsafe(32)
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT id FROM nodes WHERE is_master=1").fetchone()
        if row:
            nid=row["id"]
            db.execute("UPDATE nodes SET token_hash=?,domain=?,capacity=?,ingest_port=11937,relay_ready=0 WHERE id=?",(digest(token),domain,capacity,nid))
        else:
            nid=db.execute("INSERT INTO nodes(name,region,capacity,token_hash,domain,is_master,ingest_port) VALUES (?,?,?,?,?,1,11937)",("Master","",capacity,digest(token),domain)).lastrowid
    return str(nid)+"."+token

def record_output_health(db,nid,items,now):
    # Health telemetry is optional and never affects ingest authorization.
    from relay_engine import ERROR_LABELS
    if not isinstance(items,list):return
    for item in items[:150]:
        if not isinstance(item,dict):continue
        uid,dest=item.get("uid"),item.get("destination")
        state,profile,error=item.get("state"),item.get("profile"),item.get("error")
        if type(uid) is not int or type(dest) is not int or not 1<=uid<2**63 or not 1<=dest<2**63:continue
        if state not in ("sending","connecting","retrying","waiting"):continue
        if profile not in ("kick-720","kick-480","copy"):continue
        if not isinstance(error,str) or error not in ERROR_LABELS:error=None
        def metric(name,cap):
            x=item.get(name)
            return x if type(x) in (float,int) and math.isfinite(x) and 0<=x<=cap else None
        if not db.execute("""SELECT 1 FROM cluster_destinations d JOIN cluster_streams s ON s.user_id=d.user_id
            WHERE d.id=? AND d.user_id=? AND d.enabled=1 AND s.node_id=? AND s.expires>?""",(dest,uid,nid,now)).fetchone():continue
        db.execute("""INSERT INTO cluster_output_health VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(destination) DO UPDATE SET node_id=excluded.node_id,state=excluded.state,
            fps=excluded.fps,kbps=excluded.kbps,profile=excluded.profile,error=excluded.error,updated=excluded.updated""",
            (dest,nid,state,metric("fps",240),metric("kbps",1000000),profile,error,now))

def customer_health(db,uid,now):
    rows=db.execute("""SELECT d.id,d.platform,d.enabled,s.node_id,s.active,
        h.state,h.fps,h.kbps,h.profile,h.error,h.updated
        FROM cluster_destinations d LEFT JOIN cluster_streams s ON s.user_id=d.user_id AND s.expires>?
        LEFT JOIN cluster_output_health h ON h.destination=d.id AND h.node_id=s.node_id
        WHERE d.user_id=? ORDER BY d.id""",(now,uid))
    result={}
    for r in rows:
        profile="copy"
        state="disabled" if not r["enabled"] else "waiting" if not r["active"] else "unknown"
        item=dict(state=state,profile=profile,fps=None,kbps=None,error=None)
        if r["enabled"] and r["active"] and r["updated"] is not None and 0<=now-r["updated"]<=20:
            item.update(state=r["state"],profile=r["profile"],fps=r["fps"],kbps=r["kbps"],error=r["error"])
        result[str(r["id"])]=item
    return result

def install_cluster(app, connect, box):
    # The host worker imports this module for URL validation only. Keep web-only
    # dependencies inside the panel route registration, not the native runtime.
    from flask import abort, g, jsonify, redirect, render_template, request, url_for
    from error_notices import form_failure
    from billing import entitlement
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
        mode=data.get("traffic_mode","foreign")
        if mode not in ("foreign","iran"):abort(400)
        if not domain_ok(domain) or not isinstance(code,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",code) or type(cap) not in (float,int) or not math.isfinite(cap) or not 1<=cap<=100000:
            abort(400)
        now=int(time.time())
        token=secrets.token_urlsafe(32)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("DELETE FROM enrollment_codes WHERE digest=? AND expires>?",(digest(code),now)).rowcount: abort(403)
            if db.execute("SELECT 1 FROM nodes WHERE domain=? OR name=?",(domain,domain)).fetchone(): abort(409)
            cur=db.execute("INSERT INTO nodes(name,region,capacity,token_hash,domain,traffic_mode) VALUES (?,?,?,?,?,?)",(domain,"",cap,digest(token),domain,mode))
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
            from telegram_payments import record_usage
            from traffic_stats import record_egress
            try:
                record_usage(db,nid,data.get("usage",[]),now,metered=node["traffic_mode"]=="iran" and data.get("meter_version")==1)
                record_egress(db,nid,data.get("egress_usage",[]),now)
            except ValueError:abort(400)
            db.execute("DELETE FROM cluster_streams WHERE expires<=? OR user_id IN (SELECT id FROM users WHERE plan IS NULL OR plan NOT IN ('bronze','silver','gold','platinum') OR subscription_start IS NULL OR subscription_start>? OR subscription_end IS NULL OR subscription_end<=?)",(now,now,now))
            db.execute("UPDATE cluster_streams SET active=0 WHERE node_id=?",(nid,))
            for uid in set(active):
                db.execute("UPDATE cluster_streams SET active=1,expires=? WHERE node_id=? AND user_id=?",(now+LEASE,nid,uid))
            count=db.execute("SELECT count(*) FROM cluster_streams WHERE node_id=? AND active=1",(nid,)).fetchone()[0]
            metrics={k:number(k,100 if k in ("cpu","ram") else 1000000) for k in ("rx","tx","cpu","ram")}
            ready=data.get("ready") is True
            update_node_baseline(db,node,metrics,count,ready)
            db.execute("UPDATE nodes SET last_seen=?,rx=?,tx=?,cpu=?,ram=?,relay_ready=?,active_users=?,worker_outputs=?,meter_version=? WHERE id=?",
                (now,metrics["rx"],metrics["tx"],metrics["cpu"],metrics["ram"],int(ready),count,5 if data.get("max_outputs")==5 else 3,1 if data.get("meter_version")==1 else 0,nid))
            latest=db.execute("SELECT * FROM nodes WHERE id=?",(nid,)).fetchone()
            pressure=node_pressure(latest)
            admission_open=bool(ready and not latest["maintenance"] and pressure is not None and pressure<LOAD_LIMIT)
            record_output_health(db,nid,data.get("output_health",[]),now)
            from diagnostics import record_optional
            diagnostics_ack=record_optional(db,nid,data.get("diagnostics",[]),now)
            streams=[]
            for row in db.execute("SELECT s.*,u.username FROM cluster_streams s JOIN users u ON u.id=s.user_id WHERE s.node_id=? AND s.expires>?",(nid,now)):
                account,limit=entitlement(db,row["user_id"],now)
                if not limit or limit>(5 if data.get("max_outputs")==5 else 3):continue
                from billing import node_allowance
                remaining=node_allowance(db,row["user_id"],node,account)
                if data.get("meter_version")!=1 or remaining<=0:
                    db.execute("UPDATE cluster_streams SET active=0 WHERE user_id=?",(row["user_id"],))
                    continue
                targets=[{"id":r["id"],"url":box.decrypt(r["target"]).decode(),"platform":r["platform"]} for r in db.execute("SELECT id,target,platform FROM cluster_destinations WHERE user_id=? AND enabled=1 ORDER BY id LIMIT ?",(row["user_id"],limit))]
                streams.append(dict(id=row["user_id"],username=row["username"],key=box.decrypt(row["secret"]).decode(),targets=targets,metered=True,remaining_bytes=remaining))
            db.execute("UPDATE nodes SET active_users=(SELECT count(*) FROM cluster_streams WHERE node_id=? AND active=1) WHERE id=?",(nid,nid))
        return jsonify(streams=streams,media_usage_version=1,admission_open=admission_open,load=pressure,diagnostics_ack=diagnostics_ack)

    @app.post("/api/cluster/domain")
    def cluster_domain():
        data=request.get_json(silent=True) or {}
        if not isinstance(data,dict) or not domain_ok(data.get("domain")): abort(400)
        with connect() as db:
            row=node_auth(db)
            if row["is_master"]:abort(403)
            if db.execute("SELECT 1 FROM nodes WHERE id!=? AND (domain=? OR name=?)",(row["id"],data["domain"],data["domain"])).fetchone(): abort(409)
            db.execute("UPDATE nodes SET name=CASE WHEN name=domain THEN ? ELSE name END,domain=?,relay_ready=0,last_seen=NULL WHERE id=?",(data["domain"],data["domain"],row["id"]))
        return jsonify(ok=True)

    @app.post("/api/cluster/remove")
    def cluster_remove():
        with connect() as db:
            row=node_auth(db)
            if row["is_master"]:abort(403)
            db.execute("UPDATE users SET preferred_node=NULL WHERE preferred_node=?",(row["id"],))
            db.execute("DELETE FROM nodes WHERE id=?",(row["id"],))
        return jsonify(ok=True)

    @app.get("/api/my-stream/outputs")
    def customer_output_status():
        if not g.user or g.admin:abort(403)
        with connect() as db:
            from billing import quota_state
            uid=g.user["id"];now=int(time.time())
            account,limit=entitlement(db,uid,now)
            quota=quota_state(db,uid,account) if limit else dict(total=0,used=0,remaining=0)
            from billing import node_allowance
            node=db.execute("SELECT n.* FROM nodes n JOIN cluster_streams s ON n.id=s.node_id WHERE s.user_id=? AND s.expires>?",(uid,now)).fetchone()
            remaining=node_allowance(db,uid,node,account) if limit and node else quota["remaining"]
            health=customer_health(db,uid,now)
            enabled=db.execute("SELECT id FROM cluster_destinations WHERE user_id=? AND enabled=1 ORDER BY id",(uid,)).fetchall()
            allowed={str(r['id']) for r in enabled[:limit]}
            for id,item in health.items():
                blocked='subscription_required' if not limit else 'capacity_exceeded' if item['state']!='disabled' and id not in allowed else None
                if blocked:item.update(state=blocked,fps=None,kbps=None,error=None)
            lease=db.execute("SELECT active FROM cluster_streams WHERE user_id=? AND expires>?",(uid,now)).fetchone()
            input_state=customer_input_state(limit,node,lease and lease["active"],now)
            pending=db.execute("SELECT id FROM payment_orders WHERE user_id=? AND kind='plan' AND status IN ('awaiting','pending') ORDER BY id LIMIT 1",(uid,)).fetchone()
            configured=db.execute("SELECT count(*) FROM cluster_destinations WHERE user_id=?",(uid,)).fetchone()[0]
            return jsonify(input_state=input_state,destinations=health,quota=quota,quota_exhausted=bool(limit and not remaining),node_remaining=remaining,pending_order=pending["id"] if pending else None,outputs_limit=limit,outputs_configured=configured)

    @app.get("/my-stream")
    def my_stream():
        return stream_page("my_stream")

    @app.get("/my-destinations")
    def user_destinations():
        return stream_page("user_destinations")

    def stream_page(page):
        if not g.user or g.admin: abort(403)
        with connect() as db:
            row=db.execute("SELECT s.*,n.domain,n.name AS node_name,n.traffic_mode,n.relay_ready,n.maintenance,n.ingest_port,COALESCE(n.last_seen,0) AS last_seen FROM cluster_streams s JOIN nodes n ON n.id=s.node_id WHERE user_id=? AND expires>?",(g.user["id"],int(time.time()))).fetchone()
            from billing import quota_state
            account,limit=entitlement(db,g.user["id"])
            quota=quota_state(db,g.user["id"],account) if limit else dict(total=0,used=0,remaining=0)
            if not limit:row=None
            from billing import node_allowance
            effective_remaining=node_allowance(db,g.user["id"],{"id":row["node_id"],"traffic_mode":row["traffic_mode"]},account) if row else quota["remaining"]
            outputs=db.execute("SELECT id,platform,enabled,name FROM cluster_destinations WHERE user_id=? ORDER BY id",(g.user["id"],)).fetchall()
            from domain_state import effective_node
            server_host=effective_node(db,row["node_id"],row["domain"],row["ingest_port"]) if row else None
        return render_template("cluster.html",server_host=server_host,quota=quota,effective_remaining=effective_remaining,page=page,assignment=row,key=box.decrypt(row["secret"]).decode() if row and page=="my_stream" else "",outputs=outputs,limit=limit,now=int(time.time()),customer_platforms=CUSTOMER_PLATFORMS)

    @app.post("/my-stream/allocate")
    def allocate_stream():
        if not g.user or g.admin: abort(403)
        uid=g.user["id"]
        desired=request.form.get("node","auto")
        now=int(time.time())
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM cluster_streams WHERE expires<=?",(now,))
            account,limit=entitlement(db,uid,now)
            if not limit:abort(403,description="subscription_required")
            from billing import quota_state,account_node_allowance
            if not quota_state(db,uid,account)["remaining"] and not any(account_node_allowance(db,uid,n,account) for n in db.execute("SELECT * FROM nodes")):abort(409,description="quota_exhausted")
            old=db.execute("SELECT * FROM cluster_streams WHERE user_id=?",(uid,)).fetchone()
            if old:
                # A lease is sticky; never silently move a broadcast.
                node=db.execute("SELECT * FROM nodes WHERE id=?",(old["node_id"],)).fetchone()
                if desired not in ("auto",str(old["node_id"])):abort(409,description="server_assigned")
                if not node or node["maintenance"] or not node["relay_ready"] or not node["last_seen"] or now-node["last_seen"]>=20 or node["worker_outputs"]<limit or not account_node_allowance(db,uid,node,account) or node_pressure(node) is None or node_pressure(node)>=LOAD_LIMIT:abort(409,description="assigned_unavailable")
                db.execute("UPDATE cluster_streams SET expires=? WHERE user_id=?",(now+LEASE,uid))
                return redirect(url_for("my_stream"),303)
            rows=candidates(db,now,limit,account["traffic_bytes"],uid=uid,account=account)
            if desired!="auto": rows=[r for r in rows if str(r["id"])==desired]
            if not rows: abort(409,description="node_unavailable")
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
        name=CUSTOMER_PLATFORMS.get(platform,"")
        try: target=output_url(platform,request.form.get("server",""),request.form.get("key",""))
        except AparatTargetError as exc:abort(400,description=str(exc))
        except (ValueError,TypeError): abort(400,description="destination_invalid")
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            _,limit=entitlement(db,g.user["id"])
            if not limit:abort(403,description="subscription_required")
            if db.execute("SELECT count(*) FROM cluster_destinations WHERE user_id=?",(g.user["id"],)).fetchone()[0]>=limit: abort(409,description="destination_limit")
            db.execute("INSERT INTO cluster_destinations(user_id,platform,target,name) VALUES (?,?,?,?)",(g.user["id"],platform,box.encrypt(target.encode()),name))
        return redirect(url_for("user_destinations"),303)

    @app.post("/my-stream/destinations/<int:i>/<action>")
    def stream_destination_change(i,action):
        if not g.user or g.admin: abort(403)
        if action=="edit":
            uid=g.user["id"]
            platform=request.form.get("platform","")
            name=CUSTOMER_PLATFORMS.get(platform,"")
            server=request.form.get("server","").strip()
            key=request.form.get("key","").strip()
            if platform not in CUSTOMER_PLATFORMS or bool(server)!=bool(key):
                return form_failure(400,"destination_invalid",url_for("user_destinations",edit_notice="invalid"))
            try:target=output_url(platform,server,key) if server else None
            except AparatTargetError as exc:abort(400,description=str(exc))
            except (ValueError,TypeError):
                return form_failure(400,"destination_invalid",url_for("user_destinations",edit_notice="invalid"))
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                row=db.execute("SELECT platform FROM cluster_destinations WHERE id=? AND user_id=?",(i,uid)).fetchone()
                if not row:abort(404)
                _,limit=entitlement(db,uid)
                if not limit:abort(403)
                if target is None and platform!=row["platform"]:
                    return form_failure(400,"destination_invalid",url_for("user_destinations",edit_notice="invalid"))
                if target is not None:
                    db.execute("UPDATE cluster_destinations SET name=?,platform=?,target=? WHERE id=? AND user_id=?",(name,platform,box.encrypt(target.encode()),i,uid))
            return redirect(url_for("user_destinations",edit_notice="saved"),303)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if action=="enable":
                _,limit=entitlement(db,g.user["id"])
                if not limit:abort(403)
                if db.execute("SELECT count(*) FROM cluster_destinations WHERE user_id=? AND enabled=1 AND id!=?",(g.user["id"],i)).fetchone()[0]>=limit:abort(409,description="destination_limit")
            if action=="delete": result=db.execute("DELETE FROM cluster_destinations WHERE id=? AND user_id=?",(i,g.user["id"]))
            elif action in ("enable","disable"): result=db.execute("UPDATE cluster_destinations SET enabled=? WHERE id=? AND user_id=?",(int(action=="enable"),i,g.user["id"]))
            else: abort(404)
            if not result.rowcount: abort(404)
        return redirect(url_for("user_destinations"),303)
