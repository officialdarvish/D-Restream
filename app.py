"""Single-process relay supervisor and authenticated administration panel."""
import base64
import hmac
import json
import os
import random
import re
import sqlite3
import subprocess
import threading
import time
import urllib.request
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from flask import Flask, abort, redirect, render_template, request, Response, url_for
from waitress import serve

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
PASSWORD = os.environ["PANEL_PASSWORD"]
CSRF = os.environ["CSRF_SECRET"]
READER = os.environ["READER_PASSWORD"]
BOX = Fernet(os.environ["ENCRYPTION_KEY"].encode())
DB = os.getenv("DATABASE_PATH", "/data/panel.db")
LOCK = threading.RLock()
jobs = {}
retry = {}
online = None
suggestion = ""
last_suggestion = 0.0
MAX_DESTINATIONS = 20

def connect():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    return db

def init_db():
    with connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS destinations (id INTEGER PRIMARY KEY, name TEXT NOT NULL, target BLOB NOT NULL, enabled INTEGER NOT NULL DEFAULT 0)")
        db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")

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

def input_ready():
    try:
        req = urllib.request.Request("http://media:9997/v3/paths/list")
        auth = base64.b64encode(("reader:" + READER).encode()).decode()
        req.add_header("Authorization", "Basic " + auth)
        with urllib.request.urlopen(req, timeout=2) as res:
            data = json.load(res)
        return any(x.get("name") == "live/input" and x.get("ready") is True for x in data.get("items", []))
    except (OSError, ValueError):
        return None

class Relay:
    def __init__(self, target):
        source = "rtsp://reader:" + READER + "@media:8554/live/input"
        self.last = 0.0
        self.frames = 0
        self.started = time.monotonic()
        args = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-rtsp_transport", "tcp", "-timeout", "10000000", "-i", source,
                "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
                "-progress", "pipe:1", "-nostats", "-f", "flv", target]
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, bufsize=1)
        threading.Thread(target=self.read_progress, daemon=True).start()

    def read_progress(self):
        with self.proc.stdout as pipe:
            for line in pipe:
                if line.startswith("frame="):
                    try:
                        frames = int(line.split("=", 1)[1])
                        if frames > self.frames:
                            self.frames = frames
                            self.last = time.monotonic()
                    except ValueError:
                        pass

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()

def supervise():
    global online, suggestion, last_suggestion
    while True:
        try:
            live = input_ready()
            with LOCK, connect() as db:
                online = live
                now = time.monotonic()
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
                    if now - last_suggestion >= 480 or last_suggestion == 0:
                        row = db.execute("SELECT value FROM settings WHERE key='comments'").fetchone()
                        lines = list(dict.fromkeys(x.strip() for x in (row["value"] if row else "").splitlines() if x.strip()))
                        choices = [x for x in lines if x != suggestion] or lines
                        suggestion = random.choice(choices) if choices else ""
                        last_suggestion = now
                else:
                    suggestion, last_suggestion = "", 0
        except Exception:
            # Do not log command arguments, keys, or decrypted targets.
            app.logger.warning("Relay supervision failed; retrying.")
        time.sleep(3)

@app.before_request
def protect():
    auth = request.authorization
    if not auth or auth.type != "basic" or not hmac.compare_digest((auth.username or "").encode(), b"admin") or not hmac.compare_digest((auth.password or "").encode(), PASSWORD.encode()):
        return Response("Authentication required", 401, {"WWW-Authenticate": 'Basic realm="D Restream"'})
    if request.method == "POST" and not hmac.compare_digest(request.form.get("csrf", "").encode(), CSRF.encode()):
        abort(403)

@app.after_request
def headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    return response

@app.get("/")
def index():
    with LOCK, connect() as db:
        rows = []
        for r in db.execute("SELECT id,name,enabled FROM destinations ORDER BY id"):
            job = jobs.get(r["id"])
            status = "خاموش" if not r["enabled"] else ("انتظار ورودی" if online is not True else "در انتظار اتصال")
            if job and job.proc.poll() is None:
                status = "ارسال فعال" if job.last and time.monotonic() - job.last < 20 else "در حال اتصال"
            rows.append(dict(r, status=status))
        row = db.execute("SELECT value FROM settings WHERE key='comments'").fetchone()
        return render_template("index.html", rows=rows, online=online, csrf=CSRF,
                               comments=row["value"] if row else "", suggestion=suggestion,
                               limit=MAX_DESTINATIONS, error=request.args.get("error", ""))

@app.post("/destinations")
def add():
    name = request.form.get("name", "").strip()
    if not name or len(name) > 80:
        return redirect(url_for("index", error="نام مقصد نامعتبر است."), code=303)
    try:
        url = target_url(request.form.get("server", ""), request.form.get("key", ""))
    except ValueError:
        return redirect(url_for("index", error="آدرس یا کلید استریم نامعتبر است."), code=303)
    with LOCK, connect() as db:
        if db.execute("SELECT COUNT(*) FROM destinations").fetchone()[0] >= MAX_DESTINATIONS:
            return redirect(url_for("index", error="ظرفیت مقصدها تکمیل است."), code=303)
        db.execute("INSERT INTO destinations(name,target) VALUES (?,?)", (name, BOX.encrypt(url.encode())))
    return redirect(url_for("index"), code=303)

@app.post("/destinations/<int:i>/<action>")
def change(i, action):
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
    return redirect(url_for("index"), code=303)

@app.post("/comments")
def comments_save():
    value = request.form.get("comments", "")
    if len(value) > 20000:
        abort(400)
    with LOCK, connect() as db:
        db.execute("INSERT INTO settings(key,value) VALUES ('comments',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (value,))
    return redirect(url_for("index"), code=303)

if __name__ == "__main__":
    init_db()
    threading.Thread(target=supervise, daemon=True).start()
    serve(app, host="0.0.0.0", port=8080, threads=4)
