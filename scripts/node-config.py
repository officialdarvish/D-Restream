"""Local privileged setup client. Never print tokens."""
import getpass,json,os,re,sys,subprocess
from pathlib import Path
from urllib.parse import urlsplit
import urllib.request
from node_agent import NoRedirect
from cluster import domain_ok
from branding import public_panel_url, validate_origin

FILE=Path("/etc/d-restream-node/node.json")
def post(endpoint,path,data,token=None):
    p=urlsplit(endpoint)
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.path or p.query or p.fragment: raise SystemExit("Invalid master HTTPS URL")
    headers={"Content-Type":"application/json"}
    if token: headers["Authorization"]="Bearer "+token
    req=urllib.request.Request(endpoint+path,data=json.dumps(data).encode(),headers=headers)
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=10) as r: return json.load(r)
def save(data):
    FILE.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    tmp=FILE.with_suffix(".tmp")
    with os.fdopen(os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600),"w") as out: json.dump(data,out)
    tmp.replace(FILE)
def main():
    action=sys.argv[1]
    if action=="enroll":
        if FILE.exists(): raise SystemExit("Existing node credentials; refusing to overwrite.")
        domain=sys.argv[2]
        default=public_panel_url()
        endpoint=validate_origin(input(f"Master HTTPS URL [{default}] (verify HTTPS first): ").strip() or default)
        country=input("Server location [1=Outside Iran (subscription quota), 2=Iran (metered), default 1]: ").strip() or "1"
        if country not in ("1","2"):raise SystemExit("Invalid location")
        mode="iran" if country=="2" else "foreign"
        code=getpass.getpass("One-time node enrollment code: ").strip()
        routes=json.loads(subprocess.check_output(["ip","-j","route","get","1.1.1.1"]))
        iface=routes[0]["dev"]
        try: speed=int((Path("/sys/class/net")/iface/"speed").read_text())
        except (OSError,ValueError): speed=100
        capacity=min(100,speed) if speed>0 else 100
        data={"endpoint":endpoint,"domain":domain,"interface":iface,"capacity":capacity}
        data["token"]=post(endpoint,"/api/cluster/enroll",{"code":code,"domain":domain,"capacity":capacity,"traffic_mode":mode})["token"]
        save(data)
        print("Node enrolled; estimated link capacity:",capacity,"Mbps")
    elif action=="domain":
        data=json.loads(FILE.read_text());domain=sys.argv[2]
        if not domain_ok(domain): raise SystemExit("Invalid domain")
        post(data["endpoint"],"/api/cluster/domain",{"domain":domain},data["token"])
        data["domain"]=domain;save(data)
    elif action=="remove":
        data=json.loads(FILE.read_text())
        post(data["endpoint"],"/api/cluster/remove",{},data["token"])
    else: raise SystemExit("Unknown action")
if __name__=="__main__": main()
