"""Read-only public platform chat relay. Never proxy arbitrary URLs or credentials."""
import hashlib
import json
import re
import secrets
import threading
import time
import urllib.request
import urllib.error
from urllib.parse import urlsplit
from collections import deque
from flask import abort,g,jsonify,redirect,render_template,request,url_for
from error_notices import form_failure
from telegram_bot import NoRedirect
from websockets.sync.client import connect as socket_connect
from websockets.exceptions import InvalidStatus

OPENER=urllib.request.build_opener(NoRedirect())
SOCKET="wss://ws-us2.pusher.com/app/32cbd69e4b950bf97679?protocol=7&client=js&version=8.4.0"
MAX_ROOMS=24
MAX_LINKS=3
IDLE=60
LOCK=threading.Lock()
ROOMS={}

def slug_from_url(raw):
    if not isinstance(raw,str) or len(raw)>250 or any(ord(c)<33 or ord(c)>126 for c in raw):raise ValueError()
    u=urlsplit(raw)
    if u.scheme!="https" or u.netloc.lower() not in ("kick.com","www.kick.com") or u.query or u.fragment:raise ValueError()
    m=re.fullmatch(r"/popout/([A-Za-z0-9_-]{1,25})/chat/?",u.path)
    if not m:raise ValueError()
    slug=m[1].lower()
    if slug in ("directory","settings","login","search","dashboard","videos","subscriptions"):raise ValueError()
    return slug

def digest_token(token):
    return hashlib.sha256(token.encode()).hexdigest()

def init_chat(db):
    db.execute("""CREATE TABLE IF NOT EXISTS platform_chat_links(
        id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        platform TEXT NOT NULL CHECK(platform='kick'),slug TEXT NOT NULL,
        token_hash TEXT NOT NULL UNIQUE,token BLOB NOT NULL,
        UNIQUE(user_id,platform,slug))""")

def resolve_room(slug):
    if not re.fullmatch(r"[a-z0-9_-]{1,25}",slug):raise ValueError()
    req=urllib.request.Request("https://kick.com/api/v2/channels/"+slug,
        headers={"Accept":"application/json","User-Agent":"D-Restream-Chat/1.0"})
    with OPENER.open(req,timeout=5) as res:raw=res.read(1024*1024+1)
    if len(raw)>1024*1024:raise ValueError()
    data=json.loads(raw)
    if not isinstance(data,dict) or data.get("slug","").lower()!=slug:raise ValueError()
    ident=data["chatroom"]["id"]
    if type(ident) is not int or not 0<ident<2**53:raise ValueError()
    return ident

def decode_message(frame,channel):
    if not isinstance(frame,dict) or frame.get("channel")!=channel or frame.get("event") not in ("App\\Events\\ChatMessageEvent","ChatMessageEvent"):return None
    data=frame.get("data")
    if isinstance(data,str):data=json.loads(data)
    if not isinstance(data,dict):return None
    sender=data.get("sender")
    if not isinstance(sender,dict):return None
    name=sender.get("username");content=data.get("content");mid=data.get("id")
    if not isinstance(name,str) or not name or not isinstance(content,str) or not content or not isinstance(mid,(str,int)):return None
    mid=str(mid)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}",mid):return None
    return dict(id=mid,sender=name[:80],content=content[:1000])

