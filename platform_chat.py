"""Read-only public platform chat relay. Never proxy arbitrary URLs or credentials."""
import hashlib
import json
import logging
import uuid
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
REALTIME="https://web.kick.com/api/v1/realtime/"
TWITCH_SOCKET="wss://irc-ws.chat.twitch.tv:443"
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

def parse_chat_url(raw):
    if not isinstance(raw,str) or len(raw)>250 or any(ord(c)<33 or ord(c)>126 for c in raw):raise ValueError()
    u=urlsplit(raw)
    if u.scheme!="https" or u.query or u.fragment:raise ValueError()
    if u.netloc.lower() in ("kick.com","www.kick.com"):return "kick",slug_from_url(raw)
    if u.netloc.lower() not in ("twitch.tv","www.twitch.tv"):raise ValueError()
    m=re.fullmatch(r"/(?:popout/([A-Za-z0-9_]{1,25})/chat|([A-Za-z0-9_]{1,25})/chat)/?",u.path)
    if not m:raise ValueError()
    slug=(m[1] or m[2]).lower()
    if slug in ("directory","settings","login","search","dashboard","videos","subscriptions","popout"):raise ValueError()
    return "twitch",slug

def digest_token(token):
    return hashlib.sha256(token.encode()).hexdigest()

def init_chat(db):
    schema="""(
        id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        platform TEXT NOT NULL CHECK(platform IN ('kick','twitch')),slug TEXT NOT NULL,
        token_hash TEXT NOT NULL UNIQUE,token BLOB NOT NULL,
        UNIQUE(user_id,platform,slug))"""
    old=db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='platform_chat_links'").fetchone()
    if old and "'twitch'" not in old[0]:
        # Preserve link IDs, encrypted tokens and hashes; caller owns transaction.
        db.execute("CREATE TABLE platform_chat_links_v2"+schema)
        db.execute("INSERT INTO platform_chat_links_v2 SELECT id,user_id,platform,slug,token_hash,token FROM platform_chat_links")
        db.execute("DROP TABLE platform_chat_links")
        db.execute("ALTER TABLE platform_chat_links_v2 RENAME TO platform_chat_links")
    else:db.execute("CREATE TABLE IF NOT EXISTS platform_chat_links"+schema)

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

class ChatProtocolError(ValueError):
    def __init__(self,code=None):
        self.code=code if type(code) is int and 0<=code<=4999 else None
        super().__init__("realtime protocol error")

def realtime_post(path,data):
    if path not in ("connection","auth/connection"):raise ValueError()
    req=urllib.request.Request(REALTIME+path,data=json.dumps(data).encode(),
        headers={"Accept":"application/json","Content-Type":"application/json","User-Agent":"D-Restream-Chat/1.1","Origin":"https://kick.com"})
    with OPENER.open(req,timeout=8) as res:raw=res.read(65537)
    if len(raw)>65536:raise ValueError()
    result=json.loads(raw)
    if not isinstance(result,dict) or not isinstance(result.get("data"),dict):raise ValueError()
    return result["data"]

def discover_connection(client_id):
    data=realtime_post("connection",{"client":{"id":client_id,"type":"web"},
        "capabilities":{"accepted_providers":[{"provider":"centrifugo"},{"provider":"pusher"}]}})
    choices=data.get("connections")
    if not isinstance(choices,list):raise ValueError()
    for provider in ("centrifugo","pusher"):
        for choice in choices:
            if not isinstance(choice,dict) or choice.get("provider")!=provider:continue
            credentials=choice.get("credentials")
            if not isinstance(credentials,dict):continue
            if provider=="centrifugo":
                url=credentials.get("url")
                if isinstance(url,str) and re.fullmatch(r"wss://realtime\.[a-z0-9-]{1,32}\.platform\.kick\.com/connection/websocket",url):
                    return provider,url
            else:
                key=credentials.get("app_key");cluster=credentials.get("cluster")
                if isinstance(key,str) and isinstance(cluster,str) and re.fullmatch(r"[a-zA-Z0-9]{12,64}",key) and re.fullmatch(r"[a-z0-9-]{1,16}",cluster):
                    return provider,"wss://ws-"+cluster+".pusher.com/app/"+key+"?protocol=7&client=js&version=8.4.0"
    raise ValueError()

