"""Read-only audience monitoring using fixed official API hosts. No scraping or viewer generation."""
import re,time,json,threading,urllib.request,urllib.error,secrets,hashlib
from urllib.parse import urlsplit,parse_qs,urlencode
from collections import OrderedDict
from flask import abort,g,render_template,request,redirect,url_for,jsonify
from error_notices import form_failure
from telegram_bot import NoRedirect

OPENER=urllib.request.build_opener(NoRedirect())
CACHE=OrderedDict()
LOCK=threading.Lock()
SLOTS=threading.BoundedSemaphore(2)
PENDING=set()
CREDENTIALS=("youtube_key","twitch_client","twitch_token","twitch_secret","kick_client","kick_secret","kick_token")
TOKENS=OrderedDict()
TOKEN_ENDPOINTS={"kick":"https://id.kick.com/oauth/token","twitch":"https://id.twitch.tv/oauth2/token"}
def app_token(platform,creds):
    client=creds.get(platform+"_client")
    secret=creds.get(platform+"_secret")
    if not client or not secret:return creds.get(platform+"_token")
    key=(platform,hashlib.sha256((client+"\0"+secret).encode()).hexdigest())
    with LOCK:
        old=TOKENS.get(key)
        if old and old[0]>time.monotonic():return old[1]
    req=urllib.request.Request(TOKEN_ENDPOINTS[platform],data=urlencode({"grant_type":"client_credentials","client_id":client,"client_secret":secret}).encode(),headers={"Content-Type":"application/x-www-form-urlencoded","Accept":"application/json"})
    with OPENER.open(req,timeout=4) as response:
        raw=response.read(65537)
    if len(raw)>65536:raise ValueError("invalid token response")
    data=json.loads(raw)
    token=data.get("access_token")
    expiry=data.get("expires_in")
    if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]{1,2048}={0,2}",token) or type(expiry) is not int or expiry<=0:raise ValueError("invalid token response")
    with LOCK:
        TOKENS[key]=(time.monotonic()+max(0,min(expiry,86400*90)-60),token)
        TOKENS.move_to_end(key)
        while len(TOKENS)>256:TOKENS.popitem(last=False)
    return token
def forget_token(platform,creds):
    if creds.get(platform+"_client") and creds.get(platform+"_secret"):
        key=(platform,hashlib.sha256((creds[platform+"_client"]+"\0"+creds[platform+"_secret"]).encode()).hexdigest())
        with LOCK:TOKENS.pop(key,None)
def oauth_read(platform,creds,url,params):
    for attempt in range(2):
        token=app_token(platform,creds)
        if not token:return None
        headers={"Authorization":"Bearer "+token}
        if platform=="twitch":headers["Client-Id"]=creds["twitch_client"]
        try:return read_api(url,params,headers)
        except urllib.error.HTTPError as error:
            if error.code!=401 or attempt or not creds.get(platform+"_secret"):raise
            forget_token(platform,creds)
KICK_EVENTS="https://api.kick.com/public/v1/events/subscriptions"
KEY_LOCK=threading.Lock()
KEY_CACHE=(0,None)

class DockVerificationError(ValueError):
    """Only fixed stage/reason/status values; never include upstream response or credentials."""
    def __init__(self,stage,reason="invalid_response",status=None):
        self.stage=stage
        self.reason=reason
        self.status=status
        super().__init__(stage)

    @property
    def notice(self):
        if self.reason=="rate_limit":return "dock_rate_limit"
        if self.reason=="network":return "dock_network"
        if self.status==403:return "dock_blocked"
        if self.stage in ("credentials","token","channel","subscription_list","subscription_create"):return "dock_"+self.stage
        return "dock_response"

def dock_step(stage,operation):
    try:return operation()
    except DockVerificationError:raise
    except urllib.error.HTTPError as error:
        code=error.code if type(error.code) is int and 400<=error.code<=599 else None
        # Do not read or expose arbitrary response text.
        if code==429:reason="rate_limit"
        elif code in (401,403):reason="authentication"
        elif code is not None:reason="http_"+str(code)
        else:reason="invalid_response"
        raise DockVerificationError(stage,reason,code) from None
    except (OSError,TimeoutError):
        raise DockVerificationError(stage,"network") from None
    except (ValueError,TypeError,KeyError,AttributeError):
        raise DockVerificationError(stage,"invalid_response") from None