class Room:
    def __init__(self,slug):
        self.slug=slug
        self.last=time.monotonic()
        self.state="connecting"
        self.messages=deque(maxlen=100)
        self.seen=deque(maxlen=200)
        self.version=secrets.token_hex(8)
        self.sequence=0
    def active(self):
        with LOCK:return time.monotonic()-self.last<IDLE
    def set_state(self,state):
        with LOCK:self.state=state
    def add(self,msg):
        with LOCK:
            if msg["id"] in self.seen:return
            self.seen.append(msg["id"])
            self.sequence+=1
            self.messages.append(dict(msg,seq=self.sequence))
    def consume(self,ws,channel):
        # Wait for the Pusher protocol handshake before subscribing.
        started=last_rx=time.monotonic()
        requested=subscribed=False
        while self.active():
            now=time.monotonic()
            if not subscribed and now-started>20:raise TimeoutError()
            try:raw=ws.recv(timeout=5)
            except TimeoutError:
                if time.monotonic()-last_rx>45:raise TimeoutError()
                if time.monotonic()-last_rx>20:ws.send('{"event":"pusher:ping","data":{}}')
                continue
            frame=json.loads(raw)
            if not isinstance(frame,dict):continue
            last_rx=time.monotonic()
            event=frame.get("event")
            if event=="pusher:connection_established" and not requested:
                ws.send(json.dumps({"event":"pusher:subscribe","data":{"auth":"","channel":channel}}))
                requested=True
            elif event=="pusher:ping":ws.send('{"event":"pusher:pong","data":{}}')
            elif event=="pusher:error":raise ValueError()
            elif requested and event=="pusher_internal:subscription_succeeded" and frame.get("channel")==channel:
                subscribed=True;self.set_state("connected")
            elif subscribed:
                try:msg=decode_message(frame,channel)
                except (ValueError,TypeError):continue
                if msg:self.add(msg)

    def run(self):
        delay=2
        try:
            while self.active():
                try:
                    self.set_state("connecting")
                    ident=resolve_room(self.slug)
                    channel="chatrooms."+str(ident)+".v2"
                    with socket_connect(SOCKET,origin="https://kick.com",open_timeout=5,
                        close_timeout=1,max_size=65536,proxy=None) as ws:
                        self.consume(ws,channel)
                        if not self.active():break
                except urllib.error.HTTPError as error:
                    self.set_state("blocked" if error.code==403 else "not_found" if error.code==404 else "unavailable")
                    delay=max(delay,30)
                except InvalidStatus as error:
                    self.set_state("blocked" if error.response.status_code==403 else "unavailable")
                    delay=max(delay,30)
                except Exception:
                    with LOCK:
                        if self.state=="connected":delay=2
                        self.state="unavailable"
                until=time.monotonic()+delay
                while self.active() and time.monotonic()<until:time.sleep(1)
                delay=min(60,delay*2)
        finally:
            with LOCK:
                if ROOMS.get(self.slug) is self:ROOMS.pop(self.slug,None)
    def snapshot(self):
        return dict(state=self.state,version=self.version,messages=list(self.messages))

def room_snapshot(slug):
    with LOCK:
        room=ROOMS.get(slug)
        if room is None:
            if len(ROOMS)>=MAX_ROOMS:return dict(state="busy",version="",messages=[])
            room=ROOMS[slug]=Room(slug)
            threading.Thread(target=room.run,daemon=True,name="platform-chat").start()
        room.last=time.monotonic()
        return room.snapshot()

def install_chat(app,connect,box):
    @app.get("/platform-chat")
    def platform_chat():
        with connect() as db:
            rows=db.execute("SELECT id,slug,token FROM platform_chat_links WHERE user_id=? ORDER BY id",(g.user["id"],)).fetchall()
        links=[]
        for row in rows:
            try:token=box.decrypt(row["token"]).decode()
            except Exception:continue
            links.append(dict(id=row["id"],slug=row["slug"],url=url_for("platform_chat_dock",_external=True,_scheme="https")+"#"+token))
        return render_template("platform_chat.html",page="platform_chat",links=links)

    @app.post("/platform-chat/add")
    def platform_chat_add():
        try:slug=slug_from_url(request.form.get("url","").strip())
        except ValueError:return form_failure(400,"platform_chat_invalid",url_for("platform_chat",notice="invalid"))
        uid=g.user["id"]
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM platform_chat_links WHERE user_id=? AND slug=?",(uid,slug)).fetchone():
                return redirect(url_for("platform_chat"),303)
            if db.execute("SELECT count(*) FROM platform_chat_links WHERE user_id=?",(uid,)).fetchone()[0]>=MAX_LINKS:
                return form_failure(400,"platform_chat_limit",url_for("platform_chat",notice="limit"))
            token=secrets.token_urlsafe(32)
            db.execute("INSERT INTO platform_chat_links(user_id,platform,slug,token_hash,token) VALUES (?,'kick',?,?,?)",(uid,slug,digest_token(token),box.encrypt(token.encode())))
        return redirect(url_for("platform_chat"),303)

    @app.post("/platform-chat/<int:cid>/<action>")
    def platform_chat_change(cid,action):
        if action not in ("remove","rotate"):abort(404)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM platform_chat_links WHERE id=? AND user_id=?",(cid,g.user["id"])).fetchone():abort(404)
            if action=="remove":db.execute("DELETE FROM platform_chat_links WHERE id=?",(cid,))
            else:
                token=secrets.token_urlsafe(32)
                db.execute("UPDATE platform_chat_links SET token_hash=?,token=? WHERE id=?",(digest_token(token),box.encrypt(token.encode()),cid))
        return redirect(url_for("platform_chat"),303)

    @app.get("/chat-dock")
    def platform_chat_dock():
        return render_template("platform_chat_dock.html")

    @app.post("/api/chat-dock")
    def platform_chat_feed():
        data=request.get_json(silent=True)
        token=data.get("token") if isinstance(data,dict) else None
        if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):abort(404)
        with connect() as db:
            row=db.execute("SELECT slug FROM platform_chat_links WHERE token_hash=?",(digest_token(token),)).fetchone()
        if not row:abort(404)
        return jsonify(slug=row["slug"],**room_snapshot(row["slug"]))
