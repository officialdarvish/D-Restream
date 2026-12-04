"""Read-only audience monitoring using fixed official API hosts. No scraping or viewer generation."""
import re,time,json,threading,urllib.request,urllib.error,secrets,hashlib
from urllib.parse import urlsplit,parse_qs,urlencode
from collections import OrderedDict
from flask import abort,g,render_template,request,redirect,url_for,jsonify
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
def overlay_digest(token):return hashlib.sha256(token.encode()).hexdigest()

def init_audience(db):
    db.execute("""CREATE TABLE IF NOT EXISTS audience_channels(
        id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),platform TEXT NOT NULL,
        channel TEXT NOT NULL,UNIQUE(user_id,platform,channel))""")
    db.execute("""CREATE TABLE IF NOT EXISTS audience_credentials(
        user_id INTEGER NOT NULL REFERENCES users(id),name TEXT NOT NULL,value BLOB NOT NULL,
        PRIMARY KEY(user_id,name))""")
    db.execute("""CREATE TABLE IF NOT EXISTS audience_overlays(channel_id INTEGER PRIMARY KEY REFERENCES audience_channels(id) ON DELETE CASCADE, token_hash TEXT NOT NULL UNIQUE, token BLOB NOT NULL)""")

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
            overlays={r["channel_id"]:r["token"] for r in db.execute("SELECT o.channel_id,o.token FROM audience_overlays o JOIN audience_channels c ON c.id=o.channel_id WHERE c.user_id=?",(uid,))}
        for row in rows:
            row["watch"],row["chat"]=public_links(row["platform"],row["channel"],domain)
            token=box.decrypt(overlays[row["id"]]).decode() if row["id"] in overlays else None
            row["overlay"]=url_for("obs_viewers",token=token,_external=True,_scheme="https") if token else None
            row["dock"]=(url_for("obs_chat",token=token,_external=True,_scheme="https") if token else None) if row["platform"] in ("youtube","twitch") else dock_link(row["platform"],row["channel"],domain)
        return render_template("audience.html",page="audience",rows=rows,configured=configured)
    @app.post("/audience/add")
    def audience_add():
        try:platform,channel=parse_channel(request.form.get("url","").strip())
        except ValueError:return redirect(url_for("audience",notice="invalid"),303)
        uid=g.user["id"]
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM audience_channels WHERE user_id=?",(uid,)).fetchone()[0]>=(20 if g.admin else 5):
                return redirect(url_for("audience",notice="limit"),303)
            db.execute("INSERT OR IGNORE INTO audience_channels(user_id,platform,channel) VALUES (?,?,?)",(uid,platform,channel))
        return redirect(url_for("audience"),303)
    @app.post("/audience/<int:cid>/remove")
    def audience_remove(cid):
        with connect() as db:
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
            encrypted=db.execute("SELECT name,value FROM audience_credentials WHERE user_id=?",(uid,)).fetchall()
        # Including the credential ciphertext in the key avoids stale results after credential rotation.
        import hashlib
        version=hashlib.sha256(b"".join(sorted(bytes(r["value"]) for r in encrypted))).hexdigest()
        key=(uid,cid,row["platform"],row["channel"],version);now=time.monotonic()
        with LOCK:
            old=CACHE.get(key)
            if old and now-old[0]<60:return jsonify(old[1])
            if key in PENDING:return jsonify(state="busy",viewers=None)
            if not SLOTS.acquire(blocking=False):return jsonify(state="busy",viewers=None)
            PENDING.add(key)
        try:
            creds={r["name"]:box.decrypt(r["value"]).decode() for r in encrypted}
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
