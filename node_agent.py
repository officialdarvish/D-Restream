"""Host-only telemetry agent; never accepts commands from the controller."""
import json
import os
from pathlib import Path
import time
import urllib.request
from urllib.parse import urlsplit

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def sample(iface):
    cpu=list(map(int,Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
    mem={}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key,_,value=line.partition(":")
        if key in ("MemTotal","MemAvailable"): mem[key]=int(value.split()[0])
    path=Path("/sys/class/net")/iface/"statistics"
    rx=int((path/"rx_bytes").read_text()); tx=int((path/"tx_bytes").read_text())
    return time.monotonic(),sum(cpu),cpu[3]+cpu[4],rx,tx,100*(1-mem["MemAvailable"]/mem["MemTotal"])

def main():
    conf=json.loads((Path(os.environ["CREDENTIALS_DIRECTORY"])/"node.json").read_text())
    endpoint=conf["endpoint"]
    p=urlsplit(endpoint)
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.query or p.fragment: raise ValueError("Invalid HTTPS endpoint")
    iface=conf["interface"]
    if "/" in iface or iface in ("",".",".."): raise ValueError("Invalid interface")
    opener=urllib.request.build_opener(NoRedirect())
    previous=sample(iface)
    while True:
        time.sleep(5)
        try:
            now=sample(iface)
            elapsed=now[0]-previous[0]
            total=now[1]-previous[1]
            data={"rx":max(0,(now[3]-previous[3])*8/elapsed/1000000),
                  "tx":max(0,(now[4]-previous[4])*8/elapsed/1000000),
                  "cpu":max(0,min(100,100*(1-(now[2]-previous[2])/total))) if total>0 else None,
                  "ram":max(0,min(100,now[5]))}
            previous=now
            req=urllib.request.Request(endpoint.rstrip("/")+"/api/nodes/heartbeat",data=json.dumps(data).encode(),headers={"Content-Type":"application/json","Authorization":"Bearer "+conf["token"]},method="POST")
            with opener.open(req,timeout=4) as response:
                response.read(1024)
        except Exception:
            print("Telemetry delivery failed; retrying",flush=True)

if __name__=="__main__":
    main()