def guest_token(client_id):
    token=realtime_post("auth/connection",{"client_id":client_id}).get("token")
    if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+",token) or len(token)>8192:raise ValueError()
    return token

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

def twitch_message(line,channel):
    """Parse IRC PRIVMSG only, scoped to the joined public channel."""
    tags={}
    if line.startswith("@"):
        tagtext,sep,line=line.partition(" ")
        if not sep:return None
        tags=dict(item.split("=",1) for item in tagtext[1:].split(";") if "=" in item)
    match=re.fullmatch(r":([A-Za-z0-9_]{1,25})![^ ]+ PRIVMSG #([a-z0-9_]{1,25}) :(.+)",line)
    if not match or match[2]!=channel:return None
    content=match[3]
    if content.startswith("\x01ACTION ") and content.endswith("\x01"):content=content[8:-1]
    if not content:return None
    mid=tags.get("id","")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}",mid):mid=uuid.uuid4().hex
    return dict(id=mid,sender=match[1][:80],content=content[:1000])

class Room:
    def __init__(self,slug,platform="kick"):
        self.slug=slug
        self.platform=platform
        self.last=time.monotonic()
        self.state="connecting"
        self.stage="resolve"
        self.reason=""
        self.status=None
        self.last_failure=None
        self.messages=deque(maxlen=100)
        self.seen=deque(maxlen=200)
        self.version=secrets.token_hex(8)
        self.sequence=0
    def active(self):
        with LOCK:return time.monotonic()-self.last<IDLE
    def set_state(self,state):
        with LOCK:
            self.state=state
            if state=="connected":
                self.stage="messages";self.reason="";self.status=None;self.last_failure=None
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
            elif event=="pusher:error":
                error=frame.get("data")
                if isinstance(error,str):error=json.loads(error)
                raise ChatProtocolError(error.get("code") if isinstance(error,dict) else None)
            elif requested and event=="pusher_internal:subscription_succeeded" and frame.get("channel")==channel:
                subscribed=True;self.set_state("connected")
            elif subscribed:
                try:msg=decode_message(frame,channel)
                except (ValueError,TypeError):continue
                if msg:self.add(msg)

    def consume_centrifugo(self,ws,channel,token):
        ws.send(json.dumps({"id":1,"connect":{"token":token,"name":"D-Restream"}}))
        started=last_rx=time.monotonic()
        renew_at=started+2100
        connected=subscribed=False
        while self.active():
            now=time.monotonic()
            if now>=renew_at:return
            if not subscribed and now-started>20:raise TimeoutError()
            try:raw=ws.recv(timeout=5)
            except TimeoutError:
                if time.monotonic()-last_rx>60:raise TimeoutError()
                continue
            if isinstance(raw,bytes):raw=raw.decode()
            last_rx=time.monotonic()
            for line in raw.splitlines():
                if not line.strip():continue
                frame=json.loads(line)
                if not isinstance(frame,dict):continue
                if not frame:
                    ws.send("{}");continue
                if "error" in frame:
                    error=frame["error"]
                    raise ChatProtocolError(error.get("code") if isinstance(error,dict) else None)
                if frame.get("id")==1 and isinstance(frame.get("connect"),dict) and not connected:
                    connected=True
                    ttl=frame["connect"].get("ttl")
                    if type(ttl) is int and ttl>0:renew_at=min(renew_at,time.monotonic()+max(1,ttl-min(60,ttl//2)))
                    with LOCK:self.stage="subscribe"
                    ws.send(json.dumps({"id":2,"subscribe":{"channel":channel}}))
                elif frame.get("id")==2 and connected and isinstance(frame.get("subscribe"),dict):
                    subscribed=True;self.set_state("connected")
                elif subscribed and isinstance(frame.get("push"),dict):
                    push=frame["push"]
                    if "disconnect" in push or ("unsubscribe" in push and push.get("channel")==channel):
                        raise ChatProtocolError()
                    if push.get("channel")!=channel or not isinstance(push.get("pub"),dict):continue
                    envelope=push["pub"].get("data")
                    if isinstance(envelope,str):envelope=json.loads(envelope)
                    if not isinstance(envelope,dict):continue
                    try:msg=decode_message(dict(envelope,channel=channel),channel)
                    except (ValueError,TypeError):continue
                    if msg:self.add(msg)

    def consume_twitch(self,ws):
        if not re.fullmatch(r"[a-z0-9_]{1,25}",self.slug):raise ValueError()
        nick="justinfan"+str(secrets.randbelow(900000000)+100000000)
        ws.send("CAP REQ :twitch.tv/tags twitch.tv/commands\r\n")
        ws.send("NICK "+nick+"\r\n")
        started=last_rx=last_ping=time.monotonic()
        joined=requested=False
        while self.active():
            now=time.monotonic()
            if not joined and now-started>20:raise TimeoutError()
            if now-last_rx>150:raise TimeoutError()
            if now-last_ping>60:
                ws.send("PING :tmi.twitch.tv\r\n");last_ping=now
            try:raw=ws.recv(timeout=5)
            except TimeoutError:continue
            if isinstance(raw,bytes):raw=raw.decode()
            last_rx=time.monotonic()
            for line in raw.splitlines():
                if line.startswith("PING "):
                    ws.send("PONG "+line[5:][:200]+"\r\n");continue
                if re.match(r"^:\S+ (?:464|465|471|473|474|475|476|477|489) ",line):
                    raise ChatProtocolError(403)
                if re.match(r"^:\S+ (?:NOTICE|RECONNECT)(?: |$)",line):
                    lower=line.lower()
                    if "reconnect" in lower or "login authentication failed" in lower or "improperly formatted auth" in lower or "login unsuccessful" in lower or "msg_channel_suspended" in lower:
                        raise ChatProtocolError(403 if "reconnect" not in lower else None)
                if not requested and re.match(r"^:\S+ 001 "+nick+r"(?: |$)",line):
                    with LOCK:self.stage="subscribe"
                    ws.send("JOIN #"+self.slug+"\r\n");requested=True
                elif requested and not joined and (
                    re.match(r"^:"+nick+r"!\S+ JOIN #"+self.slug+r"$",line)
                    or re.match(r"^(?:@\S+ )?:\S+ ROOMSTATE #"+self.slug+r"$",line)
                    or re.match(r"^:\S+ 366 "+nick+r" #"+self.slug+r" :",line)):
                    joined=True;self.set_state("connected")
                elif requested:
                    msg=twitch_message(line,self.slug)
                    if msg:
                        if not joined:joined=True;self.set_state("connected")
                        self.add(msg)

    def fail(self,state,reason,status=None):
        with LOCK:
            old=self.last_failure
            self.state=state;self.reason=reason;self.status=status
            self.last_failure=(self.stage,reason,status)
            stage=self.stage
        if old!=self.last_failure:
            logging.warning("Platform chat: platform=%s stage=%s reason=%s status=%s",self.platform,stage,reason,status)

    def run(self):
        delay=2
        try:
            while self.active():
                try:
                    with LOCK:
                        self.state="connecting";self.stage="resolve";self.reason="";self.status=None
                    if self.platform=="twitch":
                        with LOCK:self.stage="socket"
                        with socket_connect(TWITCH_SOCKET,open_timeout=8,close_timeout=1,max_size=65536,proxy=None) as ws:
                            with LOCK:self.stage="handshake"
                            self.consume_twitch(ws)
                    else:
                        ident=resolve_room(self.slug)
                        channel="chatrooms."+str(ident)+".v2"
                        client_id=str(uuid.uuid4())
                        with LOCK:self.stage="discovery"
                        provider,url=discover_connection(client_id)
                        token=None
                        if provider=="centrifugo":
                            with LOCK:self.stage="guest_auth"
                            token=guest_token(client_id)
                        with LOCK:self.stage="socket"
                        with socket_connect(url,origin="https://kick.com",open_timeout=8,
                            close_timeout=1,max_size=65536,proxy=None) as ws:
                            with LOCK:self.stage="handshake"
                            if provider=="centrifugo":self.consume_centrifugo(ws,channel,token)
                            else:self.consume(ws,channel)
                    if not self.active():break
                    delay=2
                except urllib.error.HTTPError as error:
                    self.fail("blocked" if error.code in (401,403) else "not_found" if error.code==404 and self.stage=="resolve" else "unavailable","http",error.code)
                    delay=max(delay,60)
                except InvalidStatus as error:
                    code=error.response.status_code
                    self.fail("blocked" if code in (401,403) else "unavailable","http",code)
                    delay=max(delay,60)
                except ChatProtocolError as error:
                    self.fail("blocked" if error.code in (103,403,3500,4500) else "unavailable","protocol",error.code)
                    delay=max(delay,30)
                except TimeoutError:
                    self.fail("unavailable","timeout")
                except (ValueError,KeyError,TypeError,AttributeError):
                    self.fail("unavailable","invalid_response")
                except Exception:
                    self.fail("unavailable","transport")
                until=time.monotonic()+delay
                while self.active() and time.monotonic()<until:time.sleep(1)
                delay=min(120,delay*2)
        finally:
            with LOCK:
                key=(self.platform,self.slug)
                if ROOMS.get(key) is self:ROOMS.pop(key,None)
    def snapshot(self):
        return dict(state=self.state,stage=self.stage,reason=self.reason,status=self.status,version=self.version,messages=list(self.messages))

def room_snapshot(slug,platform="kick"):
    if platform not in ("kick","twitch"):raise ValueError()
    key=(platform,slug)
    with LOCK:
        room=ROOMS.get(key)
        if room is None:
            if len(ROOMS)>=MAX_ROOMS:return dict(state="busy",version="",messages=[])
            room=ROOMS[key]=Room(slug,platform)
            threading.Thread(target=room.run,daemon=True,name="platform-chat").start()
        room.last=time.monotonic()
        return room.snapshot()

def install_chat(app,connect,box):
    @app.get("/platform-chat")
    def platform_chat():
        from telegram_payments import config
        with connect() as db:
            origin=config(db)["site"]
            rows=db.execute("SELECT id,platform,slug,token FROM platform_chat_links WHERE user_id=? ORDER BY id",(g.user["id"],)).fetchall()
        links=[]
        for row in rows:
            try:token=box.decrypt(row["token"]).decode()
            except Exception:continue
            links.append(dict(id=row["id"],platform=row["platform"],slug=row["slug"],url=origin+url_for("platform_chat_dock")+"#"+token))
        return render_template("platform_chat.html",page="platform_chat",links=links,max_links=MAX_LINKS)

    @app.post("/platform-chat/add")
    def platform_chat_add():
        try:platform,slug=parse_chat_url(request.form.get("url","").strip())
        except ValueError:return form_failure(400,"platform_chat_invalid",url_for("platform_chat",notice="invalid"))
        uid=g.user["id"]
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM platform_chat_links WHERE user_id=? AND platform=? AND slug=?",(uid,platform,slug)).fetchone():
                return redirect(url_for("platform_chat"),303)
            if db.execute("SELECT count(*) FROM platform_chat_links WHERE user_id=?",(uid,)).fetchone()[0]>=MAX_LINKS:
                return form_failure(400,"platform_chat_limit",url_for("platform_chat",notice="limit"))
            token=secrets.token_urlsafe(32)
            db.execute("INSERT INTO platform_chat_links(user_id,platform,slug,token_hash,token) VALUES (?,?,?,?,?)",(uid,platform,slug,digest_token(token),box.encrypt(token.encode())))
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
            row=db.execute("SELECT platform,slug FROM platform_chat_links WHERE token_hash=?",(digest_token(token),)).fetchone()
        if not row:abort(404)
        return jsonify(platform=row["platform"],slug=row["slug"],**room_snapshot(row["slug"],row["platform"]))
