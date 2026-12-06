"""Authorized relay worker. No inbound management socket beyond loopback."""
import json, os, re, secrets, time, threading, subprocess, urllib.request, urllib.error, ipaddress, socket, hashlib, hmac, base64, ssl
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from node_agent import sample, NoRedirect
from cluster import output_url, CUSTOMER_PLATFORMS
from relay_engine import Relay, kick_target
from diagnostics import EventBuffer
from relay_engine import tcp_snapshot, retry_delay
EVENTS=EventBuffer()

API="http://127.0.0.1:19997/v3"
OPENER=urllib.request.build_opener(NoRedirect())
LOCK=threading.Lock()
allowed={}
admission_open=False
last_contact=0
status={"ready":False,"users":[]}
jobs={}
retry={}
output_pending={}
output_errors={}
network_samples={}
network_alerts={}
retry_attempts={}
retry_targets={}
api_secret=""
reader_secret=""

def poll_error_category(exc):
    # Never log exception strings, URLs, credentials or response bodies.
    if isinstance(exc,urllib.error.HTTPError):return "http_"+str(exc.code)
    cause=exc.reason if isinstance(exc,urllib.error.URLError) else exc
    if isinstance(cause,ssl.SSLError):return "tls"
    if isinstance(cause,socket.gaierror):return "dns"
    if isinstance(cause,TimeoutError):return "timeout"
    if isinstance(cause,ConnectionError):return "connection"
    if isinstance(exc,(ValueError,KeyError,TypeError)):return "invalid_response"
    return "transport"

def call(url, data=None, token=None, timeout=4):
    headers={"Content-Type":"application/json"}
    if token: headers["Authorization"]="Bearer "+token
    elif url.startswith(API+"/"): headers["Authorization"]="Basic "+base64.b64encode(("api:"+api_secret).encode()).decode()
    req=urllib.request.Request(url,data=json.dumps(data).encode() if data is not None else None,headers=headers)
    with OPENER.open(req,timeout=timeout) as response:
        return json.loads(response.read(2*1024*1024))

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,code,body=None):
        data=json.dumps(body).encode() if body is not None else b""
        self.send_response(code);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
    def do_GET(self):
        if self.path!="/status": return self.reply(404)
        with LOCK: snapshot=dict(status)
        self.reply(200,snapshot)
    def do_POST(self):
        if self.path!="/auth": return self.reply(404)
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=8192: return self.reply(400)
            d=json.loads(self.rfile.read(n))
            with LOCK:
                valid=time.monotonic()-last_contact<20 and d.get("path") in allowed
                can_publish=admission_open
            local=d.get("ip") in ("127.0.0.1","::1")
            if local and d.get("action")=="api" and d.get("user")=="api" and hmac.compare_digest(str(d.get("password","")),api_secret):
                return self.reply(200)
            if valid and (can_publish and d.get("action")=="publish" and d.get("protocol") in ("rtmp","rtmps") or d.get("action")=="read" and d.get("protocol")=="rtsp" and local and d.get("user")=="reader" and hmac.compare_digest(str(d.get("password","")),reader_secret)):
                return self.reply(200)
        except Exception: pass
        self.reply(403)

def paths():
    items=[]
    for page in range(10):
        d=call(API+"/paths/list?itemsPerPage=100&page="+str(page),timeout=2)
        items.extend(d["items"])
        if page+1>=d.get("pageCount",1): return items
    return items

def kick(row):
    source=row.get("source") or {}
    sid=source.get("id","")
    if source.get("type") in ("rtmpConn","rtmpsConn") and re.fullmatch(r"[a-fA-F0-9-]{36}",sid):
        for route in ("rtmpsconns","rtmpconns"):
            try:
                call(API+"/"+route+"/kick/"+sid,{},timeout=2)
                break
            except Exception: pass

def collect_output(key,job):
    relay,_,uid=job
    count=relay.usage_bytes()
    if type(count) is int and count>0:
        output_pending[relay.usage_id]=dict(uid=uid,destination=key[1],session=relay.usage_id,bytes=count)
        while len(output_pending)>2000:
            output_pending.pop(next(iter(output_pending)))

def stop(job,key=None):
    job[0].stop()
    if key is not None:
        collect_output(key,job)

def safe_output(url,platform=None):
    server, key=url.rsplit("/",1)
    if not any(valid_target(p,server,key) for p in ((platform,) if platform else CUSTOMER_PLATFORMS)):
        return False
    host=urlsplit(url).hostname
    try:
        return all(ipaddress.ip_address(x[4][0]).is_global for x in socket.getaddrinfo(host,None,type=socket.SOCK_STREAM))
    except OSError: return False

def valid_target(platform,server,key):
    try: output_url(platform,server,key);return True
    except ValueError: return False

