"""Single-process relay supervisor and authenticated administration panel."""
import base64
import hmac
import json
import mimetypes
import os
import re
import sqlite3
import subprocess
import threading
import time
import tempfile
import uuid
from pathlib import Path
import urllib.request
from urllib.parse import urlsplit, quote

from cryptography.fernet import Fernet
from flask import Flask, abort, redirect, render_template, request, Response, url_for, jsonify, send_from_directory
from waitress import serve
from contextlib import contextmanager
from relay_engine import Relay as SharedRelay, ERROR_LABELS, kick_server
from diagnostics import LOCAL as DIAGNOSTICS, run as diagnostics_run
from traffic_stats import admin_input, admin_output
from portal import init_portal, install_portal
from public_site import install_site, is_public_indexable
from site_content import init_content
from platform_chat import init_chat, install_chat
from cluster import init_cluster, install_cluster, aparat_target, AparatTargetError
from billing import init_billing, install_billing
from telegram_payments import init_telegram, install_telegram
from miniapp import install_miniapp
from flask import g

# Slim images may lack /etc/mime.types. Register the formats we actually ship.
# Werkzeug uses this registry when serving Flask's public static assets.
mimetypes.add_type("image/webp", ".webp", strict=True)
mimetypes.add_type("font/woff2", ".woff2", strict=True)
from branding import BRAND_NAME, public_panel_url
app = Flask(__name__)
app.jinja_env.globals['brand_name'] = BRAND_NAME
# Fail fast for an explicitly invalid deployment setting.
public_panel_url()
app.jinja_env.globals['project_version'] = Path(__file__).with_name('VERSION').read_text(encoding='ascii').strip()
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
PASSWORD = os.environ["PANEL_PASSWORD"]
CSRF = os.environ["CSRF_SECRET"]
READER = os.environ["READER_PASSWORD"]
PUBLISH_PASSWORD = os.environ["PUBLISH_PASSWORD"]
PUBLIC_INGEST_URL = os.getenv("PUBLIC_INGEST_URL", "")
LOCAL_INGEST_URL = os.getenv("LOCAL_INGEST_URL", "rtmp://127.0.0.1:11935/live")
PLATFORMS = {"youtube": "YouTube", "kick": "Kick", "twitch": "Twitch", "aparat": "Aparat", "telelive": "TeleLive", "facebook": "Facebook Live", "custom": "Custom RTMP / RTMPS"}
BOX = Fernet(os.environ["ENCRYPTION_KEY"].encode())
DB = os.getenv("DATABASE_PATH", "/data/panel.db")
app.config["PUBLIC_CONTENT_DB"]=str(Path(DB).with_name("site-content.db"))
LOCK = threading.RLock()
jobs = {}
retry = {}
relay_errors = {}
online = None
MAX_DESTINATIONS = 20
app.config["ADMIN_MAX_DESTINATIONS"] = MAX_DESTINATIONS
preview = None
preview_retry = 0.0
input_kbps = None
previous_sample = None

@contextmanager
def connect():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=5000")
    try:
        with db:
            yield db
    finally:
        db.close()

def remove_retired_audience(db):
    """One-way, idempotent retirement; never touch streaming destination credentials."""
    previous=db.execute("PRAGMA secure_delete").fetchone()[0]
    db.execute("PRAGMA secure_delete=ON")
    try:
        # Child tables first for databases with foreign_keys=ON.
        for table in ("audience_dock_messages","audience_shared_docks","audience_docks",
                      "audience_overlays","audience_dock_attempts","audience_credentials",
                      "audience_shared_kick","audience_channels"):
            db.execute("DROP TABLE IF EXISTS "+table)
        db.execute("""DELETE FROM operational_events
                      WHERE CASE WHEN json_valid(payload) THEN json_extract(payload,'$.kind') END
                            ='audience_verification_failed'""")
    finally:
        db.execute("PRAGMA secure_delete="+str(int(previous)))

