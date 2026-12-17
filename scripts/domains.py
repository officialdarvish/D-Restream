#!/usr/bin/env python3
"""SG Center: manage dedicated web aliases; never change node identity or canonical state."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

AVAILABLE = Path("/etc/nginx/sites-available")
ENABLED = Path("/etc/nginx/sites-enabled")
CERTS = Path("/etc/letsencrypt/live")
RENEWALS = Path("/etc/letsencrypt/renewal")
ACME = Path("/var/www/d-restream-acme")
LOCK = Path("/run/lock/service-gaming-web.lock")
PRIMARY = Path("/etc/d-restream/domain")
BACKUPS = Path("/var/backups/sg-domain-management")
NODE = Path("/etc/d-restream-node/node.json")
PREFIX = "sg-domain-"
MARK = "# Managed by SG Center domain manager"
# Read only the existing application domain state, not account/session/credential data.
INVENTORY = """
import json, os, sqlite3
from urllib.parse import quote
from domain_state import snapshot, public_origin, former_web_hosts
from branding import public_panel_url
with sqlite3.connect('file:'+quote(os.getenv('DATABASE_PATH','/data/panel.db'),safe='/')+'?mode=ro',uri=True) as db:
    revision,state=snapshot(db)
    rows=db.execute('SELECT domain, ingest_port FROM nodes WHERE domain IS NOT NULL').fetchall()
    print(json.dumps({'canonical':public_origin(db),'web':state['web'],'links':state['links'],
        'configured':public_panel_url(),'former':sorted(former_web_hosts(db)),
        'nodes':rows,'aliases':state['aliases'],
        'ingest':[os.getenv(k,'') for k in ('PUBLIC_INGEST_URL','LOCAL_INGEST_URL')]}))