def reconcile(desired, ready):
    now=time.monotonic()
    wanted={}
    for path,s in desired.items():
        if path not in ready: continue
        for t in s["targets"][:5]:
            wanted[(path,t["id"])]=(t["url"],t.get("platform"))
    # One bounded socket query per cycle, never expose addresses or command lines.
    sockets=tcp_snapshot() if jobs else {}
    for k,j in list(jobs.items()):
        relay=j[0]
        metrics=sockets.get(relay.proc.pid)
        if metrics:
            network_samples[k]=(relay.proc.pid,now,metrics)
            if metrics.get("tcp_notsent",0)>=512*1024 and now-network_alerts.get(k,-1e9)>=60:
                network_alerts[k]=now
                EVENTS.add("relay_congested",destination=k[1],platform=j[1][1],**metrics)
        if now-relay.started>=60 and relay.output_health(now)["state"]=="sending":retry_attempts.pop(k,None)
        if wanted.get(k)!=j[1] or relay.proc.poll() is not None or relay.stalled(now):
            if wanted.get(k)==j[1]:
                diagnostic=relay.failure_report(now)
                sample=network_samples.get(k)
                if sample and sample[0]==relay.proc.pid and now-sample[1]<=15:
                    diagnostic.update(sample[2],tcp_sample_age_s=round(now-sample[1]))
                output_errors[k]=diagnostic["reason"]
                retry_attempts[k]=retry_attempts.get(k,0)+1
                EVENTS.add("relay_failed",destination=k[1],platform=j[1][1],**diagnostic)
                print("Relay destination",k[1],"platform="+str(j[1][1]),json.dumps(diagnostic,sort_keys=True),flush=True)
            else:
                output_errors.pop(k,None)
                print("Relay destination",k[1],"stopped: input unavailable or assignment changed" if k[0] not in ready else "stopped: destination changed or disabled",flush=True)
            stop(j,k);jobs.pop(k)
            network_samples.pop(k,None);network_alerts.pop(k,None)
            if wanted.get(k)==j[1]:retry[k]=now+retry_delay(j[1][1],retry_attempts[k])
            else:retry.pop(k,None);retry_attempts.pop(k,None)
    for k,(url,platform) in wanted.items():
        if retry_targets.get(k)!=(url,platform):
            retry_targets[k]=(url,platform);retry.pop(k,None);retry_attempts.pop(k,None)
        if k in jobs or retry.get(k,0)>now: continue
        retry[k]=now+10
        try:
            target=kick_target(url) if platform=="kick" else url
            if not safe_output(target,platform):
                output_errors[k]="policy";EVENTS.add("relay_policy_failed",destination=k[1],platform=platform,reason="policy");print("Relay destination",k[1],"policy",flush=True)
                continue
        except ValueError:
            output_errors[k]="policy";EVENTS.add("relay_policy_failed",destination=k[1],platform=platform,reason="policy")
            print("Relay destination",k[1],"policy",flush=True)
            continue
        source="rtsp://reader:"+reader_secret+"@127.0.0.1:18554/"+k[0]
        try: jobs[k]=(Relay(source,target=target,platform=platform),(url,platform),desired[k[0]]["id"])
        except (OSError,ValueError):
            output_errors[k]="start";EVENTS.add("relay_start_failed",destination=k[1],platform=platform,reason="start");print("Relay destination",k[1],"start",flush=True)
    for k in list(retry):
        if k not in wanted: retry.pop(k,None)
    for mapping in (retry_attempts,retry_targets,network_samples,network_alerts):
        for k in list(mapping):
            if k not in wanted:mapping.pop(k,None)
    for k in list(output_errors):
        if k not in wanted: output_errors.pop(k,None)

def health_report(current,ready):
    result=[]
    for path,s in current.items():
        for target in s["targets"][:5]:
            k=(path,target["id"]);job=jobs.get(k)
            profile="copy"
            item=dict(uid=s["id"],destination=k[1],state="connecting" if path in ready else "waiting",profile=profile,error=None)
            if path in ready and job and job[1]==(target["url"],target.get("platform")):
                item.update(job[0].output_health())
                if item["state"]=="sending" and output_errors.pop(k,None):EVENTS.add("relay_recovered",destination=k[1],platform=target.get("platform"))
            if path in ready and item["state"]!="sending" and k in output_errors:
                item.update(state="retrying",error=output_errors[k])
            result.append(item)
            if len(result)>=150:return result
    return result

