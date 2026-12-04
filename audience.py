"""Read-only audience monitoring using fixed official API hosts. No scraping or viewer generation."""
import re,time,json,threading,urllib.request
from urllib.parse import urlsplit,parse_qs,urlencode
from collections import OrderedDict
from flask import abort,g,render_template,request,redirect,url_for,jsonify
from telegram_bot import NoRedirect

OPENER=urllib.request.build_opener(NoRedirect())
CACHE=OrderedDict()
LOCK=threading.Lock()
SLOTS=threading.BoundedSemaphore(2)
PENDING=set()
CREDENTIALS=("youtube_key","twitch_client","twitch_token","kick_token")
def init_audience(db):
    db.execute("""CREATE TABLE IF NOT EXISTS audience_channels(
        id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),platform TEXT NOT NULL,
        channel TEXT NOT NULL,UNIQUE(user_id,platform,channel))""")
    db.execute("""CREATE TABLE IF NOT EXISTS audience_credentials(
        user_id INTEGER NOT NULL REFERENCES users(id),name TEXT NOT NULL,value BLOB NOT NULL,
        PRIMARY KEY(user_id,name))""")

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
    raise ValueError("unsupported platform URL")

def public_links(platform,channel,domain):
    # The stored channel was validated; never embed an arbitrary URL.
    if platform=="youtube":
        return ("https://www.youtube.com/watch?"+urlencode({"v":channel}),
                "https://www.youtube.com/live_chat?"+urlencode({"v":channel,"embed_domain":domain}))
    if platform=="twitch":
        return ("https://www.twitch.tv/"+channel,
                "https://www.twitch.tv/embed/"+channel+"/chat?"+urlencode({"parent":domain}))
    return "https://kick.com/"+channel,None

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
        if not creds.get("twitch_client") or not creds.get("twitch_token"):return {"state":"unconfigured","viewers":None}
        data=read_api("https://api.twitch.tv/helix/streams",{"user_login":channel},{"Client-Id":creds["twitch_client"],"Authorization":"Bearer "+creds["twitch_token"]})
        if "data" not in data:raise ValueError("invalid response")
        items=data["data"]
        if not items:return {"state":"offline","viewers":0}
        return {"state":"live","viewers":as_count(items[0].get("viewer_count"))}
    if platform=="kick":
        if not creds.get("kick_token"):return {"state":"unconfigured","viewers":None}
        data=read_api("https://api.kick.com/public/v1/channels",{"slug":channel},{"Authorization":"Bearer "+creds["kick_token"]})
        items=data.get("data",[])
        if not items:return {"state":"unavailable","viewers":None}
        d=items[0].get("stream") or {}
        if d.get("is_live") is False:return {"state":"offline","viewers":0}
        if d.get("is_live") is not True:return {"state":"unavailable","viewers":None}
        n=as_count(d.get("viewer_count"))
        # A zero can indicate hidden viewer count on Kick; don't misrepresent it as measured zero.
        return {"state":"live","viewers":n if n else None}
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
        for row in rows:
            row["watch"],row["chat"]=public_links(row["platform"],row["channel"],domain)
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
        with connect() as db:db.execute("DELETE FROM audience_channels WHERE id=? AND user_id=?",(cid,g.user["id"]))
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
    @app.get("/api/audience/<int:cid>")
    def audience_status(cid):
        uid=g.user["id"]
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