"""

def name(value):
    value = value.strip().lower().rstrip(".")
    if len(value) > 230 or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", value):
        raise ValueError("Invalid DNS hostname (use ASCII/Punycode, no URL or wildcard).")
    return value

def run(*args, check=True, timeout=180, input=None):
    r = subprocess.run(args, text=True, capture_output=True, timeout=timeout, input=input)
    if check and r.returncode:
        # Never dump effective nginx config, environment or credentials.
        raise RuntimeError(f"{args[0]} failed (exit {r.returncode}); inspect its service logs.")
    return r

def dns(host):
    try:
        return sorted({a[4][0] for a in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)})
    except socket.gaierror:
        return []

def paths(host):
    filename = PREFIX + name(host) + ".conf"
    return AVAILABLE / filename, ENABLED / filename

def present(path):
    return path.exists() or path.is_symlink()

def render(host, target, state):
    host, target = name(host), name(target)
    if host == target or state not in ("active", "blocked", "challenge"):
        raise ValueError("Invalid alias state or target.")
    acme = f"    location /.well-known/acme-challenge/ {{ root {ACME}; }}\n"
    action = ("return 403;" if state == "blocked" else
              f"return 308 https://{target}$request_uri;" if state == "active" else "return 404;")
    location = f"    location / {{ {action} }}\n"
    config = f"{MARK}\n# target={target} state={state}\nserver {{\n    listen 80;\n    server_name {host};\n{acme}{location}}}\n"
    if state != "challenge":
        cert = CERTS / (PREFIX + host)
        config += (f"server {{\n    listen 443 ssl;\n    server_name {host};\n"
                   f"    ssl_certificate {cert}/fullchain.pem;\n"
                   f"    ssl_certificate_key {cert}/privkey.pem;\n{location}}}\n")
    return config

def record(host):
    a, e = paths(host)
    if not a.is_file() or a.is_symlink():
        raise RuntimeError("Not a dedicated SG Center alias.")
    content = a.read_text()
    m = re.match(re.escape(MARK) + r"\n# target=(\S+) state=(active|blocked|challenge)\n", content)
    if not m or content != render(host, *m.groups()):
        raise RuntimeError("Alias configuration differs from managed template; manual review required.")
    if present(e) and (not e.is_symlink() or e.resolve() != a):
        raise RuntimeError("Unmanaged enabled configuration; refusing overwrite.")
    return m[1], m[2], e.is_symlink()

def atomic(path, content):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=".sg-domain-", delete=False) as f:
        temp = Path(f.name)
        f.write(content)
    try:
        temp.chmod(0o644)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)

def nginx_config():
    r = run("nginx", "-T")
    if "conflicting server name" in r.stderr.lower():
        raise RuntimeError("Existing conflicting nginx server names; inspect manually.")
    return re.sub(r"(?m)#.*$", "", r.stdout)

def conflict(host):
    reject_conflicts(host, nginx_config())

def reject_conflicts(host, config):
    for directive in re.findall(r"\bserver_name\s+([^;{}]+);", config):
        for token in directive.split():
            t = token.strip("'\042").lower().rstrip(".")
            if (t == host or t.startswith("~") or
                t.startswith(".") and (host == t[1:] or host.endswith(t)) or
                t.startswith("*.") and host.endswith(t[1:]) or
                t.endswith(".*") and host.startswith(t[:-1])):
                raise RuntimeError("Existing nginx server_name may match this hostname; refusing overlap.")

def reload():
    r = run("nginx", "-t")
    if "conflicting server name" in r.stderr.lower():
        raise RuntimeError("Conflicting nginx server name.")
    run("systemctl", "reload", "nginx")

def probe(host, expected, target=None):
    for attempt in range(8):
        r = run("curl", "--noproxy", "*", "--silent", "--show-error", "--max-time", "8",
                "--resolve", f"{host}:443:127.0.0.1", "-o", "/dev/null",
                "-w", "%{http_code}|%{redirect_url}", f"https://{host}/login", check=False)
        if r.returncode == 0 and r.stdout == f"{expected}|{f'https://{target}/login' if expected == 308 else ''}":
            return
        if attempt < 7:
            time.sleep(1)
    raise RuntimeError(f"Local verified HTTPS check failed for {host}.")

def panel_read(source, *params):
    return json.loads(run("docker", "compose", "-p", "d-restream", "exec", "-T", "panel",
                          "python", "-B", "-c", source, *params).stdout)

def origin_host(raw):
    value = urlsplit(raw or "").hostname
    return name(value) if value and "." in value and ":" not in value and not re.fullmatch(r"[0-9.]+", value) else None

def dependencies(host, data, *, include_history=True):
    refs = []
    for key in ("canonical", "web", "links", "configured"):
        if origin_host(data[key]) == host:
            refs.append("panel " + key)
    if include_history and host in data.get("former", ()):
        refs.append("previous store origin (existing links)")
    if any(origin_host(value) == host for value in data["ingest"]):
        refs.append("master OBS/RTMP(S) ingest URL")
    if PRIMARY.is_file() and name(PRIMARY.read_text()) == host:
        refs.append("host identity (/etc/d-restream/domain)")
    if NODE.is_file():
        state = json.loads(NODE.read_text())
        if host in (name(state["domain"]), origin_host(state["endpoint"])):
            refs.append("local node identity or master endpoint")
    if any(name(row[0]) == host for row in data["nodes"]):
        refs.append("registered relay node")
    if any(host in (name(item["host"]), name(item["source"])) for item in data["aliases"].values()):
        refs.append("relay node alias")
    for alias in aliases():
        if record(alias)[0] == host:
            refs.append("dedicated alias " + alias)
    return refs

def inventory(role):
    protected = set()
    if PRIMARY.is_file():
        protected.add(name(PRIMARY.read_text()))
    canonical = None
    if role == "node":
        data = json.loads(NODE.read_text())
        protected.update((name(data["domain"]), name(urlsplit(data["endpoint"]).hostname)))
    else:
        data = panel_read(INVENTORY)
        canonical = name(urlsplit(data["canonical"]).hostname)
        for key in ("canonical", "web", "links", "configured"):
            protected.add(name(urlsplit(data[key]).hostname))
        protected.update(name(x) for x in data["former"])
        protected.update(name(x[0]) for x in data["nodes"])
        protected.update(name(x["host"]) for x in data["aliases"].values())
        protected.update(name(x["source"]) for x in data["aliases"].values())
    # Canonical historical bootstrap names remain guarded in the ordinary alias flow.
    protected.update(("servicegaming.ir", "www.servicegaming.ir"))
    for directory in (AVAILABLE, ENABLED):
        for p in directory.glob("d-restream-*.conf"):
            m = re.fullmatch(r"d-restream-(?:master|node)-(.+)\.conf", p.name)
            if m:
                protected.add(name(m[1]))
    return canonical, protected

def legacy_record(host):
    host = name(host)
    basename = f"d-restream-master-{host}.conf"
    a, e = AVAILABLE / basename, ENABLED / basename
    if not a.is_file() or a.is_symlink() or not e.is_symlink() or e.resolve() != a:
        raise RuntimeError("Not an active dedicated legacy master web vhost; shared or custom configurations require manual migration.")
    expected = f"""# Managed by D Restream
