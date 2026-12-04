"""Single-process relay supervisor and authenticated administration panel."""
import base64
import hmac
import json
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
from portal import init_portal, install_portal
from cluster import init_cluster, install_cluster
from billing import init_billing, install_billing
from audience import init_audience, install_audience
from telegram_payments import init_telegram, install_telegram
from flask import g

app = Flask(__name__)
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
LOCK = threading.RLock()
jobs = {}
retry = {}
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

def init_db():
    with connect() as db:
        db.execute('PRAGMA journal_mode=WAL')
        init_portal(db, PASSWORD)
        init_billing(db)
        init_audience(db)
        init_cluster(db)
        init_telegram(db)
        db.execute("CREATE TABLE IF NOT EXISTS destinations (id INTEGER PRIMARY KEY, name TEXT NOT NULL, target BLOB NOT NULL, enabled INTEGER NOT NULL DEFAULT 0)")
        columns = {r["name"] for r in db.execute("PRAGMA table_info(destinations)")}
        if "platform" not in columns:
            db.execute("ALTER TABLE destinations ADD COLUMN platform TEXT NOT NULL DEFAULT 'custom'")
        db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    with connect() as db:
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()

def target_url(server, key):
    server, key = server.strip(), key.strip()
    if not server or not key or len(server) + len(key) > 1024:
        raise ValueError("آدرس یا کلید نامعتبر است.")
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in server + key):
        raise ValueError("آدرس نباید فاصله یا نویسه کنترلی داشته باشد.")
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

class Relay:
    def __init__(self, target=None, hls_dir=None):
        source = "rtsp://reader:" + READER + "@media:8554/live/input"
        self.last = 0.0
        self.frames = 0
        self.fps = None
        self.sample_time = None
        self.sample_frames = None
        self.kbps = None
        self.sample_bytes = None
        self.stats_lock = threading.Lock()
        self.started = time.monotonic()
        args = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-rtsp_transport", "tcp", "-timeout", "10000000", "-i", source,
                "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
                "-stats_period", "1", "-progress", "pipe:1", "-nostats"]
        if hls_dir is None:
            args += ["-f", "flv", target]
        else:
            args += ["-f", "hls", "-hls_time", "2", "-hls_list_size", "5",
                     "-hls_flags", "delete_segments+temp_file+omit_endlist",
                     "-hls_segment_filename", str(hls_dir / "seg%09d.ts"),
                     str(hls_dir / "index.m3u8")]
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, bufsize=1)
        threading.Thread(target=self.read_progress, daemon=True).start()

    def read_progress(self):
        report = {}
        with self.proc.stdout as pipe:
            for line in pipe:
                key, _, value = line.strip().partition("=")
                report[key] = value
                if key != "progress":
                    continue
                try:
                    frames = int(report["frame"])
                    size = int(report["total_size"]) if report.get("total_size", "").isdigit() else None
                    now = time.monotonic()
                    with self.stats_lock:
                        if self.sample_time is not None and now > self.sample_time:
                            elapsed = now - self.sample_time
                            self.fps = round(max(0, frames - self.sample_frames) / elapsed, 1)
                            if size is not None and self.sample_bytes is not None:
                                self.kbps = round(max(0, size - self.sample_bytes) * 8 / elapsed / 1000)
                        if frames > self.frames:
                            self.last = now
                        self.frames = frames
                        self.sample_time, self.sample_frames, self.sample_bytes = now, frames, size
                except (KeyError, ValueError):
                    pass
                report.clear()

    def stats(self):
        with self.stats_lock:
            if self.proc.poll() is not None or not self.last or time.monotonic() - self.last > 8:
                return {"fps": None, "kbps": None}
            return {"fps": self.fps, "kbps": self.kbps}

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()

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
    while True:
        try:
            sample = input_sample()
            live = None if sample is None else sample.get('ready') is True
            with LOCK, connect() as db:
                online = live
                now = time.monotonic()
                measure_input(sample, now)
                if preview is not None:
                    relay = preview.relay
                    if live is not True or relay.proc.poll() is not None or now - (relay.last or relay.started) > 30:
                        preview.stop()
                        preview = None
                        preview_retry = now + 5
                if live is True and preview is None and now >= preview_retry:
                    try:
                        preview = Preview()
                    except Exception:
                        preview_retry = now + 10
                enabled = {r["id"]: r for r in db.execute("SELECT * FROM destinations WHERE enabled=1")}
                for i, job in list(jobs.items()):
                    stalled = now - (job.last or job.started) > 30
                    if i not in enabled or live is not True or job.proc.poll() is not None or stalled:
                        job.stop()
                        del jobs[i]
                        retry[i] = now + 5
                if live is True:
                    for i, row in enabled.items():
                        if i not in jobs and now >= retry.get(i, 0):
                            try:
                                jobs[i] = Relay(BOX.decrypt(row["target"]).decode())
                            except Exception:
                                retry[i] = now + 15
        except Exception:
            # Do not log command arguments, keys, or decrypted targets.
            app.logger.warning("Relay supervision failed; retrying.")
        time.sleep(3)

