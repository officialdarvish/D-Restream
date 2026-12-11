"""Transactional URL state. Operator readiness is external, never supplied by a browser."""
import hashlib,json,os,time
from pathlib import Path
from branding import DEFAULT_PUBLIC_PANEL_URL,public_panel_url,validate_origin

def init_domain_state(db):
    db.execute("CREATE TABLE IF NOT EXISTS domain_active (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, state TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS domain_history (revision INTEGER PRIMARY KEY, actor INTEGER NOT NULL, created INTEGER NOT NULL, before_state TEXT NOT NULL, after_state TEXT NOT NULL, proposal TEXT NOT NULL UNIQUE, kind TEXT NOT NULL)")
def active(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='domain_active'").fetchone():return None
    row=db.execute("SELECT revision,state FROM domain_active WHERE id=1").fetchone()
    return (row[0],json.loads(row[1])) if row else None
def snapshot(db):
    current=active(db)
    if current:return current
    row=db.execute("SELECT value FROM tg_settings WHERE key='site'").fetchone()
    # Preserve pre-migration canonical and bot links; unify on approved apply.
    return 0,{"web":DEFAULT_PUBLIC_PANEL_URL,"links":public_panel_url(row[0] if row else ""),"aliases":{}}
def public_origin(db):
    current=active(db)
    return current[1]["web"] if current else DEFAULT_PUBLIC_PANEL_URL
def former_web_hosts(db):
    if not active(db):return set()
    hosts=set()
    for r in db.execute("SELECT before_state,after_state FROM domain_history"):
        for value in r:
            hosts.add(json.loads(value)["web"].split("://",1)[1])
    return hosts

def links_origin(db,legacy=""):
    current=active(db)
    return current[1]["links"] if current else public_panel_url(legacy)
def effective_node(db,node_id,host,port):
    current=active(db)
    alias=current[1]["aliases"].get(str(node_id)) if current else None
    return alias["host"] if alias and alias["source"]==host and alias["port"]==port else host
def encode(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True)
def proposal(db,web,changes=None,*,rollback=False):
    revision,before=snapshot(db)
    topology={str(r[0]):{"source":r[1],"port":r[2]} for r in db.execute("SELECT id,domain,ingest_port FROM nodes WHERE domain IS NOT NULL ORDER BY id")}
    if rollback:
        row=db.execute("SELECT before_state FROM domain_history WHERE revision=?",(revision,)).fetchone()
        if not row:raise ValueError("No previous revision")
        after=json.loads(row[0])
    else:
        web=validate_origin(web)
        after={"web":web,"links":web,"aliases":dict(before["aliases"])}
        if changes is not None:
            from cluster import domain_ok
            if set(changes)!=set(topology) or not all(domain_ok(v) for v in changes.values()):raise ValueError("Invalid node list")
            after["aliases"]={k:{**topology[k],"host":v} for k,v in changes.items() if v!=topology[k]["source"]}
    for k,a in after["aliases"].items():
        if k not in topology or any(a[x]!=topology[k][x] for x in ("source","port")):raise ValueError("Node topology changed")
    for k,a in after["aliases"].items():
        if any(other!=k and a["host"]==v["source"] for other,v in topology.items()):
            raise ValueError("Alias collides with another physical node")
    effective=[after["aliases"].get(k,{}).get("host",v["source"]) for k,v in topology.items()]
    if len(set(effective))!=len(effective):raise ValueError("Duplicate node address")
    data={"revision":revision,"before":before,"after":after,"topology":topology,"kind":"rollback" if rollback else "apply"}
    data["digest"]=hashlib.sha256(encode(data).encode()).hexdigest()
    return data
def readiness(p,now=None):
    """Fail closed. Only a trusted read-only operator file can attest live checks."""
    path=os.getenv("DOMAIN_READINESS_FILE")
    if not path:return False
    try:
        with Path(path).open("rb") as f:raw=f.read(16385)
        if len(raw)>16384:return False
        e=json.loads(raw)
        now=time.time() if now is None else now
        if not isinstance(e,dict) or e.get("proposal")!=p["digest"] or type(e.get("verified_at")) is not int or not 0<=now-e["verified_at"]<=600:return False
        checks={"apex_dns","www_dns","https_apex","https_www","old_web","old_docks","login","no_worker_restart","payment_unchanged"}
        if p["before"]["aliases"]!=p["after"]["aliases"]:
            checks|={"old_ingest","new_rtmps","node_heartbeat","synthetic_publish","reconnect","same_node_identity"}
        return type(e.get("downtime_seconds")) is int and e["downtime_seconds"]==0 and isinstance(e.get("checks"),dict) and all(e["checks"].get(k) is True for k in checks)
    except (OSError,ValueError,TypeError,KeyError):return False
def apply(db,p,actor,expected_digest):
    if p["digest"]!=expected_digest or not readiness(p):raise PermissionError("Not ready or stale preview")
    revision,before=snapshot(db)
    topology={str(r[0]):{"source":r[1],"port":r[2]} for r in db.execute("SELECT id,domain,ingest_port FROM nodes WHERE domain IS NOT NULL ORDER BY id")}
    if revision!=p["revision"] or before!=p["before"] or topology!=p["topology"]:raise ValueError("Stale revision")
    if p["before"]==p["after"]:raise ValueError("No change")
    next_rev=revision+1
    if revision:
        changed=db.execute("UPDATE domain_active SET revision=?,state=? WHERE id=1 AND revision=?",(next_rev,encode(p["after"]),revision)).rowcount
        if changed!=1:raise ValueError("Stale revision")
    else:db.execute("INSERT INTO domain_active VALUES(1,?,?)",(next_rev,encode(p["after"])))
    db.execute("INSERT INTO domain_history VALUES(?,?,?,?,?,?,?)",(next_rev,actor,int(time.time()),encode(before),encode(p["after"]),p["digest"],p["kind"]))
