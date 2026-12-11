"""Owner-only, gated migration review. No DNS probes, writes or secret access."""
import os,json
from datetime import datetime,timezone
from urllib.parse import urlsplit
from flask import abort, g, render_template, request, make_response, redirect, url_for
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

from domain_state import snapshot,proposal,readiness,apply,effective_node

def install_domain_review(app, connect):
    @app.route("/admin/settings/domain", methods=["GET","POST"])
    def domain_review():
        if not g.user or g.user["role"]!="owner":abort(403)
        mode="web"
        error=False
        p=None
        status=200
        action=request.form.get("action","preview")
        with connect() as db:
            if request.method=="POST":db.execute("BEGIN IMMEDIATE")
            revision,state=snapshot(db)
            rows=db.execute("SELECT id,name,domain,ingest_port FROM nodes WHERE domain IS NOT NULL ORDER BY id").fetchall()
            nodes=[dict(id=r["id"],name=r["name"],domain=r["domain"],port=r["ingest_port"],effective=effective_node(db,r["id"],r["domain"],r["ingest_port"])) for r in rows]
            for n in nodes:n["url"]=node_url(n["effective"],n["port"])
            if request.method=="POST":
                try:
                    mode=request.form.get("mode","web")
                    if mode not in ("web","both","rollback") or action not in ("preview","apply"):raise ValueError()
                    web=state["web"] if mode=="rollback" else validate_origin(request.form.get("web","").lower())
                    candidate_host(urlsplit(web).hostname)
                    changes={str(n["id"]):candidate_host(request.form.get("node_"+str(n["id"]),"")) for n in nodes} if mode=="both" else None
                    p=proposal(db,web,changes,rollback=mode=="rollback")
                    if action=="apply":
                        if request.form.get("confirm")!="yes":raise PermissionError()
                        apply(db,p,g.user["id"],request.form.get("digest",""))
                        return redirect(url_for("domain_review"),303)
                except PermissionError:error=True;status=409
                except (ValueError,TypeError):error=True;status=400
            history=[dict(revision=h["revision"],actor=h["actor"],kind=h["kind"],stamp=datetime.fromtimestamp(h["created"],timezone.utc).isoformat(timespec="seconds"),before=json.loads(h["before_state"]),after=json.loads(h["after_state"])) for h in db.execute("SELECT revision,actor,created,kind,before_state,after_state FROM domain_history ORDER BY revision DESC LIMIT 20")]
        proposed_web=p["after"]["web"] if p else state["web"]
        proposed_nodes={n["id"]:node_url(p["after"]["aliases"].get(str(n["id"]),{}).get("host",n["domain"]),n["port"]) for n in nodes} if p else {}
        ready=bool(p and not error and p["before"]!=p["after"] and readiness(p))
        response=make_response(render_template("domain_review.html",page="domain_review",current_web=state["links"],site_origin=state["web"],nodes=nodes,legacy_url=safe_legacy_ingest(os.getenv("PUBLIC_INGEST_URL","")),mode=mode,proposed_web=proposed_web,proposed_nodes=proposed_nodes,preview=p is not None,error=error,ready=ready,proposal=p,revision=revision,history=history),status)
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Robots-Tag"]="noindex, nofollow"
        return response
