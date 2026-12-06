"""Bounded structured operational diagnostics. No raw messages or credentials."""
import json
import re
import time
import uuid
import threading
import os
from pathlib import Path
from datetime import datetime, timezone

KINDS={"relay_failed","relay_recovered","relay_start_failed","relay_policy_failed","relay_congested",
       "master_poll_failed","master_poll_recovered","media_failed","media_recovered",
       "worker_cycle_failed","worker_cycle_recovered","node_offline","node_online",
       "node_media_failed","node_media_recovered","supervisor_failed","supervisor_recovered",
       "preview_failed","http_error","telegram_failed","telegram_recovered","audience_verification_failed"}
REASONS={"tls","closed","dns","timeout","authentication","codec","connection","input",
         "unknown","network","rate_limit","stalled","start","policy","invalid_response","transport","unavailable"}
PLATFORMS={"kick","aparat","youtube","twitch","telelive","facebook","custom"}
MAX_PENDING=512
BATCH=20
RETENTION=7*86400
MAX_ROWS=10000

def safe_reason(value):
    return value if isinstance(value,str) and (value in REASONS or re.fullmatch(r"http_[1-5][0-9]{2}",value)) else "unknown"

def clean(event,now=None):
    if not isinstance(event,dict):return None
    kind=event.get("kind");eid=event.get("id")
    if not isinstance(kind,str) or kind not in KINDS or not isinstance(eid,str) or not re.fullmatch(r"[a-f0-9]{32}",eid):return None
    now=int(time.time()) if now is None else now
    at=event.get("at")
    if type(at) is not int or not now-RETENTION<=at<=now+300:at=now
    out=dict(id=eid,kind=kind,at=at)
    for k in ("reason","cause"):
        if k in event:out[k]=safe_reason(event[k])
    if isinstance(event.get("stage"),str) and event["stage"] in ("input","output","unknown"):out["stage"]=event["stage"]
    if event.get("api_stage") in ("credentials","token","channel","subscription_list","subscription_create","unknown"):out["api_stage"]=event["api_stage"]
    if isinstance(event.get("platform"),str) and event["platform"] in PLATFORMS:out["platform"]=event["platform"]
    for k,lo,hi in (("destination",1,2**63-1),("exit",-255,255),("elapsed_s",0,10**9),
                    ("frames",0,10**15),("bytes",0,10**15),("status",400,599)):
        x=event.get(k)
        if type(x) is int and lo<=x<=hi:out[k]=x
    if event.get("tcp_family") in ("ipv4","ipv6"):out["tcp_family"]=event["tcp_family"]
    if event.get("tcp_cc") in ("cubic","bbr","reno","other"):out["tcp_cc"]=event["tcp_cc"]
    for k in ("tcp_sendq","tcp_notsent","tcp_cwnd","tcp_retrans","tcp_delivery_kbps","tcp_rtt_ms","tcp_acked_bytes","tcp_sample_age_s"):
        x=event.get(k)
        if type(x) is int and 0<=x<=10**15:out[k]=x
    return out

class EventBuffer:
    def __init__(self,path=None):
        self.lock=threading.Lock()
        self.path=Path(path) if path else None
        self.events=[]
        if self.path:
            try:
                if self.path.stat().st_size<=512*1024:
                    data=json.loads(self.path.read_text())
                    if isinstance(data,list):self.events=[e for x in data[-MAX_PENDING:] if (e:=clean(x))]
            except (OSError,ValueError,TypeError):pass

    def _save(self):
        if not self.path:return
        try:
            tmp=self.path.with_suffix(".tmp")
            fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
            with os.fdopen(fd,"w") as stream:json.dump(self.events,stream,separators=(",",":"))
            os.replace(tmp,self.path)
        except OSError:pass # Reporting cannot interrupt live media.

    def add(self,kind,**fields):
        item=clean(dict(fields,id=uuid.uuid4().hex,kind=kind,at=int(time.time())))
        if item is None:return
        with self.lock:
            self.events.append(item)
            self.events=self.events[-MAX_PENDING:]
            self._save()

    def batch(self):
        with self.lock:return [dict(e) for e in self.events[:BATCH]]

    def ack(self,ids):
        if not isinstance(ids,list):return
        accepted={x for x in ids[:BATCH] if isinstance(x,str)}
        if not accepted:return
        with self.lock:
            self.events=[e for e in self.events if e["id"] not in accepted]
            self._save()

