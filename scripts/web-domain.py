#!/usr/bin/env python3
"""Master web-only migration. No Docker, DNS, ingest, node or .env writes."""
import argparse
import fcntl
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time

OLD="stream.botgiftshop.ir"
APEX="servicegaming.ir"
WWW="www.servicegaming.ir"
NAMES=(OLD,APEX,WWW)
MARK="# Managed by Service Gaming web-domain migration"
NAME="service-gaming-web-migration.conf"
AVAILABLE=Path("/etc/nginx/sites-available")/NAME
ENABLED=Path("/etc/nginx/sites-enabled")/NAME
ROOT=Path("/var/www/d-restream-acme")
CERT=Path("/etc/letsencrypt/live/servicegaming-web")
UPSTREAM="http://127.0.0.1:18080"

def run(*args,check=True):
    return subprocess.run(args,check=check,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180)

def addresses(name):
    try:return sorted({x[4][0] for x in socket.getaddrinfo(name,None,type=socket.SOCK_STREAM)})
    except socket.gaierror:return []

def probe(name,scheme,local=False,path="/login",diagnostic=False):
    port=443 if scheme=="https" else 80
    args=["curl","--noproxy","*","-sS","--max-time","12","-o","/dev/null","-w","%{http_code}|%{ssl_verify_result}|%{redirect_url}"]
    if local:args+=["--resolve",f"{name}:{port}:127.0.0.1"]
    r=run(*args,f"{scheme}://{name}{path}",check=False)
    parts=r.stdout.split("|",2)
    if diagnostic:
        print(f"Probe {name}: curl_exit={r.returncode} HTTP={parts[0] if parts and parts[0].isdigit() else 'unknown'} tls_verify={parts[1] if len(parts)>1 and parts[1].isdigit() else 'unknown'}",flush=True)
    if len(parts)!=3:return 0,False,""
    return int(parts[0] or 0),r.returncode==0 and parts[1]=="0",parts[2]

def panel(name):
    r=run("curl","--noproxy","*","-sS","--max-time","10","-H",f"Host: {name}","-H","X-Forwarded-Proto: https","-o","/dev/null","-w","%{http_code}",UPSTREAM+"/login",check=False)
    return r.returncode==0 and r.stdout=="200"

def check():
    print("Read-only diagnostics; no credentials printed.")
    print("Nginx syntax:",run("nginx","-t",check=False).returncode==0)
    print("Nginx active:",run("systemctl","is-active","--quiet","nginx",check=False).returncode==0)
    for name in NAMES:
        print(name,"DNS:",",".join(addresses(name)) or "unresolved","panel /login:",panel(name))
        for local in (True,False):
            for scheme in ("http","https"):
                code,tls,redirect=probe(name,scheme,local)
                # Print only a known redirect destination; never arbitrary query strings.
                target="canonical" if redirect==f"https://{APEX}/login" else "present" if redirect else "none"
                print("loopback" if local else "server DNS",scheme,"HTTP",code,"transport verified",tls,"redirect",target)
        if name!=OLD:
            print("Certificate SAN inspection (loopback):")
        # No private key, request header or complete nginx config is printed.
        try:
            cert=subprocess.run(["openssl","s_client","-connect","127.0.0.1:443","-servername",name],input="",text=True,capture_output=True,timeout=12)
            x=subprocess.run(["openssl","x509","-noout","-subject","-issuer","-dates","-ext","subjectAltName"],input=cert.stdout,text=True,capture_output=True,timeout=12)
            if x.returncode==0:print(x.stdout.strip())
            else:print("certificate unavailable")
        except subprocess.TimeoutExpired:print("certificate inspection timed out")

def wait_https(name,expected,attempts=8):
    """Reload is asynchronous: require a real verified HTTPS response, not a sleep alone."""
    for attempt in range(attempts):
        result=probe(name,"https",True,diagnostic=True)
        if result[:len(expected)]==expected:return
        if attempt+1<attempts:time.sleep(1)
    # Inspect the live SNI certificate before rollback, printing only public metadata.
    try:
        s=subprocess.run(["openssl","s_client","-connect","127.0.0.1:443","-servername",name],input="",text=True,capture_output=True,timeout=12)
        x=subprocess.run(["openssl","x509","-noout","-subject","-issuer","-ext","subjectAltName"],input=s.stdout,text=True,capture_output=True,timeout=12)
        if x.returncode==0:print("Served certificate:",x.stdout.strip(),flush=True)
    except subprocess.SubprocessError:pass
    raise RuntimeError("Verified HTTPS response failed: "+name)