def main():
    global allowed,last_contact,status,api_secret,reader_secret,admission_open,EVENTS
    directory=os.getenv("STATE_DIRECTORY")
    if directory:EVENTS=EventBuffer(Path(directory)/"pending-events.json")
    conf=json.loads((Path(os.environ["CREDENTIALS_DIRECTORY"])/"node.json").read_text())
    api_secret=hmac.new(conf["token"].encode(),b"local-api",hashlib.sha256).hexdigest()
    reader_secret=hmac.new(conf["token"].encode(),b"local-reader",hashlib.sha256).hexdigest()
    endpoint=conf["endpoint"].rstrip("/")
    p=urlsplit(endpoint)
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.query or p.fragment or p.path: raise ValueError("Invalid master URL")
    iface=conf["interface"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+",iface) or iface=="lo": raise ValueError("Invalid interface")
    server=ThreadingHTTPServer(("127.0.0.1",19090),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    prev=sample(iface)
    poll_error=None
    media_error=False
    cycle_failed=False
    while True:
        time.sleep(5)
        try:
            cur=sample(iface); dt=cur[0]-prev[0]; total=cur[1]-prev[1]
            metrics={"rx":max(0,(cur[3]-prev[3])*8/dt/1e6),"tx":max(0,(cur[4]-prev[4])*8/dt/1e6),"cpu":max(0,min(100,100*(1-(cur[2]-prev[2])/max(total,1)))),"ram":max(0,min(100,cur[5]))}
            prev=cur
            try:
                rows=paths();media_ready=True
                if media_error:
                    EVENTS.add("media_recovered");print("Local MediaMTX status recovered",flush=True)
                media_error=False
            except Exception as exc:
                rows=[];media_ready=False
                if not media_error:
                    EVENTS.add("media_failed",reason=poll_error_category(exc));print("Local MediaMTX status failed: "+poll_error_category(exc),flush=True)
                media_error=True
            ready={r["name"] for r in rows if r.get("ready")}
            with LOCK: current=dict(allowed)
            active=[v["id"] for k,v in current.items() if k in ready]
            usage=[]
            for row in rows:
                path=row.get("name");sid=(row.get("source") or {}).get("id","");count=row.get("inboundBytes",row.get("bytesReceived"))
                if path in current and path in ready and re.fullmatch(r"[a-fA-F0-9-]{36}",sid) and type(count) is int and count>=0:
                    usage.append(dict(uid=current[path]["id"],session=sid,bytes=count))
            for key,job in list(jobs.items()):
                collect_output(key,job)
            batch=list(output_pending.values())[:100]
            try:
                result=call(endpoint+"/api/cluster/poll",dict(metrics,active=active,ready=media_ready,max_outputs=5,usage=usage,meter_version=1,egress_usage=batch,output_health=health_report(current,ready),diagnostics=EVENTS.batch()),conf["token"])
                EVENTS.ack(result.get("diagnostics_ack"))
                if result.get("media_usage_version")==1:
                    for item in batch:
                        output_pending.pop(item["session"],None)
                desired={"live/"+s["key"]:s for s in result["streams"] if re.fullmatch(r"[A-Za-z0-9_-]{43}",s["key"])}
                with LOCK:
                    allowed=desired;last_contact=time.monotonic()
                    admission_open=result.get("admission_open",True) is True
                metrics["load"]=result.get("load")
                if poll_error:
                    EVENTS.add("master_poll_recovered");print("Master poll recovered",flush=True)
                poll_error=None
            except Exception as exc:
                category=poll_error_category(exc)
                if poll_error!=category:
                    EVENTS.add("master_poll_failed",reason=category);print("Master poll failed: "+category,flush=True)
                poll_error=category
                with LOCK:
                    admission_open=False
                    if time.monotonic()-last_contact>=20: allowed={}
                    desired={k:v for k,v in allowed.items() if not v.get("metered",False)}
                    allowed=desired
            # No fixed bitrate cap: authorize by lease and measured ingress quota.
            # A missing meter or revoked authorization stops publication.
            for row in rows:
                path=row["name"]
                if not row.get("ready"): continue
                count=row.get("inboundBytes",row.get("bytesReceived"))
                metered=desired.get(path,{}).get("metered",False)
                sid=(row.get("source") or {}).get("id","")
                no_meter=metered and (type(count) is not int or count<0 or not re.fullmatch(r"[a-fA-F0-9-]{36}",sid))
                if path not in desired or no_meter:
                    ready.discard(path);kick(row)
            reconcile(desired,ready)
            with LOCK:
                status=dict(metrics,ready=media_ready,master_error=poll_error,master_connected=bool(last_contact and time.monotonic()-last_contact<20),admission_open=admission_open,capacity=conf["capacity"],users=[{"id":s["id"],"username":s["username"]} for k,s in desired.items() if k in ready],outputs=len(jobs))
            if cycle_failed:EVENTS.add("worker_cycle_recovered")
            cycle_failed=False
        except Exception:
            if not cycle_failed:EVENTS.add("worker_cycle_failed",reason="unknown")
            cycle_failed=True
            with LOCK:
                allowed={};last_contact=0;admission_open=False;status={"ready":False,"users":[]}
            for key,job in list(jobs.items()): stop(job,key)
            jobs.clear()
            print("Worker cycle failed; retrying",flush=True)

if __name__=="__main__": main()
