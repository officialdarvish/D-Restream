"""Account portal and authenticated node telemetry. Broadcasting remains admin-only."""
import calendar
import sqlite3
import unicodedata
import jdatetime
import hashlib
import hmac
import math
import re
import secrets
import time
from datetime import date, datetime, timezone
from flask import abort, g, jsonify, make_response, redirect, render_template, request, url_for
from error_notices import form_failure
from public_site import PUBLIC_ENDPOINTS, public_root, landing, selected_plan
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from itsdangerous import URLSafeTimedSerializer, BadSignature

PH = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
DUMMY = PH.hash(secrets.token_hex(32))
SESSION_AGE = 43200
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

FA_MONTHS = ("فروردین","اردیبهشت","خرداد","تیر","مرداد","شهریور","مهر","آبان","آذر","دی","بهمن","اسفند")
EN_MONTHS = ("January","February","March","April","May","June","July","August","September","October","November","December")

def local_digits(value, lang):
    return str(value).translate(DIGITS)

def birth_options(lang):
    today=date.today()
    if lang=="fa":
        first=jdatetime.date.fromgregorian(date=date(1900,1,1)).year
        last=jdatetime.date.fromgregorian(date=today).year
        return [(y,jdatetime.date(y,1,1).isleap()) for y in range(last,first-1,-1)],FA_MONTHS
    return [(y,calendar.isleap(y)) for y in range(today.year,1899,-1)],EN_MONTHS

def parse_birth(year, month, day, lang, today=None):
    if lang not in ("fa","en"):
        raise ValueError("Invalid calendar")
    parts=[str(x).translate(DIGITS) for x in (year,month,day)]
    if not all(re.fullmatch(r"[0-9]{1,4}",x) for x in parts):
        raise ValueError("Invalid date")
    y,m,d=map(int,parts)
    if lang=="fa":
        if not 1278<=y<=1500: raise ValueError("Invalid year")
        result=jdatetime.date(y,m,d).togregorian()
    else:
        result=date(y,m,d)
    if not date(1900,1,1)<=result<(today or date.today()):
        raise ValueError("Date outside allowed range")
    return result

def display_birth(value, lang):
    d=date.fromisoformat(value)
    if lang=="fa":
        j=jdatetime.date.fromgregorian(date=d)
        return local_digits(f"{j.year:04d}/{j.month:02d}/{j.day:02d}",lang)
    return d.isoformat()

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

OWNER_USERNAME = "Darvish"

def username_valid(value):
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{2,23}",value)
                and value.lower() not in ("admin","darvish")
                and not re.fullmatch(r"user_[0-9]+",value,re.I))