def init_db():
    with connect() as db:
        db.execute('PRAGMA journal_mode=WAL')
        init_portal(db, PASSWORD)
        init_billing(db)
        init_cluster(db)
        init_telegram(db)
        from domain_state import init_domain_state
        init_domain_state(db)
        remove_retired_audience(db)
        init_chat(db)
        db.execute("CREATE TABLE IF NOT EXISTS destinations (id INTEGER PRIMARY KEY, name TEXT NOT NULL, target BLOB NOT NULL, enabled INTEGER NOT NULL DEFAULT 0)")
        columns = {r["name"] for r in db.execute("PRAGMA table_info(destinations)")}
        if "platform" not in columns:
            db.execute("ALTER TABLE destinations ADD COLUMN platform TEXT NOT NULL DEFAULT 'custom'")
        db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    with connect() as db:
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    try:init_content(app.config['PUBLIC_CONTENT_DB'])
    except sqlite3.Error:app.logger.error("Public content store initialization failed; existing panel remains available")

def target_url(server, key, platform=None):
    if platform=="aparat":return aparat_target(server,key)
    server, key = server.strip(), key.strip()
    if not server or not key or len(server) + len(key) > 1024:
        raise ValueError("آدرس یا کلید نامعتبر است.")
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in server + key):
        raise ValueError("آدرس نباید فاصله یا نویسه کنترلی داشته باشد.")
    if platform == "kick":
        server = kick_server(server)
        if not re.fullmatch(r"[A-Za-z0-9_=-]+",key):
            raise ValueError("Invalid Kick stream key")
    p = urlsplit(server)
    if p.scheme not in ("rtmp", "rtmps") or not p.hostname or p.username or p.password or p.query or p.fragment:
        raise ValueError("آدرس سرور باید RTMP یا RTMPS و بدون اطلاعات ورود باشد.")
    if key.startswith("/") or "#" in key:
        raise ValueError("کلید استریم نامعتبر است.")
    if p.port is not None and not 1 <= p.port <= 65535:
        raise ValueError("پورت نامعتبر است.")
    return server.rstrip("/") + "/" + key

def input_sample():
    try:
        req = urllib.request.Request("http://media:9997/v3/paths/list")
        auth = base64.b64encode(("reader:" + READER).encode()).decode()
        req.add_header("Authorization", "Basic " + auth)
        with urllib.request.urlopen(req, timeout=2) as res:
            data = json.load(res)
        return next((x for x in data.get("items", []) if x.get("name") == "live/input"), {})
    except (OSError, ValueError):
        return None

class Relay(SharedRelay):
    def __init__(self, target=None, hls_dir=None, platform=None):
        source = "rtsp://reader:" + quote(READER, safe="") + "@media:8554/live/input"
        super().__init__(source, target=target, hls_dir=hls_dir, platform=platform)


class Preview:
    def __init__(self):
        self.generation = uuid.uuid4().hex
        self.temp = tempfile.TemporaryDirectory(prefix="drestream-")
        self.directory = Path(self.temp.name)
        try:
            self.relay = Relay(hls_dir=self.directory)
        except Exception:
            self.temp.cleanup()
            raise

    def stop(self):
        self.relay.stop()
        self.temp.cleanup()

    def ready(self):
        return (self.directory / "index.m3u8").is_file() and self.relay.proc.poll() is None

def measure_input(sample, now):
    global previous_sample, input_kbps
    count = sample.get("inboundBytes", sample.get("bytesReceived")) if sample else None
    if not sample or not sample.get("ready") or not isinstance(count, int):
        previous_sample, input_kbps = None, None
        return
    identity = (sample.get("readyTime"), str(sample.get("source")))
    if previous_sample is not None:
        old_identity, old_count, old_time = previous_sample
        if identity == old_identity and count >= old_count and now > old_time:
            input_kbps = round((count - old_count) * 8 / (now - old_time) / 1000)
        else:
            input_kbps = None
    previous_sample = identity, count, now