@app.before_request
def request_timer():
    g.request_start=time.monotonic()

install_portal(app, connect, BOX, PASSWORD, CSRF)
install_cluster(app, connect, BOX)
install_billing(app, connect)
install_telegram(app, connect, BOX)
install_audience(app, connect, BOX)

@app.after_request
def headers(response):
    # Never cache HTML, authenticated API or private media. Static assets contain no user data.
    if request.endpoint=="static" and response.status_code in (200,304):
        response.headers["Cache-Control"]="public, max-age=86400" if not request.args.get("v") else "public, max-age=604800"
    else:response.headers["Cache-Control"]="no-store"
    response.headers["Server-Timing"]="app;dur=%.1f"%((time.monotonic()-getattr(g,"request_start",time.monotonic()))*1000)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; media-src 'self' blob:; worker-src 'self' blob:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    if request.endpoint in ("audience","obs_chat"):
        response.headers["Content-Security-Policy"] += "; frame-src https://www.youtube.com https://www.twitch.tv"
    return response

@app.get("/api/status")
def api_status():
    with LOCK, connect() as db:
        destinations = {}
        for r in db.execute("SELECT id,enabled FROM destinations"):
            job = jobs.get(r["id"])
            stats = job.stats() if job else {"fps": None, "kbps": None}
            status = "خاموش" if not r["enabled"] else ("انتظار ورودی" if online is not True else "در انتظار اتصال")
            if job and job.proc.poll() is None:
                status = "ارسال فعال" if job.last and time.monotonic() - job.last < 20 else "در حال اتصال"
            destinations[str(r["id"])] = dict(stats, status=status)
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
    name = request.form.get("name", "").strip() or PLATFORMS[platform]
    if not name or len(name) > 80:
        return redirect(url_for("index", page="destinations", error="نام مقصد نامعتبر است."), code=303)
    try:
        url = target_url(request.form.get("server", ""), request.form.get("key", ""))
    except ValueError:
        return redirect(url_for("index", page="destinations", error="آدرس یا کلید استریم نامعتبر است."), code=303)
    with LOCK, connect() as db:
        if db.execute("SELECT COUNT(*) FROM destinations").fetchone()[0] >= MAX_DESTINATIONS:
            return redirect(url_for("index", page="destinations", error="ظرفیت مقصدها تکمیل است."), code=303)
        db.execute("INSERT INTO destinations(name,target,platform) VALUES (?,?,?)", (name, BOX.encrypt(url.encode()), platform))
    return redirect(url_for("index", page="destinations"), code=303)

@app.post("/destinations/<int:i>/<action>")
def change(i, action):
    if not g.admin: abort(403)
    if action == "edit":
        platform = request.form.get("platform", "")
        if platform not in PLATFORMS:
            return redirect(url_for("index", page="destinations", edit_notice="invalid"),303)
        name = request.form.get("name", "").strip() or PLATFORMS[platform]
        server = request.form.get("server", "").strip()
        key = request.form.get("key", "").strip()
        if len(name)>80 or any(ord(c)<32 or ord(c)==127 for c in name) or bool(server)!=bool(key):
            return redirect(url_for("index", page="destinations", edit_notice="invalid"),303)
        try:
            target = target_url(server,key) if server else None
        except ValueError:
            return redirect(url_for("index", page="destinations", edit_notice="invalid"),303)
        with LOCK:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                row=db.execute("SELECT platform FROM destinations WHERE id=?",(i,)).fetchone()
                if not row:abort(404)
                if target is None and platform!=row["platform"]:
                    return redirect(url_for("index",page="destinations",edit_notice="invalid"),303)
                if target is None:
                    db.execute("UPDATE destinations SET name=? WHERE id=?",(name,i))
                else:
                    db.execute("UPDATE destinations SET name=?,platform=?,target=? WHERE id=?",(name,platform,BOX.encrypt(target.encode()),i))
            # Commit first; reconnect only the edited destination, never the input/preview.
            if target is not None:
                job=jobs.pop(i,None)
                if job:job.stop()
                retry.pop(i,None)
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
        retry.pop(i, None)
    return redirect(url_for("index", page="destinations"), code=303)

if __name__ == "__main__":
    init_db()
    threading.Thread(target=supervise, daemon=True).start()
    from telegram_bot import run as telegram_run
    threading.Thread(target=telegram_run,args=(connect,BOX),daemon=True,name='telegram-bot').start()
    serve(app, host="0.0.0.0", port=8080, threads=4)