LOCAL=EventBuffer()

def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS operational_events(
        seq INTEGER PRIMARY KEY AUTOINCREMENT,node_id INTEGER NOT NULL,event_id TEXT NOT NULL,
        occurred INTEGER NOT NULL,received INTEGER NOT NULL,payload TEXT NOT NULL,
        sent INTEGER NOT NULL DEFAULT 0,UNIQUE(node_id,event_id))""")
    db.execute("CREATE INDEX IF NOT EXISTS operational_pending ON operational_events(sent,seq)")
    db.execute("CREATE TABLE IF NOT EXISTS operational_node_state(node_id INTEGER PRIMARY KEY,state TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS operational_runtime(key TEXT PRIMARY KEY,value INTEGER NOT NULL)")

def record(db,node_id,events,now):
    if not isinstance(events,list):return []
    ack=[]
    for item in events[:BATCH]:
        e=clean(item,now)
        if not e:continue
        db.execute("INSERT OR IGNORE INTO operational_events(node_id,event_id,occurred,received,payload) VALUES (?,?,?,?,?)",
                   (node_id,e["id"],e["at"],now,json.dumps(e,separators=(",",":"))))
        ack.append(e["id"])
    return ack

def record_optional(db,node_id,events,now):
    # Optional telemetry cannot invalidate heartbeat, quota or stream leases.
    import sqlite3
    if not isinstance(events,list) or not events:return []
    db.execute("SAVEPOINT diag_events")
    try:
        ack=record(db,node_id,events,now)
        db.execute("RELEASE diag_events")
        return ack
    except sqlite3.Error:
        db.execute("ROLLBACK TO diag_events")
        db.execute("RELEASE diag_events")
        return []

def scan_nodes(db,now):
    for node in db.execute("SELECT id,last_seen,relay_ready,maintenance FROM nodes WHERE domain IS NOT NULL AND last_seen IS NOT NULL"):
        nid=node["id"]
        state="maintenance" if node["maintenance"] else "offline" if now-node["last_seen"]>30 else "media_failed" if not node["relay_ready"] else "online"
        old=db.execute("SELECT state FROM operational_node_state WHERE node_id=?",(nid,)).fetchone()
        previous=old[0] if old else None
        if state==previous:continue
        kind={"offline":"node_offline","media_failed":"node_media_failed"}.get(state)
        if state=="online" and previous in ("offline","media_failed"):kind="node_online" if previous=="offline" else "node_media_recovered"
        if kind:record(db,nid,[dict(id=uuid.uuid4().hex,at=now,kind=kind)],now)
        db.execute("INSERT INTO operational_node_state VALUES (?,?) ON CONFLICT(node_id) DO UPDATE SET state=excluded.state",(nid,state))
    db.execute("DELETE FROM operational_node_state WHERE node_id NOT IN (SELECT id FROM nodes)")
    db.execute("DELETE FROM operational_events WHERE received<?",(now-RETENTION,))
    db.execute("DELETE FROM operational_events WHERE seq <= COALESCE((SELECT seq FROM operational_events ORDER BY seq DESC LIMIT 1 OFFSET ?),0)",(MAX_ROWS,))

def stamp(t):
    return datetime.fromtimestamp(t,timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

def report(rows,nodes,now):
    lines=["D RESTREAM | OPERATIONAL INCIDENT REPORT","Generated: "+stamp(now),
           "Only allowlisted diagnostics; no stream keys, tokens, URLs or user identities.",
           "Events: "+str(len(rows)),"","=== INCIDENTS ==="]
    for r in rows:
        e=clean(json.loads(r["payload"]),now)
        if not e:continue
        origin="master-panel" if r["node_id"]==0 else "node #"+str(r["node_id"])
        data=" ".join(k+"="+str(e[k]) for k in ("platform","destination","reason","api_stage","stage","cause","exit","elapsed_s","frames","bytes","status","tcp_family","tcp_cc","tcp_sendq","tcp_notsent","tcp_cwnd","tcp_retrans","tcp_delivery_kbps","tcp_rtt_ms","tcp_acked_bytes","tcp_sample_age_s") if k in e)
        lines.append(stamp(e["at"])+" | "+origin+" | "+e["kind"]+(" | "+data if data else ""))
    lines.extend(["","=== CURRENT NODE SNAPSHOT ==="])
    for n in nodes:
        state="maintenance" if n["maintenance"] else "offline" if not n["last_seen"] or now-n["last_seen"]>20 else "ready" if n["relay_ready"] else "media_unready"
        def metric(k):
            v=n[k]
            return f"{v:.1f}" if type(v) in (int,float) else "-"
        lines.append("node #"+str(n["id"])+" | "+state+" | CPU "+metric("cpu")+"% RAM "+metric("ram")+"% RX "+metric("rx")+" Mbps TX "+metric("tx")+" Mbps | active="+str(n["active_users"]))
    return ("\n".join(lines)+"\n").encode("utf-8")

def runtime(db,key,default=0):
    r=db.execute("SELECT value FROM operational_runtime WHERE key=?",(key,)).fetchone()
    return int(r[0]) if r else default

def put_runtime(db,key,value):
    db.execute("INSERT INTO operational_runtime VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(key,int(value)))

def flush_once(connect,box,send,now=None):
    from telegram_payments import setting,owner_chat
    now=int(time.time()) if now is None else now
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        scan_nodes(db,now)
        batch=LOCAL.batch()
        ack=record(db,0,batch,now)
        enabled=setting(db,"diagnostics_enabled","1")=="1" and setting(db,"enabled")=="1"
        target=owner_chat(db) if enabled else None
        encrypted=setting(db,"token") if target else None
        due=runtime(db,"next_attempt")<=now
        rows=db.execute("SELECT * FROM operational_events WHERE sent=0 ORDER BY seq LIMIT 200").fetchall() if encrypted and due else []
        nodes=db.execute("SELECT id,last_seen,relay_ready,maintenance,cpu,ram,rx,tx,active_users FROM nodes WHERE domain IS NOT NULL ORDER BY id LIMIT 200").fetchall() if rows else []
        if rows:put_runtime(db,"next_attempt",now+60)
    LOCAL.ack(ack)
    if not rows:return False
    try:
        token=box.decrypt(encrypted).decode()
        # Verify ownership and bot settings again before sending.
        with connect() as db:
            if owner_chat(db)!=target or setting(db,"token")!=encrypted or setting(db,"enabled")!="1" or setting(db,"diagnostics_enabled","1")!="1":return False
        send(token,target,"d-restream-"+datetime.fromtimestamp(now,timezone.utc).strftime("%Y%m%d-%H%M%SZ")+".log",report(rows,nodes,now),len(rows))
    except Exception:
        with connect() as db:
            attempts=runtime(db,"attempts")+1
            put_runtime(db,"attempts",attempts)
            put_runtime(db,"next_attempt",now+min(900,60*2**min(attempts-1,4)))
        return False
    with connect() as db:
        db.executemany("UPDATE operational_events SET sent=1 WHERE seq=?",[(r["seq"],) for r in rows])
        put_runtime(db,"last_sent",now);put_runtime(db,"attempts",0)
    return True

def run(connect,box):
    from telegram_bot import send_log_document
    while True:
        try:flush_once(connect,box,send_log_document)
        except Exception:
            # Never recursively report the reporter's own exceptions.
            print("Operational reporter cycle failed",flush=True)
        time.sleep(10)
