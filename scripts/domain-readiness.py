#!/usr/bin/env python3
"""Read-only network checks for a reviewed proposal. Writes only the evidence file.
Run from an independently trusted operator workstation, never from a web request.
No DNS changes, SSH, private keys, credentials, or publishing performed here.
"""
import argparse,hashlib,http.client,ipaddress,json,os,socket,ssl,tempfile,time
from pathlib import Path
from urllib.parse import urlsplit
def encode(v):return json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=True)
def dns(host):
    addresses={str(ipaddress.ip_address(a[4][0])) for a in socket.getaddrinfo(host,None,type=socket.SOCK_STREAM)}
    if not addresses or any(not ipaddress.ip_address(x).is_global for x in addresses):raise ValueError("DNS must resolve only public addresses")
    return addresses
def tls(host,port,addresses):
    ctx=ssl.create_default_context()
    for addr in sorted(addresses):
        with socket.create_connection((addr,port),timeout=8) as raw:
            with ctx.wrap_socket(raw,server_hostname=host):pass
def http(host):
    c=http.client.HTTPSConnection(host,443,timeout=8,context=ssl.create_default_context())
    try:
        c.request("GET","/",headers={"User-Agent":"Service-Gaming-Operator-Readiness/1"})
        if not 200<=c.getresponse().status<400:raise ValueError("HTTPS root not healthy")
    finally:c.close()
def host(origin):
    p=urlsplit(origin)
    if p.scheme!="https" or not p.hostname or p.netloc!=p.hostname or p.path or p.query or p.fragment:raise ValueError("Invalid origin")
    return p.hostname
def verify(p,expected):
    d=dict(p);digest=d.pop("digest")
    if hashlib.sha256(encode(d).encode()).hexdigest()!=digest:raise ValueError("Proposal digest mismatch")
    new=host(p["after"]["web"])
    if not expected or any(not ipaddress.ip_address(x).is_global for x in expected):raise ValueError("Expected public addresses required")
    for h in (new,"www."+new):
        a=dns(h)
        if a!=expected:raise ValueError("Unexpected public DNS for "+h)
        tls(h,443,a);http(h)
    for h in {host(p["before"]["web"]),host(p["before"]["links"]),host(p["after"]["links"])}:
        tls(h,443,dns(h));http(h)
    if p["before"]["aliases"]!=p["after"]["aliases"]:
        for node,top in p["topology"].items():
            before=p["before"]["aliases"].get(node,{}).get("host",top["source"])
            after=p["after"]["aliases"].get(node,{}).get("host",top["source"])
            if before==after:continue
            a=dns(before);b=dns(after)
            if a!=b or b!=dns(top["source"]):raise ValueError("Alias does not resolve to same node")
            tls(before,top["port"],a);tls(after,top["port"],b)
    return digest
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proposal",type=Path)
    parser.add_argument("--expected-web-ip",action="append",required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--confirm-web-tests",action="store_true",help="Operator personally verified login on both hosts, existing Dock, no worker restart, and payment unchanged")
    parser.add_argument("--confirm-ingest-tests",action="store_true",help="Operator personally verified old/new ingest synthetic publish, node identity and heartbeat, and reconnect")
    parser.add_argument("--confirm-zero-downtime",action="store_true",help="Operator verified old endpoints remain served and no interruption expected")
    args=parser.parse_args()
    p=json.loads(args.proposal.read_text(encoding="utf-8"))
    ingest=p["before"]["aliases"]!=p["after"]["aliases"]
    if not args.confirm_web_tests or not args.confirm_zero_downtime or (ingest and not args.confirm_ingest_tests):
        parser.error("Manual end-to-end gates must actually be tested before confirming")
    digest=verify(p,{str(ipaddress.ip_address(x)) for x in args.expected_web_ip})
    keys="apex_dns www_dns https_apex https_www old_web old_docks login no_worker_restart payment_unchanged".split()
    if ingest:keys+="old_ingest new_rtmps node_heartbeat synthetic_publish reconnect same_node_identity".split()
    e=dict(proposal=digest,verified_at=int(time.time()),downtime_seconds=0,checks={k:True for k in keys})
    fd,path=tempfile.mkstemp(prefix=".domain-evidence-",dir=args.output.parent)
    try:
        with os.fdopen(fd,"w") as f:json.dump(e,f);f.write("\n")
        os.chmod(path,0o644);os.replace(path,args.output)
    finally:
        if os.path.exists(path):os.unlink(path)
    print("Network checks passed; operator attestations recorded. No settings applied.")
if __name__=="__main__":main()