def reusable_certificate():
    """Only reuse the dedicated lineage, with both names, valid chain and matching key."""
    renewal=Path("/etc/letsencrypt/renewal/servicegaming-web.conf")
    if not CERT.exists() and not renewal.exists():return False
    if not renewal.is_file() or not all((CERT/name).is_file() for name in ("cert.pem","chain.pem","fullchain.pem","privkey.pem")):
        raise RuntimeError("Incomplete dedicated certificate lineage; inspect manually.")
    cert=str(CERT/"cert.pem");full=str(CERT/"fullchain.pem")
    def checked(*args):
        result=run("openssl",*args,check=False)
        if result.returncode:raise RuntimeError("Existing dedicated certificate failed validation; inspect manually.")
        return result.stdout.strip()
    checked("x509","-in",cert,"-noout","-checkend","0")
    for name in (APEX,WWW):
        checked("verify","-CAfile","/etc/ssl/certs/ca-certificates.crt","-untrusted",str(CERT/"chain.pem"),"-verify_hostname",name,cert)
    san=checked("x509","-in",cert,"-noout","-ext","subjectAltName")
    if set(re.findall(r"DNS:([^,\s]+)",san))!={APEX,WWW}:
        raise RuntimeError("Dedicated certificate SAN set differs; refusing reuse.")
    if checked("x509","-in",cert,"-noout","-fingerprint","-sha256")!=checked("x509","-in",full,"-noout","-fingerprint","-sha256"):
        raise RuntimeError("Dedicated fullchain leaf mismatch.")
    if checked("x509","-in",cert,"-noout","-pubkey")!=checked("pkey","-in",str(CERT/"privkey.pem"),"-pubout"):
        raise RuntimeError("Dedicated certificate/key mismatch.")
    print("Existing dedicated certificate validated for both names; reusing without ACME issuance.",flush=True)
    return True

def render(stage):
    acme=f"    location /.well-known/acme-challenge/ {{ root {ROOT}; }}\n"
    proxy=("    location / {\n"
           f"        proxy_pass {UPSTREAM};\n"
           "        proxy_http_version 1.1;\n"
           "        proxy_set_header Host $host;\n"
           "        proxy_set_header X-Forwarded-Proto https;\n"
           "        proxy_set_header X-Real-IP $remote_addr;\n"
           "        proxy_buffering off;\n"
           "        proxy_read_timeout 60s;\n"
           "    }\n")
    tls=(f"    ssl_certificate {CERT}/fullchain.pem;\n"
         f"    ssl_certificate_key {CERT}/privkey.pem;\n")
    # Exact public routes only; do not normalize login, API, Dock or write endpoints.
    slash_redirects="".join(f"    location = {path} {{ return 301 https://{APEX}{path}/$is_args$args; }}\n" for path in ("/plans","/guide","/features","/blog","/legal/about","/legal/contact","/legal/terms","/legal/privacy","/legal/refund","/legal/complaints"))
    redirect=slash_redirects+f"    location / {{ return 301 https://{APEX}$request_uri; }}\n"
    if stage=="challenge":
        return MARK+f"\nserver {{\n    listen 80;\n    server_name {APEX} {WWW};\n"+acme+"    location / { return 404; }\n}\n"
    if stage not in ("verify","final"):raise ValueError("invalid stage")
    http=f"server {{\n    listen 80;\n    server_name {APEX} {WWW};\n"+acme+redirect+"}\n"
    apex=f"server {{\n    listen 443 ssl;\n    server_name {APEX};\n"+tls+proxy+"}\n"
    www=f"server {{\n    listen 443 ssl;\n    server_name {WWW};\n"+tls+(proxy if stage=="verify" else redirect)+"}\n"
    return MARK+"\n"+http+apex+www

def owned():
    return (AVAILABLE.is_file() and not AVAILABLE.is_symlink() and
            AVAILABLE.read_text().startswith(MARK+"\n") and ENABLED.is_symlink() and
            ENABLED.resolve()==AVAILABLE)

def reload_nginx():
    run("nginx","-t")
    run("systemctl","reload","nginx")