def init_portal(db, initial_password):
    db.execute("PRAGMA secure_delete=ON")
    db.execute("BEGIN IMMEDIATE")
    old={r["name"] for r in db.execute("PRAGMA table_info(users)")}
    schema="""(
        id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL COLLATE NOCASE UNIQUE,
        first_name TEXT NOT NULL, last_name TEXT NOT NULL, birth_date TEXT,
        email TEXT UNIQUE, password_hash TEXT NOT NULL, created INTEGER NOT NULL,
        preferred_node INTEGER, role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('owner','admin','user')),
        needs_password INTEGER NOT NULL DEFAULT 0,
        CHECK(role='owner' OR (email IS NOT NULL AND birth_date IS NOT NULL)))"""
    if "national_id" in old or (old and "username" not in old):
        db.execute("DROP TABLE IF EXISTS web_sessions")
        db.execute("CREATE TABLE users_v6 "+schema)
        db.execute("""INSERT INTO users_v6(id,username,first_name,last_name,birth_date,email,password_hash,created,preferred_node,role)
                      SELECT id,'user_'||id,first_name,last_name,birth_date,email,password_hash,created,preferred_node,'user' FROM users""")
        db.execute("DROP TABLE users")
        db.execute("ALTER TABLE users_v6 RENAME TO users")
    else:
        db.execute("CREATE TABLE IF NOT EXISTS users "+schema)
    # Monetary values are stored as integer tomans, never floating point or rials.
    user_columns={r["name"] for r in db.execute("PRAGMA table_info(users)")}
    for name,decl in (("wallet_toman","INTEGER NOT NULL DEFAULT 0 CHECK(wallet_toman>=0)"),
                      ("subscription_start","INTEGER"),("subscription_end","INTEGER")):
        if name not in user_columns:
            db.execute("ALTER TABLE users ADD COLUMN "+name+" "+decl)
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS single_owner ON users(role) WHERE role='owner'")
    if not db.execute("SELECT id FROM users WHERE role='owner'").fetchone():
        db.execute("""INSERT INTO users(username,first_name,last_name,password_hash,created,role,needs_password)
                      VALUES (?,?,?,?,?,'owner',1)""",(OWNER_USERNAME,"Darvish","",PH.hash(initial_password),int(time.time())))
    db.execute("""CREATE TABLE IF NOT EXISTS web_sessions (
        token_hash TEXT PRIMARY KEY, user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
        is_admin INTEGER NOT NULL CHECK(is_admin IN (0,1)), csrf TEXT NOT NULL,
        expires INTEGER NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS web_session_expiry ON web_sessions(expires)")
    db.execute("""CREATE TABLE IF NOT EXISTS auth_limits (
        bucket TEXT PRIMARY KEY, count INTEGER NOT NULL, expires INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS nodes (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, region TEXT NOT NULL,
        capacity REAL NOT NULL, token_hash TEXT NOT NULL, last_seen INTEGER,
        rx REAL, tx REAL, cpu REAL, ram REAL, maintenance INTEGER NOT NULL DEFAULT 0)""")

def install_portal(app, connect, box, password, csrf_secret):
    serializer = URLSafeTimedSerializer(csrf_secret, salt="drestream-guest")
    public = {"miniapp_shell", "miniapp_overview", "login", "register", "static", "node_heartbeat", "check_username","cluster_enroll","cluster_poll","cluster_domain","cluster_remove"}
    user_routes = {"site_order_review","platform_chat","platform_chat_add","platform_chat_change","customer_output_status","media_usage","telegram_link","telegram_code","telegram_unlink","transactions","card_order","card_detail","card_cancel","subscriptions","traffic_shop","home", "profile", "servers", "node_status", "choose_node", "logout", "static","my_stream","user_destinations","allocate_stream","release_stream","stream_destination","stream_destination_change"}
    common_nav=[("home","▦","داشبورد","Dashboard"),("servers","◉","سرورها","Servers")]
    user_nav=common_nav+[("user_destinations","↗","مقصدها","Destinations"),("my_stream","◉","اطلاعات ری‌استریم","Restream information"),("platform_chat","◉","چت پلتفرم","Platform chat"),("subscriptions","◇","خرید اشتراک","Subscriptions"),("traffic_shop","↕","شارژ حجم","Traffic packages"),("telegram_link","↗","اتصال تلگرام","Telegram connection"),("transactions","≡","تاریخچه تراکنش‌ها","Transaction history"),("profile","○","حساب کاربری","Account")]
    admin_nav=common_nav+[("destinations","↗","مقصدها","Destinations"),("platform_chat","◉","چت پلتفرم","Platform chat"),("telegram_link","↗","اتصال تلگرام","Telegram connection"),("transactions","≡","تاریخچه تراکنش‌ها","Transaction history"),("billing_admin","▤","مدیریت مالی","Financial management"),("traffic_admin","↕","مدیریت حجم","Traffic packages"),("profile","○","حساب کاربری","Account")]
    owner_extra=[("user_directory","○","کاربران","Users"),("telegram_settings","⚙","تنظیمات ربات","Bot settings"),("site_editor","▤","مقاله‌های سایت","Site articles"),("domain_review","⚙","تنظیمات · دامنه و اتصال پخش","Settings · Domain & ingest")]


    def tr(fa, en):
        return en if getattr(g, "lang", "fa") == "en" else fa

    @app.context_processor
    def portal_context():
        # Use the same entitlement rules as the account dashboard. Admin
        # destinations are shared, so do not present a fictitious paid plan.
        sidebar_account = None
        user = getattr(g,"user",None)
        if user is not None:
            if getattr(g,"admin",False):
                sidebar_account=dict(management=True,active=True,days=None,
                                     limit=app.config["ADMIN_MAX_DESTINATIONS"],plan=None)
            else:
                from billing import entitlement, PLANS
                now=int(time.time())
                with connect() as db:
                    row,limit=entitlement(db,user["id"],now)
                sidebar_account=dict(management=False,active=bool(limit),
                    days=math.ceil(max(0,row["subscription_end"]-now)/86400) if limit else 0,
                    limit=limit,plan=PLANS.get(row["plan"]) if limit else None)
        from billing import PLANS
        def plan_name(value):
            return PLANS.get(value,{}).get(getattr(g,"lang","fa"),value)
        return dict(sidebar_account=sidebar_account,plan_name=plan_name,tr=tr, lang=getattr(g,"lang","fa"), admin=getattr(g,"admin",False),
                    nav=(admin_nav+[("stream","◉","اطلاعات ری‌استریم مدیر","Admin restream"),("subscription_admin","◇","مدیریت اشتراک‌ها","Manage subscriptions")]+(owner_extra if g.user["role"]=="owner" else []) if getattr(g,"admin",False) else user_nav), csrf=getattr(g,"csrf",""), display_birth=display_birth, local_digits=local_digits)

    @app.before_request
    def guard():
        g.lang = request.args.get("lang", request.cookies.get("dr_lang","fa"))
        if g.lang not in ("fa","en"):
            g.lang = "fa"
        g.user = None
        g.admin = False
        g.csrf = ""
        if request.endpoint in ("platform_chat_dock","platform_chat_feed","static","node_heartbeat","cluster_poll","cluster_enroll","cluster_domain","cluster_remove"):
            return
        if request.url_rule is None and request.routing_exception is not None:
            raise request.routing_exception
        sid = request.cookies.get("dr_session","")
        if re.fullmatch(r"[A-Za-z0-9_-]{40,100}",sid):
            with connect() as db:
                row = db.execute("SELECT * FROM web_sessions WHERE token_hash=? AND expires>?", (digest(sid),int(time.time()))).fetchone()
                if row:
                    if row["user_id"] is not None:
                        g.user = db.execute("SELECT id,username,role,first_name,last_name,email,birth_date,preferred_node FROM users WHERE id=?", (row["user_id"],)).fetchone()
                    g.admin = bool(g.user and g.user["role"] in ("owner","admin"))
                    g.csrf = row["csrf"] if g.user else ""
        if request.endpoint in public or request.endpoint in PUBLIC_ENDPOINTS or public_root():
            return
        if not (g.admin or g.user):
            if request.endpoint=="site_order_review":
                plan=(request.view_args or {}).get("plan")
                from billing import PLANS
                if plan not in PLANS:abort(404)
                return redirect(url_for("login",plan=plan),303)
            if request.path.startswith(("/api/","/preview/")) or request.accept_mimetypes.best=="application/json":
                abort(401)
            return redirect(url_for("login",notice="session_expired") if sid else url_for("login"))
        if not g.admin and request.endpoint not in user_routes:
            abort(403)
        if request.endpoint=="site_edit_article" and request.method=="POST":
            if g.user["role"]!="owner":abort(403)
            # Scoped multipart limit; every other endpoint retains the old 64 KiB cap.
            request.max_content_length=900*1024
        if request.method == "POST" and not hmac.compare_digest(request.form.get("csrf",""),g.csrf):
            abort(403)

    @app.after_request
    def language_cookie(response):
        if request.args.get("lang") in ("fa","en"):
            response.set_cookie("dr_lang",g.lang,max_age=31536000,secure=True,samesite="Lax")
        return response

    def guest_valid():
        token = request.form.get("csrf","")
        if not token or not hmac.compare_digest(token,request.cookies.get("dr_guest","")):
            return False
        try:
            return isinstance(serializer.loads(token,max_age=1800),str)
        except BadSignature:
            return False

    def auth_page(mode,error="",status=200):
        token = serializer.dumps(secrets.token_urlsafe(24))
        years,months=birth_options(g.lang)
        retained={k:request.form.get(k,"")[:254] for k in ("first_name","last_name","username","email","birth_year","birth_month","birth_day")} if request.method=="POST" else {}
        response = make_response(render_template("auth.html",mode=mode,error=error,guest_csrf=token,birth_years=years,birth_months=months,retained=retained,selected_plan=selected_plan(),auth_failed=(mode=="login" and status==401)),status)
        response.set_cookie("dr_guest",token,max_age=1800,secure=True,httponly=True,samesite="Strict")
        return response

    def rate(bucket, maximum, seconds):
        now = int(time.time())
        key = hmac.new(csrf_secret.encode(),bucket.encode(),hashlib.sha256).hexdigest()
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM auth_limits WHERE expires<=?",(now,))
            row=db.execute("SELECT count FROM auth_limits WHERE bucket=?",(key,)).fetchone()
            if row and row["count"]>=maximum:
                return False
            db.execute("INSERT INTO auth_limits(bucket,count,expires) VALUES (?,1,?) ON CONFLICT(bucket) DO UPDATE SET count=count+1",(key,now+seconds))
            return True

    def start_session(user_id,admin):
        sid=secrets.token_urlsafe(32)
        now=int(time.time())
        with connect() as db:
            db.execute("DELETE FROM web_sessions WHERE expires<=? OR token_hash=?",(now,digest(request.cookies.get("dr_session",""))))
            db.execute("INSERT INTO web_sessions VALUES (?,?,?,?,?)",(digest(sid),user_id,int(admin),secrets.token_urlsafe(32),now+SESSION_AGE))
        response=redirect(url_for("site_order_review",plan=selected_plan()) if selected_plan() and not admin else url_for("home"),303)
        response.set_cookie("dr_session",sid,max_age=SESSION_AGE,secure=True,httponly=True,samesite="Strict")
        response.delete_cookie("dr_guest",secure=True,httponly=True,samesite="Strict")
        return response

    @app.route("/login",methods=["GET","POST"])
    def login():
        if request.method=="GET":
            if g.admin or g.user:
                return redirect(url_for("site_order_review",plan=selected_plan()) if selected_plan() and not g.admin else url_for("home"))
            return auth_page("login")
        if not guest_valid():
            return auth_page("login",tr("اعتبار فرم به پایان رسیده است؛ دوباره تلاش کنید.","Form expired; please try again."),400)
        username=request.form.get("username","").strip()
        value=request.form.get("password","")
        if len(username)>24 or len(value)>256:
            return auth_page("login",tr("ورودی نامعتبر است.","Invalid input."),400)
        if not rate("login-global",120,900) or not rate("login:"+username.lower(),8,900):
            return auth_page("login",tr("تعداد تلاش‌ها بیش از حد مجاز است؛ بعداً دوباره تلاش کنید.","Too many attempts; try later."),429)
        with connect() as db:
            row=db.execute("SELECT id,password_hash,role FROM users WHERE username=?",(username,)).fetchone()
        try:
            ok=PH.verify(row["password_hash"] if row else DUMMY,value)
        except VerificationError:
            ok=False
        if row and ok:
            return start_session(row["id"],row["role"] in ("owner","admin"))
        return auth_page("login",tr("نام کاربری یا رمز عبور اشتباه است.","Invalid username or password."),401)

    @app.post("/api/auth/check-username")
    def check_username():
        if not guest_valid():
            abort(403)
        if not rate("check-user-global",1200,60) or not rate("check-user:"+digest(request.cookies.get("dr_guest","")),90,60):
            abort(429)
        username=request.form.get("username","").strip()
        valid=username_valid(username)
        with connect() as db:
            available=valid and db.execute("SELECT 1 FROM users WHERE username=?",(username,)).fetchone() is None
        return jsonify(valid=valid,available=available)

    @app.route("/register",methods=["GET","POST"])
    def register():
        if request.method=="GET":
            return auth_page("register")
        if not guest_valid():
            return auth_page("register",tr("اعتبار فرم به پایان رسیده است.","Form expired."),400)
        if not rate("register-global",30,3600):
            return auth_page("register",tr("بعداً تلاش کنید.","Try again later."),429)
        first=request.form.get("first_name","").strip()
        last=request.form.get("last_name","").strip()
        email=request.form.get("email","").strip().lower()
        username=request.form.get("username","").strip()
        pw=request.form.get("password","")
        try:
            born=parse_birth(request.form.get("birth_year",""),request.form.get("birth_month",""),request.form.get("birth_day",""),g.lang)
            valid_birth=True
        except (ValueError,OverflowError):
            valid_birth=False
        if not (1<=len(first)<=80 and 1<=len(last)<=80 and valid_birth and username_valid(username)
                and len(email)<=254 and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email)
                and 12<=len(pw)<=256 and pw==request.form.get("confirm","")
                and request.form.get("consent")=="yes"):
            return auth_page("register",tr("اطلاعات، نام کاربری، تاریخ تولد و رمز را بررسی کنید (حداقل 12 نویسه).","Check the details, username, date of birth and password (12+ characters)."),400)
        import sqlite3
        try:
            hashed=PH.hash(pw)
            with connect() as db:
                db.execute("INSERT INTO users(username,first_name,last_name,birth_date,email,password_hash,created,role) VALUES (?,?,?,?,?,?,?,'user')",
                           (username,first,last,born.isoformat(),email,hashed,int(time.time())))
        except sqlite3.IntegrityError:
            return auth_page("register",tr("نام کاربری یا ایمیل قبلاً ثبت شده است.","Username or email is already registered."),409)
        return redirect(url_for("login",registered=1,plan=selected_plan()),303)

    @app.post("/logout")
    def logout():
        with connect() as db:
            db.execute("DELETE FROM web_sessions WHERE token_hash=?",(digest(request.cookies.get("dr_session","")),))
        response=redirect(url_for("login"),303)
        response.delete_cookie("dr_session",secure=True,httponly=True,samesite="Strict")
        return response

    def node_rows():
        from cluster import candidates, node_pressure, node_free_bandwidth, traffic_allowed, LOAD_LIMIT
        from billing import entitlement, quota_state, node_allowance
        now=int(time.time())
        with connect() as db:
            rows=db.execute("SELECT id,name,region,capacity,last_seen,rx,tx,cpu,ram,maintenance,domain,relay_ready,active_users,ingest_port,is_master,worker_outputs,traffic_mode,meter_version,base_cpu,base_ram,base_rx,base_tx,load_active FROM nodes ORDER BY is_master DESC,id").fetchall()
            account,limit=entitlement(db,g.user["id"],now)
            if g.admin:limit=2
            uid=g.user["id"]
            assigned=db.execute("SELECT node_id FROM cluster_streams WHERE user_id=? AND expires>?",(g.user["id"],now)).fetchone() if not g.admin and limit else None
            balance=10**18 if g.admin else account["traffic_bytes"]
            ranked=candidates(db,now,limit or 2,balance,rows,uid=None if g.admin or not limit else uid,account=account)
            if assigned:
                # Match allocate_stream: an existing lease stays on its node.
                ranked=[r for r in ranked if r["id"]==assigned[0]]
            if not limit:ranked=[]
            eligible={r["id"] for r in ranked}
            result=[]
            for r in rows:
                d=dict(r)
                d["online"]=bool(r["last_seen"] and now-r["last_seen"]<20)
                pressure=node_pressure(r)
                d["load"]=pressure
                d["calibrated"]=all(r["base_"+k] is not None for k in ("cpu","ram","rx","tx"))
                if not d["online"]:
                    for k in ("rx","tx","cpu","ram","active_users"):d[k]=None
                    d["load"]=None
                free=node_free_bandwidth(r)
                d["free_mbps"]=round(free,2) if d["online"] and pressure is not None and free is not None else None
                d["selectable"]=r["id"] in eligible
                remaining=node_allowance(db,uid,r,account) if not g.admin and limit else None
                d["traffic_blocked"]=not traffic_allowed(r,balance) if g.admin or not limit else r["meter_version"]<1 or remaining<=0
                d["quota_exhausted"]=bool(limit and not g.admin and remaining<=0)
                d["assigned_elsewhere"]=bool(assigned and r["id"]!=assigned[0])
                d["full"]=bool(d["online"] and r["relay_ready"] and not r["maintenance"] and pressure is not None and pressure>=LOAD_LIMIT)
                for key in ("base_cpu","base_ram","base_rx","base_tx","load_active"):d.pop(key,None)
                if not g.admin:
                    d.pop("cpu",None);d.pop("ram",None)
                d["upgrade_required"]=bool(d["online"] and r["relay_ready"] and r["worker_outputs"]<(limit or 2))
                result.append(d)
            return result,ranked[0]["id"] if ranked else None,limit
    def account_summary(db):
        from billing import entitlement, PLANS, quota_state
        now=int(time.time())
        row,limit=entitlement(db,g.user["id"],now)
        used=db.execute("SELECT count(*) FROM cluster_destinations WHERE user_id=?",(g.user["id"],)).fetchone()[0]
        left=max(0,row["subscription_end"]-now) if limit else 0
        quota=quota_state(db,g.user["id"],row) if limit else dict(total=0,used=0,remaining=0)
        pending=db.execute("SELECT id FROM payment_orders WHERE user_id=? AND kind='plan' AND status IN ('awaiting','pending') ORDER BY id LIMIT 1",(g.user["id"],)).fetchone()
        return dict(pending_order=pending["id"] if pending else None,quota=quota,username=g.user["username"],
                    expiry=row["subscription_end"] if limit else None,traffic=round(row["traffic_bytes"]/1e9,3),plan=PLANS.get(row["plan"]) if limit else None,days=math.ceil(left/86400),limit=limit,used=used,available=max(0,limit-used))
    @app.get("/")
    @app.get("/dashboard")
    def home():
        if public_root():return landing(connect)
        with connect() as db:
            if g.admin:
                now=int(time.time())
                stats=dict(users=db.execute("SELECT count(*) FROM users WHERE role='user'").fetchone()[0],
                    active=db.execute("SELECT count(*) FROM users WHERE role='user' AND plan IN ('bronze','silver','gold','platinum') AND subscription_start<=? AND subscription_end>?",(now,now)).fetchone()[0],
                    pending=db.execute("SELECT count(*) FROM payment_orders WHERE status='pending' AND kind IN ('plan','traffic')").fetchone()[0],
                    streams=db.execute("SELECT count(*) FROM cluster_streams WHERE active=1 AND expires>?",(now,)).fetchone()[0])
                if g.user["role"]=="owner":
                    stats["sales"]=db.execute("SELECT COALESCE(-sum(amount),0) FROM wallet_entries WHERE kind IN ('subscription','traffic','card_plan','card_traffic')").fetchone()[0]
                outputs=db.execute("SELECT id,name,platform,enabled FROM destinations ORDER BY id").fetchall()
                return render_template("portal.html",page="home",stats=stats,dash_outputs=outputs,dash_assignment=None)
            outputs=db.execute("SELECT id,name,platform,enabled FROM cluster_destinations WHERE user_id=? ORDER BY id",(g.user["id"],)).fetchall()
            assignment=db.execute("""SELECT n.name,n.domain,n.traffic_mode,n.last_seen,n.relay_ready,n.maintenance,s.active
                FROM cluster_streams s JOIN nodes n ON n.id=s.node_id
                WHERE s.user_id=? AND s.expires>?""",(g.user["id"],int(time.time()))).fetchone()
            account=account_summary(db)
            from cluster import customer_input_state
            input_state=customer_input_state(account["limit"],assignment,assignment and assignment["active"],int(time.time()))
            return render_template("portal.html",page="home",account=account,dash_outputs=outputs,dash_assignment=assignment if account["limit"] else None,dash_input_state=input_state)
    @app.get("/api/media-usage")
    def media_usage():
        from traffic_stats import report, ADMIN_SCOPE
        with connect() as db:
            try:
                window=request.args.get("range")
                if window is not None and window not in ("7","30"):raise ValueError("invalid range")
                data=report(db,ADMIN_SCOPE if g.admin else g.user["id"],request.args.get("day"),days_count=int(window) if window else None)
            except ValueError:
                abort(400)
        return jsonify(data)
    @app.get("/servers")
    def servers():
        return render_template("portal.html",page="servers")
    @app.get("/profile")
    def profile():
        with connect() as db:
            return render_template("portal.html",page="profile",account=None if g.admin else account_summary(db))
    @app.get("/api/nodes")
    def node_status():
        rows,recommended,limit=node_rows()
        measured=[n for n in rows if n["selectable"] and n["tx"] is not None and n["free_mbps"] is not None]
        summary={"tx":round(sum(n["tx"] for n in measured)*1000/len(measured)) if measured else None,
                 "free":round(sum(n["free_mbps"] for n in measured)*1000/len(measured)) if measured else None}
        return jsonify(nodes=rows,recommended=recommended,can_allocate=bool(limit and not g.admin),preferred=g.user["preferred_node"] if g.user else None,summary=summary)

    @app.post("/servers/preference")
    def choose_node():
        if not g.user or g.admin:
            abort(403)
        rows,recommended,limit=node_rows()
        if not limit:abort(403)
        value=request.form.get("node","")
        try:
            chosen=recommended if value=="auto" else int(value)
        except ValueError:
            abort(400)
        if not any(n["id"]==chosen and n["selectable"] for n in rows):
            abort(409,description="node_unavailable")
        with connect() as db:
            db.execute("UPDATE users SET preferred_node=? WHERE id=?",(chosen,g.user["id"]))
        return redirect(url_for("servers"),303)

    @app.post("/admin/nodes")
    def create_node():
        name=request.form.get("name","").strip()
        region=request.form.get("region","").strip()
        try: capacity=float(request.form.get("capacity",""))
        except ValueError: abort(400)
        if not (1<=len(name)<=80 and len(region)<=80 and math.isfinite(capacity) and 1<=capacity<=100000):
            abort(400)
        token=secrets.token_urlsafe(32)
        with connect() as db:
            row=db.execute("INSERT OR IGNORE INTO nodes(name,region,capacity,token_hash) VALUES (?,?,?,?)",(name,region,capacity,digest(token)))
            if row.rowcount!=1: abort(409)
            node_id=row.lastrowid
        return render_template("portal.html",page="token",node_token=str(node_id)+"."+token)

    @app.post("/admin/nodes/<int:node_id>/<action>")
    def manage_node(node_id,action):
        if not g.admin:abort(403)
        if action=="rename":
            name=unicodedata.normalize("NFC",request.form.get("name","").strip())
            if not 1<=len(name)<=80 or any(unicodedata.category(c) in ("Cc","Cs") or (unicodedata.category(c)=="Cf" and c not in "\u200c\u200d") for c in name):
                return form_failure(400,"node_name_invalid",url_for("servers",node_notice="invalid"))
            try:
                with connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    if not db.execute("SELECT id FROM nodes WHERE id=?",(node_id,)).fetchone():abort(404)
                    if db.execute("SELECT 1 FROM nodes WHERE id!=? AND (name=? COLLATE NOCASE OR domain=? COLLATE NOCASE)",(node_id,name,name)).fetchone():
                        return form_failure(409,"node_name_duplicate",url_for("servers",node_notice="duplicate"))
                    db.execute("UPDATE nodes SET name=? WHERE id=?",(name,node_id))
            except sqlite3.IntegrityError:
                return form_failure(409,"node_name_duplicate",url_for("servers",node_notice="duplicate"))
            return redirect(url_for("servers",node_notice="renamed"),303)
        with connect() as db:
            if action=="delete":
                if db.execute("SELECT 1 FROM nodes WHERE id=? AND is_master=1",(node_id,)).fetchone():abort(403)
                db.execute("UPDATE users SET preferred_node=NULL WHERE preferred_node=?",(node_id,))
                db.execute("DELETE FROM nodes WHERE id=?",(node_id,))
            elif action in ("iran","foreign"):
                if g.user["role"]!="owner":abort(403)
                db.execute("BEGIN IMMEDIATE")
                if db.execute("SELECT 1 FROM cluster_streams WHERE node_id=? AND expires>?",(node_id,int(time.time()))).fetchone():abort(409)
                db.execute("UPDATE nodes SET traffic_mode=? WHERE id=?",(action,node_id))
            elif action in ("maintenance","enable"):
                db.execute("UPDATE nodes SET maintenance=? WHERE id=?",(int(action=="maintenance"),node_id))
            else: abort(404)
        return redirect(url_for("servers"),303)

    @app.post("/api/nodes/heartbeat")
    def node_heartbeat():
        auth=request.headers.get("Authorization","")
        match=re.fullmatch(r"Bearer ([0-9]{1,12})\.([A-Za-z0-9_-]{40,100})",auth)
        if not match: abort(401)
        node_id=int(match[1])
        data=request.get_json(silent=True)
        if not isinstance(data,dict): abort(400)
        def metric(name,upper):
            v=data.get(name)
            if v is None: return None
            if type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=upper: abort(400)
            return float(v)
        with connect() as db:
            row=db.execute("SELECT token_hash FROM nodes WHERE id=? AND domain IS NULL",(node_id,)).fetchone()
            if not row or not hmac.compare_digest(row["token_hash"],digest(match[2])): abort(401)
            db.execute("UPDATE nodes SET last_seen=?,rx=?,tx=?,cpu=?,ram=? WHERE id=?",
                       (int(time.time()),metric("rx",1000000),metric("tx",1000000),metric("cpu",100),metric("ram",100),node_id))
        return jsonify(ok=True)

def configure_owner(connect,rename=False):
    import getpass
    import sys
    import sqlite3
    row=None
    for attempt in range(20):
        try:
            with connect() as db:
                row=db.execute("SELECT id,needs_password FROM users WHERE role='owner'").fetchone()
            if row:
                break
        except sqlite3.OperationalError:
            pass
        time.sleep(1)
    if not row:
        raise SystemExit("Owner account not initialized; check panel logs.")
    if not row["needs_password"]:
        print("Owner account already configured.")
        return
    if not sys.stdin.isatty():
        print("Owner uses the previous PANEL_PASSWORD until interactive setup is run.")
        return
    username=None
    if rename:
        username=input("Owner username [Darvish]: ").strip() or OWNER_USERNAME
        if username.lower()!=OWNER_USERNAME.lower() and not username_valid(username):
            raise SystemExit("Invalid owner username")
    print("Configure owner password (use a new, unique password).")
    while True:
        value=getpass.getpass("Owner password (10-256 characters): ")
        if not 10<=len(value)<=256:
            print("Invalid password length.")
            continue
        if value!=getpass.getpass("Confirm owner password: "):
            print("Passwords do not match.")
            continue
        break
    hashed=PH.hash(value)
    with connect() as db:
        db.execute("UPDATE users SET username=COALESCE(?,username),password_hash=?,needs_password=0 WHERE id=? AND role='owner'",(username,hashed,row["id"]))
        db.execute("DELETE FROM web_sessions WHERE user_id=?",(row["id"],))
    print("Owner password configured.")