server {{
    listen 80;
    server_name {host};
    location /.well-known/acme-challenge/ {{ root /var/www/d-restream-acme; }}
    location / {{ return 301 https://{host}$request_uri; }}
}}
server {{
    listen 443 ssl;
    server_name {host};
    ssl_certificate /etc/letsencrypt/live/{host}/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/{host}/privkey.pem;
    location / {{
        proxy_pass http://127.0.0.1:18080;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_buffering off;
        proxy_read_timeout 60s;
    }}
}}
"""
    if a.read_text() != expected or (ENABLED / basename).readlink() not in (a, Path("..") / "sites-available" / basename):
        raise RuntimeError("Legacy configuration differs from the original installer template; refusing changes.")
    return a, e, expected

def legacy_plan(host, data):
    if host in ("servicegaming.ir", "www.servicegaming.ir"):
        raise RuntimeError("Cannot remove the main Service Gaming site via this command.")
    refs = dependencies(host, data, include_history=False)
    if refs:
        raise RuntimeError("Live dependencies remain: " + "; ".join(refs))
    a, e, expected = legacy_record(host)
    config = nginx_config()
    strip_comments = lambda content: re.sub(r"(?m)#.*$", "", content).strip()
    owned = strip_comments(expected)
    if config.count(owned) != 1:
        raise RuntimeError("Cannot identify one exact dedicated web vhost in effective nginx configuration.")
    leftover = config.replace(owned, "", 1)
    if re.search(r"(?i)(?<![a-z0-9.-])" + re.escape(host) + r"(?![a-z0-9.-])", leftover):
        raise RuntimeError("Other active nginx configuration still references the legacy domain.")
    reject_conflicts(host, leftover)
    return a, e, expected

def remove_legacy(host, *, confirmed=False, attest_clients=False):
    data = panel_read(INVENTORY)
    a, e, expected = legacy_plan(host, data)
    print(host, "removal check OK: only installer-owned web vhost; DNS and certificates retained.")
    if host in data.get("former", ()):
        print("This is an old web origin; retirement also stops its compatibility links and redirects.")
    if not confirmed:
        print("Read-only preview; apply requires --yes --confirm-clients-migrated.")
        return
    if not attest_clients:
        raise RuntimeError("Confirm that old OBS docks, Telegram/Mini App links and clients have been migrated.")
    canonical = origin_host(data["canonical"])
    probe(canonical, 200)
    BACKUPS.mkdir(mode=0o700, parents=True, exist_ok=True)
    if BACKUPS.is_symlink() or BACKUPS.stat().st_mode & 0o077:
        raise RuntimeError("Backup directory must be private and not a symlink.")
    saved = Path(tempfile.mkdtemp(prefix=host + ".", dir=BACKUPS))
    backup = saved / a.name
    link = e.readlink()
    for file, value in ((backup, expected), (saved / "symlink-target", str(link) + "\n")):
        with file.open("x") as f:
            file.chmod(0o600)
            f.write(value)
            f.flush()
            os.fsync(f.fileno())
    fd = os.open(saved, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    # Re-check online runtime state after backup, before removing only our files.
    legacy_plan(host, panel_read(INVENTORY))
    try:
        e.unlink()
        reload()
        probe(canonical, 200)
        a.unlink()
    except (Exception, KeyboardInterrupt):
        try:
            if not present(a):
                atomic(a, expected)
            if not present(e):
                e.symlink_to(link)
            reload()
            probe(canonical, 200)
        except Exception as exc:
            raise RuntimeError("Rollback could not be verified; recover config from " + str(saved)) from exc
        raise
    print("Removed legacy web vhost. Backup:", saved)

PRIMARY_PROPOSAL = """
import json, os, sqlite3, sys
from urllib.parse import quote
from domain_state import proposal
with sqlite3.connect('file:'+quote(os.getenv('DATABASE_PATH','/data/panel.db'),safe='/')+'?mode=ro',uri=True) as db:
    print(json.dumps(proposal(db,'https://'+sys.argv[1])))
"""

def primary_plan(host, json_only=False):
    p = panel_read(PRIMARY_PROPOSAL, host)
    if p["before"] == p["after"]:
        raise RuntimeError("Hostname is already the active web and links origin.")
    if json_only:
        print(json.dumps(p, sort_keys=True))
    else:
        print("Preview only:", p["before"]["web"], "->", p["after"]["web"])
        print("Existing endpoint, ingress certificates, relay identity and database are untouched.")
        print("Digest:", p["digest"])
        print("Use change-primary " + host + " --json for the operator verifier.")
        print("Apply and rollback through owner /admin/settings/domain with matching fresh readiness evidence.")

def details(role, host):
    print(host, "DNS A/AAAA:", ", ".join(dns(host)) or "unresolved")
    _, protected = inventory(role)
    print("Protected:", "yes" if host in protected else "no")
    if role == "master":
        refs = dependencies(host, panel_read(INVENTORY))
        print("Known references:", "; ".join(refs) if refs else "none")
        try:
            a, _, _ = legacy_record(host)
            print("Installer legacy vhost:", a.name)
        except RuntimeError as exc:
            print("Legacy vhost:", str(exc))
    print("Inspect served TLS with: sg domains ssl", host)
    print("External OBS docks, bookmarks and Telegram URLs cannot be inventoried here.")

def aliases():
    return sorted({name(p.name[len(PREFIX):-5]) for directory in (AVAILABLE, ENABLED)
                   for p in directory.glob(PREFIX + "*.conf")})

def require_dns(host, target):
    actual, expected = dns(host), dns(target)
    if not actual or actual != expected or any(":" in x for x in actual):
        raise RuntimeError("DNS must match canonical IPv4 addresses; IPv6 requires manual review.")

def certificate(host):
    cert = CERTS / (PREFIX + host)
    renewal = RENEWALS / (PREFIX + host + ".conf")
    if not present(cert) and not present(renewal):
        return False
    if not renewal.is_file() or not all((cert / f).is_file() for f in ("cert.pem", "chain.pem", "fullchain.pem", "privkey.pem")):
        raise RuntimeError("Incomplete dedicated certificate lineage; inspect manually.")
    leaf = str(cert / "cert.pem")
    san = run("openssl", "x509", "-in", leaf, "-noout", "-ext", "subjectAltName").stdout
    if set(re.findall(r"DNS:([^,\s]+)", san)) != {host}:
        raise RuntimeError("Dedicated certificate SAN mismatch.")
    run("openssl", "verify", "-CAfile", "/etc/ssl/certs/ca-certificates.crt", "-untrusted",
        str(cert / "chain.pem"), "-verify_hostname", host, leaf)
    if run("openssl", "x509", "-in", leaf, "-noout", "-fingerprint", "-sha256").stdout != run(
        "openssl", "x509", "-in", str(cert / "fullchain.pem"), "-noout", "-fingerprint", "-sha256").stdout:
        raise RuntimeError("Certificate fullchain mismatch.")
    if run("openssl", "x509", "-in", leaf, "-noout", "-pubkey").stdout != run(
        "openssl", "pkey", "-in", str(cert / "privkey.pem"), "-pubout").stdout:
        raise RuntimeError("Certificate key mismatch.")
    return True

def transaction(host, operation):
    """Snapshot only owned files. Restore and reload on failure; never delete certificates."""
    a, e = paths(host)
    old = a.read_text() if present(a) else None
    linked = e.is_symlink()
    try:
        operation(a, e)
    except (Exception, KeyboardInterrupt):
        try:
            if old is None:
                a.unlink(missing_ok=True)
            else:
                atomic(a, old)
            if linked and not e.is_symlink():
                e.symlink_to(a)
            elif not linked and e.is_symlink():
                e.unlink()
            reload()
        except Exception as exc:
            raise RuntimeError("Rollback could not be verified; inspect nginx immediately.") from exc
        raise

def add(host, target, state="active"):
    a, e = paths(host)
    if present(a) or present(e):
        raise RuntimeError("Alias already exists or path is occupied.")
    conflict(host)
    require_dns(host, target)
    probe(target, 200)
    reuse = certificate(host)
    def operation(a, e):
        ACME.mkdir(parents=True, exist_ok=True)
        atomic(a, render(host, target, state if reuse else "challenge"))
        e.symlink_to(a)
        reload()
        if not reuse:
            run("certbot", "certonly", "--webroot", "-w", str(ACME), "--cert-name", PREFIX+host,
                "-d", host, "--non-interactive", "--agree-tos", "--register-unsafely-without-email",
                "--deploy-hook", "nginx -t && systemctl reload nginx")
            if not certificate(host):
                raise RuntimeError("Issued certificate not found.")
            atomic(a, render(host, target, state))
            reload()
        probe(host, 403 if state == "blocked" else 308, target)
    transaction(host, operation)

def change(host, target, state):
    _, _, linked = record(host)
    if not linked:
        conflict(host)
    if not certificate(host):
        raise RuntimeError("Dedicated certificate not found.")
    def operation(a, e):
        atomic(a, render(host, target, state))
        if not linked:
            e.symlink_to(a)
        reload()
        probe(host, 403 if state == "blocked" else 308, target)
    transaction(host, operation)

def remove(host):
    record(host)
    def operation(a, e):
        e.unlink(missing_ok=True)
        reload()
        a.unlink()
    transaction(host, operation)

def edit(host, replacement, target):
    _, state, linked = record(host)
    if state == "challenge" or not linked:
        raise RuntimeError("Synchronize the existing alias before rename.")
    add(replacement, target, state)
    try:
        remove(host)
    except Exception:
        remove(replacement)
        raise

def ssl_status(host, port=443):
    r = run("openssl", "s_client", "-connect", f"{host}:{port}", "-servername", host,
            "-verify_hostname", host, "-verify_return_error", input="", check=False, timeout=15)
    if r.returncode:
        raise RuntimeError("TLS verification failed.")
    x = run("openssl", "x509", "-noout", "-subject", "-issuer", "-dates", "-ext", "subjectAltName",
            input=r.stdout, timeout=15)
    print(x.stdout.strip())

def main(role, argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action")
    for action in ("list", "sync"):
        p = sub.add_parser(action)
        if action == "sync":
            p.add_argument("--yes", action="store_true", help="repair owned missing links / update redirect targets")
    for action in ("add", "edit", "remove", "block", "unblock", "dns", "ssl", "renew"):
        p = sub.add_parser(action)
        p.add_argument("domain", type=name)
        if action == "edit":
            p.add_argument("replacement", type=name)
        if action == "ssl":
            p.add_argument("--port", type=int, default=443)
        if action not in ("dns", "ssl"):
            p.add_argument("--yes", action="store_true")
    sub.add_parser("details").add_argument("domain", type=name)
    retire = sub.add_parser("remove-legacy")
    retire.add_argument("domain", type=name)
    retire.add_argument("--yes", action="store_true")
    retire.add_argument("--confirm-clients-migrated", action="store_true")
    primary = sub.add_parser("change-primary")
    primary.add_argument("domain", type=name)
    primary.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not args.action:
        return menu(role)
    if args.action == "details":
        details(role, args.domain)
        return 0
    if args.action in ("remove-legacy", "change-primary"):
        if role != "master":
            raise RuntimeError("This operation is master-only.")
        if args.action == "remove-legacy":
            remove_legacy(args.domain, confirmed=args.yes, attest_clients=args.confirm_clients_migrated)
        else:
            primary_plan(args.domain, json_only=args.json)
        return 0
    if args.action == "dns":
        addresses = dns(args.domain)
        print(args.domain, "DNS A/AAAA:", ", ".join(addresses) or "unresolved")
        return 0 if addresses else 1
    if args.action == "ssl":
        if not 1 <= args.port <= 65535:
            raise ValueError("Invalid port.")
        ssl_status(args.domain, args.port)
        return 0
    canonical, protected = inventory(role)
    if args.action == "list":
        for host in sorted(protected):
            print(host, "PROTECTED", "(canonical)" if host == canonical else "(existing web/node)")
        if role == "master":
            for host in aliases():
                try:
                    target, state, linked = record(host)
                    print(host, state, "enabled" if linked else "missing link", "->", target,
                          "PROTECTED" if host in protected else "")
                except RuntimeError as exc:
                    print(host, "DRIFT:", exc)
        return 0
    if role != "master":
        raise RuntimeError("Web alias management is master-only. Use existing node domain-change flow on a node.")
    if not args.yes and args.action != "sync":
        raise RuntimeError("Explicit --yes required; review list and DNS first.")
    if args.action == "sync":
        failed = False
        for host in aliases():
            try:
                target, state, linked = record(host)
                if host in protected or state == "challenge":
                    raise RuntimeError("Protected or incomplete alias; manual review required.")
                if not linked or target != canonical:
                    if not args.yes:
                        raise RuntimeError("Drift: run sync --yes to reconcile.")
                    require_dns(host, canonical)
                    probe(canonical, 200)
                    change(host, canonical, state)
                else:
                    require_dns(host, canonical)
                    probe(host, 403 if state == "blocked" else 308, target)
                print(host, "OK")
            except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
                print(host, "FAIL:", type(exc).__name__, str(exc) if isinstance(exc, RuntimeError) else "")
                failed = True
        return int(failed)
    host = args.domain
    if host in protected or getattr(args, "replacement", None) in protected:
        raise RuntimeError("Protected existing web/node hostname. Use the existing migration or node flow.")
    if args.action == "add":
        add(host, canonical)
    elif args.action == "edit":
        edit(host, args.replacement, canonical)
    elif args.action == "remove":
        remove(host)
    elif args.action in ("block", "unblock"):
        if args.action == "unblock":
            require_dns(host, canonical)
            probe(canonical, 200)
        change(host, canonical, "blocked" if args.action == "block" else "active")
    elif args.action == "renew":
        target, state, linked = record(host)
        if not linked or state == "challenge":
            raise RuntimeError("Incomplete alias; synchronize first.")
        require_dns(host, canonical)
        run("certbot", "renew", "--cert-name", PREFIX+host, "--non-interactive")
        if not certificate(host):
            raise RuntimeError("Dedicated certificate not found.")
        reload()
        probe(host, 403 if state == "blocked" else 308, target)
    print(args.action, host, "OK")
    return 0

def menu(role):
    choices = {"1":"list","2":"add","3":"edit","4":"remove","5":"block","6":"unblock",
               "7":"dns","8":"ssl","9":"renew","10":"sync","11":"details","12":"remove-legacy","13":"change-primary"}
    if role == "node":
        choices = {k:v for k,v in choices.items() if v in ("list", "dns", "ssl", "details")}
    while True:
        print("\nSG CENTER / DOMAINS", role)
        if role == "node":
            print("1) List registered domains\n7) DNS check\n8) SSL check\n11) Domain details\n0) Back")
            print("Use Change domain in the node's main menu for its ingest domain.")
        else:
            print("1) List registered domains\n2) Add web alias\n3) Rename web alias\n4) Remove web alias\n"
              "5) Block web alias\n6) Unblock web alias\n7) DNS check\n8) SSL check\n"
              "9) Renew dedicated SSL\n10) Synchronize aliases\n11) Domain details\n"
              "12) Remove legacy domain\n13) Change primary domain (preview)\n0) Back")
        try:
            choice = input("Select: ").strip()
            if choice == "0":
                return 0
            if choice not in choices:
                print("Invalid selection")
                continue
            action = choices[choice]
            argv = [action]
            if action not in ("list", "sync"):
                argv.append(name(input("Domain: ")))
            if action == "edit":
                argv.append(name(input("New domain: ")))
            if action == "ssl":
                port = input("TLS port [443]: ").strip()
                if port:
                    argv.extend(["--port", port])
            if action == "remove-legacy":
                main(role, argv)
                if input("Type the domain to confirm its clients have migrated and remove it: ") == argv[1]:
                    main(role, argv + ["--yes", "--confirm-clients-migrated"])
                continue
            if action not in ("list", "dns", "ssl", "details", "change-primary"):
                if input("Type YES to apply (anything else cancels; sync checks only): ") == "YES":
                    argv.append("--yes")
                elif action != "sync":
                    continue
            main(role, argv)
        except SystemExit:
            continue
        except (EOFError, KeyboardInterrupt):
            return 0
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            print("Domain operation stopped:", str(exc) if isinstance(exc, (RuntimeError, ValueError)) else type(exc).__name__)

if __name__ == "__main__":
    try:
        if os.geteuid() != 0:
            raise RuntimeError("Run as root.")
        role = sys.argv[1]
        if role not in ("master", "node"):
            raise ValueError("Invalid role.")
        with LOCK.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            sys.exit(main(role, sys.argv[2:]))
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        print("Domain operation stopped:", str(exc) if isinstance(exc, (RuntimeError, ValueError)) else type(exc).__name__, file=sys.stderr)
        sys.exit(1)