def dock_items(data,stage):
    if not isinstance(data,dict) or not isinstance(data.get("data"),list) or not all(isinstance(item,dict) for item in data["data"]):
        raise DockVerificationError(stage)
    return data["data"]

def verify_dock_channel(platform,channel,creds):
    """Validate actual API access, including offline channels."""
    if platform=="youtube":
        if not creds.get("youtube_key"):raise ValueError("credentials")
        data=read_api("https://www.googleapis.com/youtube/v3/videos",
            {"part":"liveStreamingDetails","id":channel,"key":creds["youtube_key"]})
        if not any(r.get("id")==channel and r.get("liveStreamingDetails") for r in data.get("items",[])):
            raise ValueError("channel")
        return None,None
    if platform not in ("kick","twitch") or not creds.get(platform+"_client") or not creds.get(platform+"_secret"):
        if platform=="kick":raise DockVerificationError("credentials","authentication")
        raise ValueError("credentials")
    if platform=="twitch":
        data=oauth_read("twitch",creds,"https://api.twitch.tv/helix/users",{"login":channel})
        if not data or not any(r.get("login","").lower()==channel for r in data.get("data",[])):
            raise ValueError("channel")
        return None,None
    # Separate token acquisition from channel and subscription failures.
    token=dock_step("token",lambda:app_token("kick",creds))
    if not token:raise DockVerificationError("token","authentication")
    data=dock_step("channel",lambda:oauth_read("kick",creds,"https://api.kick.com/public/v1/channels",{"slug":channel}))
    items=[r for r in dock_items(data,"channel") if isinstance(r.get("slug"),str) and r["slug"].lower()==channel]
    if not items:raise DockVerificationError("channel","unavailable")
    bid=items[0].get("broadcaster_user_id")
    if type(bid) is not int or not 0<bid<2**63:raise DockVerificationError("channel")
    existing=dock_step("subscription_list",lambda:oauth_read("kick",creds,KICK_EVENTS,{"broadcaster_user_id":bid}))
    for item in dock_items(existing,"subscription_list"):
        sid=item.get("id")
        if item.get("event")=="chat.message.sent" and item.get("version")==1 and item.get("method")=="webhook" and item.get("broadcaster_user_id")==bid and valid_event_id(sid):
            return bid,sid
    token=dock_step("token",lambda:app_token("kick",creds))
    def create_subscription():
        req=urllib.request.Request(KICK_EVENTS,data=json.dumps({"broadcaster_user_id":bid,
            "events":[{"name":"chat.message.sent","version":1}],"method":"webhook"}).encode(),
            headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","Accept":"application/json"})
        with OPENER.open(req,timeout=8) as response:raw=response.read(65537)
        if len(raw)>65536:raise ValueError("subscription")
        return json.loads(raw)
    created=dock_step("subscription_create",create_subscription)
    for item in dock_items(created,"subscription_create"):
        if item.get("name")=="chat.message.sent" and item.get("version")==1 and not item.get("error") and valid_event_id(item.get("subscription_id")):
            return bid,item["subscription_id"]
    raise DockVerificationError("subscription_create","unavailable")

def valid_event_id(value):
    return isinstance(value,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}",value) is not None

def kick_public_key():
    global KEY_CACHE
    from cryptography.hazmat.primitives.serialization import load_pem_public_key
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
    with KEY_LOCK:
        now=time.monotonic()
        if KEY_CACHE[1] is not None and now-KEY_CACHE[0]<300:return KEY_CACHE[1]
        req=urllib.request.Request("https://api.kick.com/public/v1/public-key",headers={"Accept":"application/json"})
        with OPENER.open(req,timeout=4) as response:raw=response.read(65537)
        if len(raw)>65536:raise ValueError("key")
        pem=json.loads(raw)["data"]["public_key"] if raw.lstrip().startswith(b"{") else raw.decode()
        key=load_pem_public_key(pem.encode())
        if not isinstance(key,RSAPublicKey) or key.key_size<2048:raise ValueError("key")
        KEY_CACHE=(now,key)
        return key

def verify_kick_event(headers,body,now=None):
    import base64
    from datetime import datetime
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    mid=headers.get("Kick-Event-Message-Id","")
    stamp=headers.get("Kick-Event-Message-Timestamp","")
    sig=headers.get("Kick-Event-Signature","")
    if not valid_event_id(mid) or len(stamp)>64 or not 1<=len(sig)<=2048:return False
    try:
        dt=datetime.fromisoformat(stamp.replace("Z","+00:00"))
        if dt.tzinfo is None or abs((time.time() if now is None else now)-dt.timestamp())>600:return False
        key=kick_public_key()
        key.verify(base64.b64decode(sig,validate=True),(mid+"."+stamp+".").encode()+body,padding.PKCS1v15(),hashes.SHA256())
        return True
    except Exception:return False

def overlay_digest(token):return hashlib.sha256(token.encode()).hexdigest()

def init_audience(db):
    db.execute("""CREATE TABLE IF NOT EXISTS audience_channels(
        id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),platform TEXT NOT NULL,
        channel TEXT NOT NULL,UNIQUE(user_id,platform,channel))""")
    db.execute("""CREATE TABLE IF NOT EXISTS audience_credentials(
        user_id INTEGER NOT NULL REFERENCES users(id),name TEXT NOT NULL,value BLOB NOT NULL,
        PRIMARY KEY(user_id,name))""")
    db.execute("""CREATE TABLE IF NOT EXISTS audience_overlays(channel_id INTEGER PRIMARY KEY REFERENCES audience_channels(id) ON DELETE CASCADE, token_hash TEXT NOT NULL UNIQUE, token BLOB NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS audience_docks(
        channel_id INTEGER PRIMARY KEY REFERENCES audience_channels(id) ON DELETE CASCADE,
        token_hash TEXT NOT NULL UNIQUE, token BLOB NOT NULL, verified INTEGER NOT NULL,
        broadcaster INTEGER, subscription TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS audience_dock_subscription ON audience_docks(subscription)")
    db.execute("""CREATE TABLE IF NOT EXISTS audience_shared_kick(
        id INTEGER PRIMARY KEY CHECK(id=1),enabled INTEGER NOT NULL,
        client BLOB NOT NULL,secret BLOB NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS audience_shared_docks(
        channel_id INTEGER PRIMARY KEY REFERENCES audience_docks(channel_id) ON DELETE CASCADE)""")
    db.execute("""CREATE TABLE IF NOT EXISTS audience_dock_messages(
        channel_id INTEGER NOT NULL REFERENCES audience_docks(channel_id) ON DELETE CASCADE,
        event_id TEXT NOT NULL, sender TEXT NOT NULL, content TEXT NOT NULL, received INTEGER NOT NULL,
        PRIMARY KEY(channel_id,event_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS audience_dock_attempts(
        user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, attempted INTEGER NOT NULL, nonce TEXT NOT NULL)""")

def shared_kick_config(db):
    row=db.execute("SELECT enabled,client,secret FROM audience_shared_kick WHERE id=1").fetchone()
    if not row:return False,{}
    creds={"kick_client":bytes(row["client"]),"kick_secret":bytes(row["secret"])}
    return bool(row["enabled"] and all(creds.values())),creds

def effective_credentials(db,uid,platform):
    own={r["name"]:bytes(r["value"]) for r in db.execute(
        "SELECT name,value FROM audience_credentials WHERE user_id=?",(uid,)) if r["name"].startswith(platform+"_")}
    if platform=="kick" and not (own.get("kick_client") and own.get("kick_secret")):
        enabled,shared=shared_kick_config(db)
        if enabled:return "shared",shared
    return "own",own

def parse_channel(raw):
    if not isinstance(raw,str) or len(raw)>500 or any(ord(c)<33 for c in raw):raise ValueError("invalid URL")
    u=urlsplit(raw)
    if u.scheme!="https" or u.username or u.password or u.port is not None or u.fragment:raise ValueError("HTTPS channel required")
    host=u.hostname
    parts=u.path.strip("/").split("/")
    if host in ("youtube.com","www.youtube.com","m.youtube.com","youtu.be"):
        if host=="youtu.be" and len(parts)==1:channel=parts[0]
        elif parts==["watch"]:channel=parse_qs(u.query).get("v",[""])[0]
        elif len(parts)==2 and parts[0] in ("live","embed"):channel=parts[1]
        else:raise ValueError("use the live video URL, not a channel home")
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}",channel):raise ValueError("invalid video")
        return "youtube",channel
    if host in ("kick.com","www.kick.com") and len(parts)==3 and parts[0]=="popout" and parts[2]=="chat":
        if u.query:raise ValueError("invalid chat URL")
        parts=[parts[1]]
    if host in ("twitch.tv","www.twitch.tv","kick.com","www.kick.com") and len(parts)==1:
        channel=parts[0].lower()
        platform="twitch" if host.endswith("twitch.tv") else "kick"
        if not re.fullmatch(r"[a-z0-9_]{1,25}" if platform=="twitch" else r"[a-z0-9_-]{1,25}",channel):raise ValueError("invalid channel")
        if channel in ("directory","videos","settings","login","search","subscriptions","dashboard"):raise ValueError("invalid channel")
        return platform,channel
    if host in ("aparat.com","www.aparat.com") and (len(parts)==1 or len(parts)==2 and parts[1]=="live" or len(parts)==3 and parts[1:]==["live","cockpit"]):
        channel=parts[0]
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}",channel):raise ValueError("invalid channel")
        return "aparat",channel
    raise ValueError("unsupported platform URL")

def public_links(platform,channel,domain):
    # The stored channel was validated; never embed an arbitrary URL.
    if platform=="youtube":
        return ("https://www.youtube.com/watch?"+urlencode({"v":channel}),
                "https://www.youtube.com/live_chat?"+urlencode({"v":channel,"embed_domain":domain}))
    if platform=="twitch":
        return ("https://www.twitch.tv/"+channel,
                "https://www.twitch.tv/embed/"+channel+"/chat?"+urlencode({"parent":domain}))
    if platform=="aparat":return "https://www.aparat.com/"+channel+"/live",None
    return "https://kick.com/"+channel,None

def dock_link(platform,channel,domain):
    if platform=="kick":return "https://kick.com/popout/"+channel+"/chat"
    if platform=="aparat":return "https://www.aparat.com/"+channel+"/live/cockpit"
    return public_links(platform,channel,domain)[1]

def read_api(base,params,headers=None):
    req=urllib.request.Request(base+"?"+urlencode(params),headers={"Accept":"application/json",**(headers or {})})
    with OPENER.open(req,timeout=4) as response:
        raw=response.read(1024*1024+1)
    if len(raw)>1024*1024:raise ValueError("oversized response")
    return json.loads(raw)

def as_count(n):
    if isinstance(n,str) and re.fullmatch(r"[0-9]{1,15}",n):n=int(n)
    return n if type(n) is int and 0<=n<10**15 else None

def measure(platform,channel,creds):
    if platform=="youtube":
        if not creds.get("youtube_key"):return {"state":"unconfigured","viewers":None}
        data=read_api("https://www.googleapis.com/youtube/v3/videos",{"part":"liveStreamingDetails","id":channel,"key":creds["youtube_key"]})
        items=data.get("items",[])
        if not items:return {"state":"unavailable","viewers":None}
        d=items[0].get("liveStreamingDetails",{})
        if d.get("actualEndTime"):return {"state":"offline","viewers":0}
        if not d.get("actualStartTime"):return {"state":"waiting","viewers":None}
        return {"state":"live","viewers":as_count(d.get("concurrentViewers"))}
    if platform=="twitch":
        if not creds.get("twitch_client"):return {"state":"unconfigured","viewers":None}
        data=oauth_read("twitch",creds,"https://api.twitch.tv/helix/streams",{"user_login":channel})
        if data is None:return {"state":"unconfigured","viewers":None}
        if "data" not in data:raise ValueError("invalid response")
        items=data["data"]
        if not items:return {"state":"offline","viewers":0}
        return {"state":"live","viewers":as_count(items[0].get("viewer_count"))}
    if platform=="kick":
        data=oauth_read("kick",creds,"https://api.kick.com/public/v1/channels",{"slug":channel})
        if data is None:return {"state":"unconfigured","viewers":None}
        items=data.get("data",[])
        if not items:return {"state":"unavailable","viewers":None}
        d=items[0].get("stream") or {}
        if d.get("is_live") is False:return {"state":"offline","viewers":0}
        if d.get("is_live") is not True:return {"state":"unavailable","viewers":None}
        n=as_count(d.get("viewer_count"))
        # A zero can indicate hidden viewer count on Kick; don't misrepresent it as measured zero.
        return {"state":"live","viewers":n if n else None}
    if platform=="aparat":return {"state":"unsupported","viewers":None}
    return {"state":"unavailable","viewers":None}

def install_audience(app,connect,box):
    @app.get("/audience")
    def audience():
        uid=g.user["id"]
        domain=request.host.split(":")[0].lower()
        if not re.fullmatch(r"[a-z0-9.-]{1,253}",domain):abort(400)
        with connect() as db:
            rows=[dict(r) for r in db.execute("SELECT id,platform,channel FROM audience_channels WHERE user_id=? ORDER BY id",(uid,))]
            configured={r[0] for r in db.execute("SELECT name FROM audience_credentials WHERE user_id=?",(uid,))}
            shared_kick,shared_values=shared_kick_config(db)
            shared_saved=bool(shared_values and all(shared_values.values()))
            docks={r["channel_id"]:r["token"] for r in db.execute("SELECT d.channel_id,d.token FROM audience_docks d JOIN audience_channels c ON c.id=d.channel_id WHERE c.user_id=?",(uid,))}
            overlays={r["channel_id"]:r["token"] for r in db.execute("SELECT o.channel_id,o.token FROM audience_overlays o JOIN audience_channels c ON c.id=o.channel_id WHERE c.user_id=?",(uid,))}
        for row in rows:
            row["watch"],row["chat"]=public_links(row["platform"],row["channel"],domain)
            dock_token=box.decrypt(docks[row["id"]]).decode() if row["id"] in docks else None
            row["combined"]=url_for("obs_dock",token=dock_token,_external=True,_scheme="https") if dock_token else None
            token=box.decrypt(overlays[row["id"]]).decode() if row["id"] in overlays else None
            row["overlay"]=url_for("obs_viewers",token=token,_external=True,_scheme="https") if token else None
            row["dock"]=(url_for("obs_chat",token=token,_external=True,_scheme="https") if token else None) if row["platform"] in ("youtube","twitch") else dock_link(row["platform"],row["channel"],domain)
            if row["platform"]=="kick":
                row["official_dock"]=dock_link("kick",row["channel"],domain)
                # Same verified, revocable read-only credential as the combined dock.
                row["dock"]=url_for("obs_dock_chat",token=dock_token,_external=True,_scheme="https") if dock_token else None
                row["chat"]=url_for("obs_dock_chat",token=dock_token,lang=g.lang) if dock_token else None
        return render_template("audience.html",page="audience",rows=rows,configured=configured,
            kick_webhook=url_for("kick_chat_webhook",_external=True,_scheme="https"),
            shared_kick=shared_kick,shared_saved=shared_saved,can_manage_shared=g.user["role"]=="owner")

    @app.post("/audience/shared-kick")
    def audience_shared_kick():
        if g.user["role"]!="owner":abort(403)
        values={k:request.form.get(k,"").strip() for k in ("kick_client","kick_secret")}
        if any(v and not re.fullmatch(r"[A-Za-z0-9._~+/-]{1,2048}={0,2}",v) for v in values.values()):abort(400)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            was_enabled,old=shared_kick_config(db)
            enabled=request.form.get("enabled")=="1"
            clear=request.form.get("clear")=="yes"
            new={k:(b"" if clear else box.encrypt(v.encode()) if v else old.get(k,b"")) for k,v in values.items()}
            if enabled and not all(new.values()):abort(400)
            if new!=old or enabled!=was_enabled:
                # A rotated/disabled central app revokes only docks created with it.
                db.execute("DELETE FROM audience_docks WHERE channel_id IN (SELECT channel_id FROM audience_shared_docks)")
                db.execute("INSERT INTO audience_shared_kick VALUES (1,?,?,?) ON CONFLICT(id) DO UPDATE SET enabled=excluded.enabled,client=excluded.client,secret=excluded.secret",(int(enabled),new["kick_client"],new["kick_secret"]))
        return redirect(url_for("audience",notice="saved"),303)
    @app.post("/audience/add")
    def audience_add():
        try:platform,channel=parse_channel(request.form.get("url","").strip())
        except ValueError:return form_failure(400,"audience_invalid",url_for("audience",notice="invalid"))
        uid=g.user["id"]
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM audience_channels WHERE user_id=?",(uid,)).fetchone()[0]>=(20 if g.admin else 5):
                return form_failure(409,"audience_limit",url_for("audience",notice="limit"))
            db.execute("INSERT OR IGNORE INTO audience_channels(user_id,platform,channel) VALUES (?,?,?)",(uid,platform,channel))
            cid=db.execute("SELECT id FROM audience_channels WHERE user_id=? AND platform=? AND channel=?",(uid,platform,channel)).fetchone()[0]
            source,_=effective_credentials(db,uid,platform)
            auto=platform=="kick" and source=="shared" and not db.execute("SELECT 1 FROM audience_docks WHERE channel_id=?",(cid,)).fetchone()
        if auto:return verify_and_create_dock(cid,uid)
        return redirect(url_for("audience"),303)
    @app.post("/audience/<int:cid>/remove")
    def audience_remove(cid):
        with connect() as db:
            db.execute("DELETE FROM audience_docks WHERE channel_id IN (SELECT id FROM audience_channels WHERE id=? AND user_id=?)",(cid,g.user["id"]))
            db.execute("DELETE FROM audience_overlays WHERE channel_id IN (SELECT id FROM audience_channels WHERE id=? AND user_id=?)",(cid,g.user["id"]))
            db.execute("DELETE FROM audience_channels WHERE id=? AND user_id=?",(cid,g.user["id"]))
        return redirect(url_for("audience"),303)
    @app.post("/audience/credentials")
    def audience_credentials():
        uid=g.user["id"]
        values={k:request.form.get(k,"").strip() for k in CREDENTIALS}
        if any(v and not re.fullmatch(r"[A-Za-z0-9._~+/-]{1,2048}={0,2}",v) for v in values.values()):abort(400)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for k,v in values.items():
                if v or request.form.get("clear_"+k)=="yes":
                    provider=k.split("_",1)[0]
                    db.execute("DELETE FROM audience_docks WHERE channel_id IN (SELECT id FROM audience_channels WHERE user_id=? AND platform=?)",(uid,provider))
                if request.form.get("clear_"+k)=="yes":db.execute("DELETE FROM audience_credentials WHERE user_id=? AND name=?",(uid,k))
                elif v:db.execute("INSERT INTO audience_credentials VALUES (?,?,?) ON CONFLICT(user_id,name) DO UPDATE SET value=excluded.value",(uid,k,box.encrypt(v.encode())))
        with LOCK:
            for k in list(CACHE):
                if k[0]==uid:CACHE.pop(k,None)
        return redirect(url_for("audience",notice="saved"),303)
    @app.post("/audience/<int:cid>/overlay")
    def audience_overlay(cid):
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT platform FROM audience_channels WHERE id=? AND user_id=?",(cid,g.user["id"])).fetchone()
            if not row:abort(404)
            if row["platform"]=="aparat":abort(400)
            if request.form.get("action")=="revoke":
                db.execute("DELETE FROM audience_overlays WHERE channel_id=?",(cid,))
            else:
                token=secrets.token_urlsafe(32)
                db.execute("INSERT INTO audience_overlays VALUES (?,?,?) ON CONFLICT(channel_id) DO UPDATE SET token_hash=excluded.token_hash,token=excluded.token",(cid,overlay_digest(token),box.encrypt(token.encode())))
        return redirect(url_for("audience"),303)
    @app.post("/audience/<int:cid>/dock")
    def audience_dock(cid):
        uid=g.user["id"]
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT platform,channel FROM audience_channels WHERE id=? AND user_id=?",(cid,uid)).fetchone()
            if not row:abort(404)
            if request.form.get("action")=="revoke":
                db.execute("DELETE FROM audience_dock_attempts WHERE user_id=?",(uid,))
                db.execute("DELETE FROM audience_docks WHERE channel_id=?",(cid,))
                return redirect(url_for("audience",notice="dock_revoked"),303)
            if request.form.get("action")!="verify" or row["platform"] not in ("kick","twitch","youtube"):abort(400)
        return verify_and_create_dock(cid,uid)

    def verify_and_create_dock(cid,uid):
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT platform,channel FROM audience_channels WHERE id=? AND user_id=?",(cid,uid)).fetchone()
            if not row:abort(404)
            if row["platform"] not in ("kick","twitch","youtube"):abort(400)
            now=int(time.time())
            old=db.execute("SELECT attempted FROM audience_dock_attempts WHERE user_id=?",(uid,)).fetchone()
            if old and now-old[0]<10:return form_failure(429,"dock_busy",url_for("audience",notice="dock_busy"))
            nonce=secrets.token_urlsafe(24)
            db.execute("INSERT INTO audience_dock_attempts VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET attempted=excluded.attempted,nonce=excluded.nonce",(uid,now,nonce))
            source,encrypted=effective_credentials(db,uid,row["platform"])
        if not SLOTS.acquire(blocking=False):return form_failure(429,"dock_busy",url_for("audience",notice="dock_busy"))
        try:
            creds={k:box.decrypt(v).decode() for k,v in encrypted.items()}
            bid,subscription=verify_dock_channel(row["platform"],row["channel"],creds)
        except DockVerificationError as error:
            from diagnostics import LOCAL
            LOCAL.add("audience_verification_failed",platform=row["platform"],reason=error.reason,
                      api_stage=error.stage,status=error.status)
            return form_failure(400,error.notice,url_for("audience",notice=error.notice))
        except Exception:
            from diagnostics import LOCAL
            LOCAL.add("audience_verification_failed",platform=row["platform"],reason="unknown",api_stage="unknown")
            return form_failure(400,"dock_failed",url_for("audience",notice="dock_failed"))
        finally:SLOTS.release()
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            latest_source,latest=effective_credentials(db,uid,row["platform"])
            attempt=db.execute("SELECT nonce FROM audience_dock_attempts WHERE user_id=?",(uid,)).fetchone()
            if not attempt or attempt[0]!=nonce or latest_source!=source or latest!=encrypted or not db.execute("SELECT 1 FROM audience_channels WHERE id=? AND user_id=? AND platform=? AND channel=?",(cid,uid,row["platform"],row["channel"])).fetchone():
                return form_failure(400,"dock_failed",url_for("audience",notice="dock_failed"))
            token=secrets.token_urlsafe(32)
            db.execute("DELETE FROM audience_docks WHERE channel_id=?",(cid,))
            db.execute("INSERT INTO audience_docks VALUES (?,?,?,?,?,?)",(cid,overlay_digest(token),box.encrypt(token.encode()),int(time.time()),bid,subscription))
            if source=="shared":db.execute("INSERT INTO audience_shared_docks VALUES (?)",(cid,))
        return redirect(url_for("audience",notice="dock_ready"),303)

    def dock_row(token):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):abort(404,description="dock_link_invalid")
        with connect() as db:
            row=db.execute("""SELECT c.id,c.user_id,c.platform,c.channel,d.subscription
                FROM audience_docks d JOIN audience_channels c ON c.id=d.channel_id
                JOIN users u ON u.id=c.user_id WHERE d.token_hash=?""",(overlay_digest(token),)).fetchone()
        if not row:abort(404,description="dock_link_invalid")
        return row

    @app.get("/obs/dock/<token>",strict_slashes=False)
    def obs_dock(token):
        row=dock_row(token)
        domain=request.host.split(":")[0].lower()
        if not re.fullmatch(r"[a-z0-9.-]{1,253}",domain):abort(400)
        _,chat=public_links(row["platform"],row["channel"],domain)
        return render_template("obs_dock.html",platform=row["platform"],channel=row["channel"],
            chat=chat,chat_link=dock_link(row["platform"],row["channel"],domain),
            status_url=url_for("obs_dock_status",token=token),messages_url=url_for("obs_dock_messages",token=token),chat_only=False)

    @app.get("/obs/dock/<token>/chat",strict_slashes=False)
    def obs_dock_chat(token):
        row=dock_row(token)
        if row["platform"]!="kick":abort(404)
        return render_template("obs_dock.html",platform="kick",channel=row["channel"],chat=None,
            chat_link=dock_link("kick",row["channel"],""),status_url="",
            messages_url=url_for("obs_dock_messages",token=token),chat_only=True)

    @app.get("/api/obs/dock/<token>",strict_slashes=False)
    def obs_dock_status(token):
        row=dock_row(token)
        return status(row["user_id"],row["id"])

    @app.get("/api/obs/dock/<token>/messages",strict_slashes=False)
    def obs_dock_messages(token):
        row=dock_row(token)
        with connect() as db:
            messages=[dict(r) for r in db.execute("""SELECT event_id,sender,content,received
                FROM audience_dock_messages WHERE channel_id=? AND received>=?
                ORDER BY received DESC,rowid DESC LIMIT 100""",(row["id"],int(time.time())-3600))]
        return jsonify(messages=list(reversed(messages)))

    @app.post("/api/audience/kick-webhook")
    def kick_chat_webhook():
        if request.headers.get("Kick-Event-Type")!="chat.message.sent" or request.headers.get("Kick-Event-Version")!="1":abort(400)
        sid=request.headers.get("Kick-Event-Subscription-Id","")
        if not valid_event_id(sid):abort(400)
        with connect() as db:
            if not db.execute("SELECT 1 FROM audience_docks WHERE subscription=?",(sid,)).fetchone():
                return "",204
        body=request.get_data(cache=False)
        if not verify_kick_event(request.headers,body):abort(403)
        try:
            event=json.loads(body)
            bid=event["broadcaster"]["user_id"];slug=event["broadcaster"]["channel_slug"]
            mid=event["message_id"];sender=event["sender"]["username"];content=event["content"]
            if type(bid) is not int or not 0<bid<2**63 or not valid_event_id(mid) or not isinstance(slug,str) or not isinstance(sender,str) or not isinstance(content,str):raise ValueError()
        except (ValueError,TypeError,KeyError):abort(400)
        now=int(time.time())
        with connect() as db:
            rows=db.execute("""SELECT d.channel_id FROM audience_docks d JOIN audience_channels c ON c.id=d.channel_id
                WHERE d.subscription=? AND d.broadcaster=? AND c.platform='kick' AND c.channel=?""",(sid,bid,slug.lower())).fetchall()
            for row in rows:
                cid=row[0]
                db.execute("INSERT OR IGNORE INTO audience_dock_messages VALUES (?,?,?,?,?)",(cid,mid,sender[:80],content[:2000],now))
                db.execute("""DELETE FROM audience_dock_messages WHERE channel_id=? AND
                    (received<? OR rowid NOT IN (SELECT rowid FROM audience_dock_messages WHERE channel_id=? ORDER BY received DESC,rowid DESC LIMIT 100))""",(cid,now-3600,cid))
        return "",204

    def overlay_row(token):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):abort(404)
        with connect() as db:
            row=db.execute("SELECT c.id,c.user_id,c.platform,c.channel FROM audience_overlays o JOIN audience_channels c ON c.id=o.channel_id WHERE o.token_hash=?",(overlay_digest(token),)).fetchone()
        if not row:abort(404)
        return row
    @app.get("/obs/viewers/<token>")
    def obs_viewers(token):
        row=overlay_row(token)
        return render_template("obs_viewers.html",platform=row["platform"],channel=row["channel"],status_url=url_for("obs_viewers_status",token=token))
    @app.get("/obs/chat/<token>")
    def obs_chat(token):
        row=overlay_row(token)
        domain=request.host.split(":")[0].lower()
        if not re.fullmatch(r"[a-z0-9.-]{1,253}",domain):abort(400)
        _,chat=public_links(row["platform"],row["channel"],domain)
        if not chat:abort(404)
        return render_template("obs_chat.html",chat=chat,platform=row["platform"])
    @app.get("/api/obs/viewers/<token>")
    def obs_viewers_status(token):
        row=overlay_row(token)
        return status(row["user_id"],row["id"])
    @app.get("/api/audience/<int:cid>")
    def audience_status(cid):
        return status(g.user["id"],cid)
    def status(uid,cid):
        with connect() as db:
            row=db.execute("SELECT platform,channel FROM audience_channels WHERE id=? AND user_id=?",(cid,uid)).fetchone()
            if not row:abort(404)
            _,encrypted=effective_credentials(db,uid,row["platform"])
        # Including the credential ciphertext in the key avoids stale results after credential rotation.
        import hashlib
        version=hashlib.sha256(b"".join(k.encode()+b"\0"+v for k,v in sorted(encrypted.items()))).hexdigest()
        key=(uid,cid,row["platform"],row["channel"],version);now=time.monotonic()
        with LOCK:
            old=CACHE.get(key)
            if old and now-old[0]<60:return jsonify(old[1])
            if key in PENDING:return jsonify(state="busy",viewers=None)
            if not SLOTS.acquire(blocking=False):return jsonify(state="busy",viewers=None)
            PENDING.add(key)
        try:
            creds={k:box.decrypt(v).decode() for k,v in encrypted.items()}
            result=measure(row["platform"],row["channel"],creds)
        except urllib.error.HTTPError as error:
            result={"state":"auth_error" if error.code in (400,401,403) else "rate_limit" if error.code==429 else "unavailable","viewers":None}
        except Exception:
            # Never include upstream error bodies, keys, or stream metadata in logs/responses.
            result={"state":"unavailable","viewers":None}
        finally:
            SLOTS.release()
        result["updated"]=int(time.time())
        with LOCK:
            CACHE[key]=(time.monotonic(),result);CACHE.move_to_end(key)
            PENDING.discard(key)
            while len(CACHE)>512:CACHE.popitem(last=False)
        return jsonify(result)