def supervise():
    global online, preview, preview_retry
    media_failed=False
    cycle_failed=False
    while True:
        try:
            sample = input_sample()
            live = None if sample is None else sample.get('ready') is True
            if sample is None and not media_failed:DIAGNOSTICS.add('media_failed',reason='unavailable')
            elif sample is not None and media_failed:DIAGNOSTICS.add('media_recovered')
            media_failed=sample is None
            with LOCK, connect() as db:
                online = live
                now = time.monotonic()
                measure_input(sample, now)
                wall_now=int(time.time())
                admin_input(db,sample,wall_now)
                if preview is not None:
                    relay = preview.relay
                    if live is not True or relay.proc.poll() is not None or now - (relay.last or relay.started) > 30:
                        if live is True:DIAGNOSTICS.add("preview_failed",**relay.failure_report(now))
                        preview.stop()
                        preview = None
                        preview_retry = now + 5
                if live is True and preview is None and now >= preview_retry:
                    try:
                        preview = Preview()
                    except Exception:
                        DIAGNOSTICS.add("preview_failed",reason="start")
                        preview_retry = now + 10
                enabled = {r["id"]: r for r in db.execute("SELECT * FROM destinations WHERE enabled=1")}
                for i, job in list(jobs.items()):
                    admin_output(db,job,wall_now)
                    if job.output_health(now)["state"]=="sending" and relay_errors.pop(i,None):
                        DIAGNOSTICS.add("relay_recovered",destination=i,platform=enabled[i]["platform"] if i in enabled else None)
                    stalled = job.stalled(now)
                    if i not in enabled or live is not True or job.proc.poll() is not None or stalled:
                        failed = i in enabled and live is True
                        if failed:
                            diagnostic=job.failure_report(now)
                            relay_errors[i] = diagnostic["reason"]
                            DIAGNOSTICS.add("relay_failed",destination=i,platform=enabled[i]["platform"],**diagnostic)
                            app.logger.warning("Relay destination %s: %s", i, json.dumps(diagnostic,sort_keys=True))
                        else:
                            relay_errors.pop(i, None)
                        job.stop()
                        admin_output(db,job,int(time.time()))
                        del jobs[i]
                        retry[i] = now + 5
                if live is True:
                    for i, row in enabled.items():
                        if i not in jobs and now >= retry.get(i, 0):
                            try:
                                jobs[i] = Relay(BOX.decrypt(row["target"]).decode(), platform=row["platform"])
                            except Exception:
                                relay_errors[i] = "start"
                                DIAGNOSTICS.add("relay_start_failed",destination=i,platform=row["platform"],reason="start")
                                app.logger.warning("Relay destination %s: start", i)
                                retry[i] = now + 15
            if cycle_failed:DIAGNOSTICS.add("supervisor_recovered")
            cycle_failed=False
        except Exception:
            if not cycle_failed:DIAGNOSTICS.add("supervisor_failed",reason="unknown")
            cycle_failed=True
            # Do not log command arguments, keys, or decrypted targets.
            app.logger.warning("Relay supervision failed; retrying.")
        time.sleep(3)

@app.before_request
def request_timer():
    g.request_start=time.monotonic()

install_portal(app, connect, BOX, PASSWORD, CSRF)
install_site(app, connect)
from domain_review import install_domain_review
install_domain_review(app, connect)
install_chat(app, connect, BOX)
install_cluster(app, connect, BOX)
install_billing(app, connect)
install_telegram(app, connect, BOX)
install_miniapp(app, connect, BOX)
from error_notices import install_errors, form_failure
install_errors(app)

@app.before_request
def compressed_static():
    # Only public build-time text assets, never private HTML, API or preview.
    # Byte-range requests use the original file.
    if request.endpoint=="static" and request.method in ("GET","HEAD"):
        filename=(request.view_args or {}).get("filename","")
        if (filename.endswith((".css",".js",".svg")) and not request.headers.get("Range")
                and request.accept_encodings["gzip"]>0
                and request.accept_encodings["gzip"]>=request.accept_encodings["identity"]):
            from werkzeug.utils import safe_join
            root=app.static_folder
            compressed=safe_join(root,filename+".gz")
            if compressed and Path(compressed).is_file():
                response=send_from_directory(root,filename+".gz",
                    mimetype=mimetypes.guess_type(filename)[0] or "application/octet-stream",conditional=True)
                response.headers["Content-Encoding"]="gzip"
                return response