def write(stage):
    with tempfile.NamedTemporaryFile(mode="w",dir=AVAILABLE.parent,prefix=".sg-",delete=False) as f:
        temp=Path(f.name)
        f.write(render(stage))
    try:
        os.chmod(temp,0o644)
        os.replace(temp,AVAILABLE)
    finally:
        temp.unlink(missing_ok=True)

def remove_owned():
    if not owned():raise RuntimeError("Migration files are not an owned pair; refusing removal.")
    ENABLED.unlink()
    try:reload_nginx()
    except Exception:
        ENABLED.symlink_to(AVAILABLE)
        reload_nginx()
        raise
    AVAILABLE.unlink()

def preflight():
    if Path("/etc/d-restream/role").read_text().strip()!="master":
        raise RuntimeError("Master only.")
    run("nginx","-t")
    run("systemctl","is-active","--quiet","nginx")
    if probe(OLD,"https",True)[:2]!=(200,True):raise RuntimeError("Old HTTPS login is not healthy locally.")
    if not all(panel(n) for n in NAMES):raise RuntimeError("Panel upstream did not accept all three Host values.")
    dns=[addresses(n) for n in NAMES]
    if not dns[0] or any(a!=dns[0] for a in dns[1:]):
        raise RuntimeError("DNS address sets differ or are unresolved; inspect A/AAAA first.")
    if any(":" in a for a in dns[0]):raise RuntimeError("IPv6 present: inspect IPv6 listener/routing separately; no automatic change.")
    if AVAILABLE.exists() or AVAILABLE.is_symlink() or ENABLED.exists() or ENABLED.is_symlink():
        raise RuntimeError("Migration vhost already exists; use check or inspect it; no overwrite.")
    # Inspect effective configuration without displaying it. Refuse explicit names in
    # any existing server_name directive; never overwrite another site's vhost.
    config=run("nginx","-T").stdout
    clean=re.sub(r"(?m)#.*$","",config)
    for directive in re.findall(r"\bserver_name\s+([^;{}]+);",clean):
        tokens=directive.split()
        if any(t.strip("'\"").lower().rstrip(".") in (APEX,WWW,".servicegaming.ir","*.servicegaming.ir") for t in tokens):
            raise RuntimeError("Existing Service Gaming vhost found; manual review required; no overwrite.")
    return reusable_certificate()

def apply():
    reuse=preflight()
    ROOT.mkdir(parents=True,exist_ok=True)
    created=False
    try:
        write("verify" if reuse else "challenge")
        ENABLED.symlink_to(AVAILABLE)
        created=True
        reload_nginx()
        if not reuse:
            run("certbot","certonly","--webroot","-w",str(ROOT),"--cert-name","servicegaming-web","-d",APEX,"-d",WWW,"--non-interactive","--agree-tos","--register-unsafely-without-email")
            if not reusable_certificate():raise RuntimeError("Issued certificate not found.")
            write("verify")
            reload_nginx()
        for name in NAMES:
            wait_https(name,(200,True))
        # Only after certificate validation and a healthy www login, enable redirect.
        write("final")
        reload_nginx()
        wait_https(WWW,(301,True,f"https://{APEX}/login"))
        for name in (OLD,APEX):
            wait_https(name,(200,True))
        print("Local web checks passed. Verify both roles from an independent network.")
        print("PUBLIC_PANEL_URL remains unchanged. Do not switch it until external acceptance.")
    except Exception:
        if created:
            remove_owned()
            print("New vhost rolled back; any issued certificate retained.",file=sys.stderr)
        elif AVAILABLE.is_file() and not AVAILABLE.is_symlink() and AVAILABLE.read_text().startswith(MARK+"\n"):
            AVAILABLE.unlink()
        raise

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("check","apply","rollback"))
    parser.add_argument("--confirm-web-only",action="store_true")
    args=parser.parse_args()
    if os.geteuid()!=0:parser.error("run as root on master")
    if args.action=="check":check();return
    if not args.confirm_web_only:parser.error("explicit --confirm-web-only required")
    if Path("/etc/d-restream/role").read_text().strip()!="master":parser.error("master only")
    with open("/run/lock/service-gaming-web.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.action=="apply":apply()
        else:
            remove_owned()
            print("New vhost removed; certificates, old host, panel and stream settings retained.")

if __name__=="__main__":
    try:main()
    except (RuntimeError, subprocess.SubprocessError, OSError, ValueError) as exc:
        # Never echo full config/command output or certificate private material.
        print("Web migration stopped:",str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__,file=sys.stderr)
        sys.exit(1)
