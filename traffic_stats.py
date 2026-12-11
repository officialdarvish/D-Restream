"""Account media-volume statistics. Independent of billing and network counters."""
import hashlib
import re
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Asia/Tehran")
ADMIN_SCOPE = 0

def day_of(now):
    return datetime.fromtimestamp(now, ZONE).date().isoformat()

def init_traffic_stats(db):
    db.execute("""CREATE TABLE IF NOT EXISTS media_usage_daily(
        scope INTEGER NOT NULL, day TEXT NOT NULL,
        ingress INTEGER NOT NULL DEFAULT 0, egress INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(scope,day))""")
    db.execute("""CREATE TABLE IF NOT EXISTS media_usage_cursors(
        scope INTEGER NOT NULL, source TEXT NOT NULL, session TEXT NOT NULL,
        bytes INTEGER NOT NULL, PRIMARY KEY(scope,source,session))""")
    db.execute("""CREATE TABLE IF NOT EXISTS media_usage_meta(
        key TEXT PRIMARY KEY, value TEXT NOT NULL)""")
    db.execute("INSERT OR IGNORE INTO media_usage_meta VALUES ('started',?)",(day_of(time.time()),))
    db.execute("""CREATE TRIGGER IF NOT EXISTS media_usage_delete_user AFTER DELETE ON users
        BEGIN
          DELETE FROM media_usage_daily WHERE scope=OLD.id;
          DELETE FROM media_usage_cursors WHERE scope=OLD.id;
        END""")

def add_daily(db, scope, now, ingress=0, egress=0):
    if not ingress and not egress:
        return
    db.execute("""INSERT INTO media_usage_daily(scope,day,ingress,egress)
        VALUES (?,?,?,?) ON CONFLICT(scope,day) DO UPDATE SET
        ingress=ingress+excluded.ingress,egress=egress+excluded.egress""",
        (scope,day_of(now),ingress,egress))

def counter(db,scope,source,session,count,now,ingress=False):
    if type(count) is not int or not 0<=count<=10**15:
        return
    old=db.execute("SELECT bytes FROM media_usage_cursors WHERE scope=? AND source=? AND session=?",
                   (scope,source,session)).fetchone()
    delta=max(0,count-(old[0] if old else 0))
    db.execute("""INSERT INTO media_usage_cursors VALUES (?,?,?,?)
        ON CONFLICT(scope,source,session) DO UPDATE SET bytes=max(bytes,excluded.bytes)""",
        (scope,source,session,count))
    add_daily(db,scope,now,ingress=delta if ingress else 0,egress=0 if ingress else delta)

def admin_input(db,sample,now):
    if not sample or not sample.get("ready"):
        return
    source=sample.get("source") or {}
    identity=source.get("id") or sample.get("readyTime")
    if not identity:
        return
    session=hashlib.sha256(str(identity).encode()).hexdigest()
    counter(db,ADMIN_SCOPE,"admin-input",session,
            sample.get("inboundBytes",sample.get("bytesReceived")),now,ingress=True)

def admin_output(db,job,now):
    session=getattr(job,"usage_id",None)
    if not isinstance(session,str):
        return
    counter(db,ADMIN_SCOPE,"admin-output",session,job.usage_bytes(),now)

def record_egress(db,nid,items,now):
    if not isinstance(items,list) or len(items)>200:
        raise ValueError("invalid output usage")
    for item in items:
        if not isinstance(item,dict):
            raise ValueError("invalid output usage")
        uid=item.get("uid"); dest=item.get("destination"); session=item.get("session"); count=item.get("bytes")
        if (type(uid) is not int or not 1<=uid<2**63 or type(dest) is not int or not 1<=dest<2**63
            or not isinstance(session,str) or not re.fullmatch(r"[a-f0-9]{32}",session)
            or type(count) is not int or not 0<=count<=10**15):
            raise ValueError("invalid output usage")
        source="node:"+str(nid)+":destination:"+str(dest)
        # New counters require current ownership and allocation. An existing
        # counter may finish after release/deletion, but only on the same node.
        existing=db.execute("SELECT 1 FROM media_usage_cursors WHERE scope=? AND source=? AND session=?",
                            (uid,source,session)).fetchone()
        if not existing and not db.execute("""SELECT 1 FROM cluster_streams s
            JOIN cluster_destinations d ON d.user_id=s.user_id
            WHERE s.node_id=? AND s.user_id=? AND d.id=?""",(nid,uid,dest)).fetchone():
            continue
        counter(db,uid,source,session,count,now)

def report(db,scope,selected=None,now=None,days_count=None):
    if days_count is not None and (type(days_count) is not int or days_count not in (7,30)):
        raise ValueError("invalid range")
    count=days_count or 10
    now=time.time() if now is None else now
    today=date.fromisoformat(day_of(now))
    if selected is None:
        end=today
    else:
        if not isinstance(selected,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",selected):
            raise ValueError("invalid day")
        end=date.fromisoformat(selected)
        if end>today or end<date(1970,1,11):
            raise ValueError("invalid day")
    start=end-timedelta(days=count-1)
    coverage=db.execute("SELECT value FROM media_usage_meta WHERE key='started'").fetchone()[0]
    totals=db.execute("SELECT COALESCE(sum(ingress),0),COALESCE(sum(egress),0) FROM media_usage_daily WHERE scope=?",(scope,)).fetchone()
    ingress=totals[0]
    if scope!=ADMIN_SCOPE:
        old=db.execute("SELECT ingress_bytes FROM usage_totals WHERE user_id=?",(scope,)).fetchone()
        ingress=old[0] if old else 0
    rows={r[0]:(r[1],r[2]) for r in db.execute(
        "SELECT day,ingress,egress FROM media_usage_daily WHERE scope=? AND day BETWEEN ? AND ?",
        (scope,start.isoformat(),end.isoformat()))}
    days=[]
    for i in range(count):
        day=(start+timedelta(days=i)).isoformat()
        pair=rows.get(day,(0,0)) if day>=coverage else (None,None)
        # The new explicit chart ranges distinguish unmeasured directions
        # from recorded values. Legacy 10-day API stays compatible.
        if days_count is not None:
            pair=tuple(v if v is not None and v>0 else None for v in rows.get(day,(None,None)))
        days.append(dict(day=day,ingress=pair[0],egress=pair[1]))
    last_day=db.execute("SELECT max(day) FROM media_usage_daily WHERE scope=? AND (ingress>0 OR egress>0)",(scope,)).fetchone()[0]
    if days_count is not None:
        if not ingress:ingress=None
        if not totals[1]:egress=None
        else:egress=totals[1]
    else:egress=totals[1]
    return dict(last_recorded_day=last_day,range_days=count,today=today.isoformat(),selected=end.isoformat(),coverage=coverage,
                timezone="Asia/Tehran",scope="shared_admin" if scope==ADMIN_SCOPE else "account",
                lifetime=dict(ingress=ingress,egress=egress),days=days,
                updated=int(now))