@app.after_request
def headers(response):
    if response.status_code>=500:DIAGNOSTICS.add("http_error",status=response.status_code)
    # Never cache HTML, authenticated API or private media. Static assets contain no user data.
    if request.endpoint=="static" and response.status_code in (200,304):
        response.headers["Cache-Control"]="public, max-age=86400" if not request.args.get("v") else "public, max-age=604800"
    else:response.headers["Cache-Control"]="no-store"
    if request.endpoint=="static" and (request.view_args or {}).get("filename","").endswith((".css",".js",".svg")):
        response.vary.add("Accept-Encoding")
    response.headers["Server-Timing"]="app;dur=%.1f"%((time.monotonic()-getattr(g,"request_start",time.monotonic()))*1000)
    if request.endpoint!="static" and not is_public_indexable(response):
        response.headers["X-Robots-Tag"]="noindex, nofollow"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; media-src 'self' blob:; worker-src 'self' blob:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    if request.endpoint == "miniapp_shell" and response.status_code == 200:
        response.headers["Content-Security-Policy"] = ("default-src 'none'; style-src 'self'; "
            "script-src 'self' https://telegram.org/js/telegram-web-app.js; img-src 'self'; "
            "font-src 'self'; connect-src 'self'; frame-ancestors https://web.telegram.org; "
            "form-action 'none'; base-uri 'none'")
    return response

@app.get("/api/status")
def api_status():
    with LOCK, connect() as db:
        destinations = {}
        for r in db.execute("SELECT id,enabled,platform FROM destinations"):
            job = jobs.get(r["id"])
            health = job.output_health() if job and online is True and r["enabled"] else None
            stats = {"fps": health["fps"], "kbps": health["kbps"]} if health else {"fps": None, "kbps": None}
            status = "خاموش" if not r["enabled"] else ("انتظار ورودی" if online is not True else "در انتظار اتصال")
            if health:
                status = {"sending":"ارسال فعال","connecting":"در حال اتصال","retrying":"در حال تلاش مجدد"}[health["state"]]
            error = relay_errors.get(r["id"]) if r["enabled"] and online is True and not (health and health["state"]=="sending") else None
            if error:
                status = "در حال تلاش مجدد"
            profile="copy"
            destinations[str(r["id"])] = dict(stats, status=status, error=error, error_label=ERROR_LABELS.get(error),profile=profile)
        fps = preview.relay.stats()["fps"] if preview and online else None
        return jsonify(online=online, fps=fps, kbps=input_kbps,
                       preview=url_for("preview_file", generation=preview.generation, name="index.m3u8") if preview and preview.ready() else None,
                       destinations=destinations)

@app.get("/preview/<generation>/<name>")
def preview_file(generation, name):
    if not re.fullmatch(r"index\.m3u8|seg[0-9]{9,}\.ts", name):
        abort(404)
    with LOCK:
        if preview is None or preview.generation != generation or online is not True:
            abort(404)
        return send_from_directory(preview.directory, name,
                                   mimetype="application/vnd.apple.mpegurl" if name.endswith(".m3u8") else "video/mp2t")

@app.get("/manage")
@app.get("/manage/<page>")
def index(page="stream"):
    if page not in ("stream","destinations"):
        abort(404)
    with LOCK, connect() as db:
        rows = []
        for r in db.execute("SELECT id,name,enabled,platform FROM destinations ORDER BY id"):
            job = jobs.get(r["id"])
            status = "خاموش" if not r["enabled"] else ("انتظار ورودی" if online is not True else "در انتظار اتصال")
            if job and job.proc.poll() is None:
                status = "ارسال فعال" if job.last and time.monotonic() - job.last < 20 else "در حال اتصال"
            if r["enabled"] and online is True and relay_errors.get(r["id"]) and not (job and job.last and time.monotonic() - job.last < 20):
                status = "در حال تلاش مجدد"
            rows.append(dict(r, status=status))
        return render_template("index.html", page=page, rows=rows, online=online, csrf=g.csrf,
                               limit=MAX_DESTINATIONS, error=request.args.get("error", ""),
                               platforms=PLATFORMS, public_ingest=bool(PUBLIC_INGEST_URL),
                               ingest_url=PUBLIC_INGEST_URL or LOCAL_INGEST_URL,
                               ingest_key="input?user=publisher&pass=" + quote(PUBLISH_PASSWORD, safe=""))

