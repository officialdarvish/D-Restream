"""Owner-only, read-only migration review. No DNS probes, writes or secret access."""
import os
from urllib.parse import urlsplit
from flask import abort, g, render_template, request, make_response
from branding import public_panel_url, validate_origin
from cluster import domain_ok

def candidate_host(value):
    value=value.strip().lower()
    if not domain_ok(value):
        raise ValueError("Invalid domain")
    return value

def node_url(host, port):
    if not domain_ok(host) or not isinstance(port,int) or not 1<=port<=65535:
        return None
    return f"rtmps://{host}:{port}/live"

def safe_legacy_ingest(value):
    # Do not expose credentials, unexpected paths, queries, or private hosts.
    try:
        p=urlsplit(value)
        if p.scheme not in ("rtmp","rtmps") or p.username or p.password or p.query or p.fragment or p.path.rstrip("/")!="/live" or not domain_ok(p.hostname):
            return None
        port=p.port
        return f"{p.scheme}://{p.hostname}"+(f":{port}" if port else "")+"/live"
    except (ValueError,TypeError):
        return None

def install_domain_review(app, connect):
    @app.route("/admin/settings/domain", methods=["GET","POST"])
    def domain_review():
        if not g.user or g.user["role"]!="owner":
            abort(403)
        with connect() as db:
            legacy=db.execute("SELECT value FROM tg_settings WHERE key='site'").fetchone()
            rows=db.execute("SELECT id,name,domain,ingest_port FROM nodes WHERE domain IS NOT NULL ORDER BY id").fetchall()
        current_web=public_panel_url(legacy[0] if legacy else "")
        # Public routes still use their original fixed origin in this milestone.
        from public_site import SITE_ORIGIN
        nodes=[dict(id=r["id"],name=r["name"],domain=r["domain"],port=r["ingest_port"],url=node_url(r["domain"],r["ingest_port"])) for r in rows]
        legacy_url=safe_legacy_ingest(os.getenv("PUBLIC_INGEST_URL",""))
        mode="web"
        proposed_web=current_web
        proposed_nodes={}
        error=False
        if request.method=="POST":
            try:
                mode=request.form.get("mode","web")
                if mode not in ("web","both"):raise ValueError()
                proposed_web=validate_origin(request.form.get("web","").lower())
                candidate_host(urlsplit(proposed_web).hostname)
                if mode=="both":
                    for node in nodes:
                        raw=request.form.get("node_"+str(node["id"]),"")
                        host=candidate_host(raw)
                        url=node_url(host,node["port"])
                        if not url:raise ValueError()
                        proposed_nodes[node["id"]]=url
                    if len({urlsplit(v).hostname for v in proposed_nodes.values()})!=len(proposed_nodes):
                        raise ValueError()
            except (ValueError,TypeError):
                error=True
                proposed_web=current_web
                proposed_nodes={}
        response=make_response(render_template("domain_review.html",page="domain_review",current_web=current_web,site_origin=SITE_ORIGIN,nodes=nodes,legacy_url=legacy_url,mode=mode,proposed_web=proposed_web,proposed_nodes=proposed_nodes,preview=request.method=="POST" and not error,error=error),400 if error else 200)
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Robots-Tag"]="noindex, nofollow"
        return response