@app.post("/destinations")
def add():
    platform = request.form.get("platform", "custom")
    if platform not in PLATFORMS:
        abort(400)
    name = PLATFORMS[platform]
    try:
        url = target_url(request.form.get("server", ""), request.form.get("key", ""), platform)
    except AparatTargetError as exc:abort(400,description=str(exc))
    except ValueError:abort(400,description="destination_invalid")
    with LOCK, connect() as db:
        if db.execute("SELECT COUNT(*) FROM destinations").fetchone()[0] >= MAX_DESTINATIONS:
            abort(409,description="destination_limit")
        db.execute("INSERT INTO destinations(name,target,platform) VALUES (?,?,?)", (name, BOX.encrypt(url.encode()), platform))
    return redirect(url_for("index", page="destinations"), code=303)

@app.post("/destinations/<int:i>/<action>")
def change(i, action):
    if not g.admin: abort(403)
    if action == "edit":
        platform = request.form.get("platform", "")
        if platform not in PLATFORMS:
            return form_failure(400,"destination_invalid",url_for("index", page="destinations", edit_notice="invalid"))
        name = PLATFORMS[platform]
        server = request.form.get("server", "").strip()
        key = request.form.get("key", "").strip()
        if bool(server)!=bool(key):
            return form_failure(400,"destination_invalid",url_for("index", page="destinations", edit_notice="invalid"))
        try:
            target = target_url(server,key,platform) if server else None
        except AparatTargetError as exc:abort(400,description=str(exc))
        except ValueError:
            return form_failure(400,"destination_invalid",url_for("index", page="destinations", edit_notice="invalid"))
        with LOCK:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                row=db.execute("SELECT platform FROM destinations WHERE id=?",(i,)).fetchone()
                if not row:abort(404)
                if target is None and platform!=row["platform"]:
                    return form_failure(400,"destination_invalid",url_for("index",page="destinations",edit_notice="invalid"))
                if target is not None:
                    db.execute("UPDATE destinations SET name=?,platform=?,target=? WHERE id=?",(name,platform,BOX.encrypt(target.encode()),i))
            # Commit first; reconnect only the edited destination, never the input/preview.
            if target is not None:
                job=jobs.pop(i,None)
                if job:
                    job.stop()
                    with connect() as usage_db:
                        admin_output(usage_db,job,int(time.time()))
                retry.pop(i,None)
                relay_errors.pop(i,None)
        return redirect(url_for("index",page="destinations",edit_notice="saved"),303)
    with LOCK, connect() as db:
        if action in ("enable", "disable"):
            result = db.execute("UPDATE destinations SET enabled=? WHERE id=?", (int(action == "enable"), i))
        elif action == "delete":
            result = db.execute("DELETE FROM destinations WHERE id=?", (i,))
        else:
            abort(404)
        if result.rowcount == 0:
            abort(404)
        if action != "enable":
            job = jobs.pop(i, None)
            if job:
                job.stop()
                admin_output(db,job,int(time.time()))
        retry.pop(i, None)
        relay_errors.pop(i,None)
    return redirect(url_for("index", page="destinations"), code=303)

if __name__ == "__main__":
    init_db()
    threading.Thread(target=supervise, daemon=True).start()
    from telegram_bot import run as telegram_run
    threading.Thread(target=telegram_run,args=(connect,BOX),daemon=True,name='telegram-bot').start()
    threading.Thread(target=diagnostics_run,args=(connect,BOX),daemon=True,name="operational-reporter").start()
    serve(app, host="0.0.0.0", port=8080, threads=4)
