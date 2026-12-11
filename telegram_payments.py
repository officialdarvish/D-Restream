"""Shared web/Telegram payment orders. All monetary values are integer toman."""
import hashlib,hmac,re,secrets,time,json,sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo
from flask import abort,g,render_template,request,redirect,url_for,make_response,Response
from error_notices import form_failure
from billing import PLANS,catalog,entitlement,activate_plan,activate_upgrade,plan_quote,traffic_ready,charge_plan_usage,traffic_packages,scoped_consume,quota_state,GB
from traffic_stats import init_traffic_stats, add_daily

def init_telegram(db):
    from diagnostics import init as init_diagnostics
    init_diagnostics(db)
    init_traffic_stats(db)
    db.execute("CREATE TABLE IF NOT EXISTS tg_settings(key TEXT PRIMARY KEY,value BLOB NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS tg_links(user_id INTEGER PRIMARY KEY REFERENCES users(id),telegram_id INTEGER NOT NULL UNIQUE)")
    db.execute("CREATE TABLE IF NOT EXISTS tg_codes(digest TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),expires INTEGER NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS tg_state(telegram_id INTEGER PRIMARY KEY,step TEXT NOT NULL,value TEXT NOT NULL DEFAULT '')")
    db.execute("""CREATE TABLE IF NOT EXISTS tg_support_tickets(
        id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), request_ref TEXT NOT NULL UNIQUE,
        body BLOB NOT NULL, created INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','closed')), closed INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS tg_support_replies(
        id INTEGER PRIMARY KEY, ticket_id INTEGER NOT NULL REFERENCES tg_support_tickets(id),
        user_id INTEGER NOT NULL REFERENCES users(id), request_ref TEXT NOT NULL UNIQUE,
        body BLOB NOT NULL, created INTEGER NOT NULL, staff INTEGER NOT NULL CHECK(staff IN (0,1)))""")
    if "topic" not in {r["name"] for r in db.execute("PRAGMA table_info(tg_support_tickets)")}:
        db.execute("ALTER TABLE tg_support_tickets ADD COLUMN topic TEXT NOT NULL DEFAULT 'other'")
    db.execute("CREATE INDEX IF NOT EXISTS tg_support_replies_ticket_idx ON tg_support_replies(ticket_id,id DESC)")
    db.execute("CREATE INDEX IF NOT EXISTS tg_support_tickets_user_idx ON tg_support_tickets(user_id,id DESC)")
    db.execute("CREATE INDEX IF NOT EXISTS tg_support_tickets_state_idx ON tg_support_tickets(status,id DESC)")
    db.execute("""CREATE TABLE IF NOT EXISTS payment_orders(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),
        kind TEXT NOT NULL,product TEXT NOT NULL,amount INTEGER NOT NULL,card TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('awaiting','pending','approved','rejected','cancelled')),
        created INTEGER NOT NULL,reviewed INTEGER,reviewer INTEGER REFERENCES users(id),receipt BLOB,receipt_unique TEXT UNIQUE,receipt_bot INTEGER,
        nonce TEXT NOT NULL UNIQUE)""")
    cols={r["name"] for r in db.execute("PRAGMA table_info(payment_orders)")}
    for name,decl in (("upgrade_from","TEXT"),("upgrade_start","INTEGER"),("upgrade_end","INTEGER"),("upgrade_price_from","INTEGER"),("upgrade_price_to","INTEGER"),("upgrade_result_end","INTEGER"),("traffic_gb_snapshot","INTEGER"),("cardholder_snapshot","TEXT")):
        if name not in cols:db.execute("ALTER TABLE payment_orders ADD COLUMN "+name+" "+decl)
    db.execute("""CREATE TABLE IF NOT EXISTS tg_outbox(id INTEGER PRIMARY KEY, target INTEGER NOT NULL,text TEXT NOT NULL,
        ref TEXT NOT NULL UNIQUE, order_id INTEGER, attempts INTEGER NOT NULL DEFAULT 0,next_attempt INTEGER NOT NULL DEFAULT 0,sent INTEGER NOT NULL DEFAULT 0)""")
    if "prompt_order" not in {r["name"] for r in db.execute("PRAGMA table_info(tg_outbox)")}:db.execute("ALTER TABLE tg_outbox ADD COLUMN prompt_order INTEGER")
    outbox_cols={r["name"] for r in db.execute("PRAGMA table_info(tg_outbox)")}
    for name,decl in (("failed_at","INTEGER"),("last_error","TEXT")):
        if name not in outbox_cols:db.execute("ALTER TABLE tg_outbox ADD COLUMN "+name+" "+decl)
    db.execute("CREATE TABLE IF NOT EXISTS tg_update_failures(bot_id INTEGER NOT NULL,update_id INTEGER NOT NULL,attempts INTEGER NOT NULL,failed_at INTEGER,PRIMARY KEY(bot_id,update_id))")
    db.execute("CREATE TABLE IF NOT EXISTS tg_runtime(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS payment_failures(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),product TEXT NOT NULL,amount INTEGER NOT NULL,reason TEXT NOT NULL,created INTEGER NOT NULL,nonce TEXT NOT NULL UNIQUE)")
    db.execute("CREATE TABLE IF NOT EXISTS usage_samples(node_id INTEGER NOT NULL,user_id INTEGER NOT NULL,session TEXT NOT NULL,bytes INTEGER NOT NULL,PRIMARY KEY(node_id,user_id,session))")
    db.execute("CREATE TABLE IF NOT EXISTS usage_totals(user_id INTEGER PRIMARY KEY REFERENCES users(id),ingress_bytes INTEGER NOT NULL DEFAULT 0,updated INTEGER NOT NULL)")
    if "iran_bytes" not in {r["name"] for r in db.execute("PRAGMA table_info(usage_totals)")}:db.execute("ALTER TABLE usage_totals ADD COLUMN iran_bytes INTEGER NOT NULL DEFAULT 0")
def setting(db,key,default=""):
    r=db.execute("SELECT value FROM tg_settings WHERE key=?",(key,)).fetchone()
    return r[0] if r else default
def put(db,key,value):
    db.execute("INSERT INTO tg_settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(key,value))
from branding import public_panel_url
from domain_state import active,links_origin
import os

def config(db):
    result={k:setting(db,k) for k in ("bot_name","bot_id","card","cardholder","support","enabled","chat_payments")}
    result['site']=links_origin(db,setting(db,'site'))
    result['site_managed']=active(db) is not None or os.getenv('PUBLIC_PANEL_URL') is not None
    return result
def owner_chat(db):
    r=db.execute("SELECT l.telegram_id FROM tg_links l JOIN users u ON u.id=l.user_id WHERE u.role='owner'").fetchone()
    return r[0] if r else None
def notify(db,uid,text,ref,order=None):
    targets={owner_chat(db)}
    r=db.execute("SELECT telegram_id FROM tg_links WHERE user_id=?",(uid,)).fetchone()
    if r and order is None:targets.add(r[0])
    for target in targets-{None}:
        db.execute("INSERT OR IGNORE INTO tg_outbox(target,text,ref,order_id) VALUES (?,?,?,?)",(target,text,ref+":"+str(target),order))
def code_hash(code):return hashlib.sha256(code.encode()).hexdigest()
def create_code(db,uid):
    db.execute("DELETE FROM tg_codes WHERE expires<=? OR user_id=?",(int(time.time()),uid))
    code=secrets.token_urlsafe(24)
    db.execute("INSERT INTO tg_codes VALUES (?,?,?)",(code_hash(code),uid,int(time.time())+300))
    return code
def consume_code(db,code,tid):
    if not re.fullmatch(r"[A-Za-z0-9_-]{32}",code):raise ValueError("invalid code")
    row=db.execute("SELECT user_id FROM tg_codes WHERE digest=? AND expires>?",(code_hash(code),int(time.time()))).fetchone()
    if not row:raise ValueError("expired code")
    uid=row[0]
    existing=db.execute("SELECT user_id FROM tg_links WHERE telegram_id=?",(tid,)).fetchone()
    bound=db.execute("SELECT telegram_id FROM tg_links WHERE user_id=?",(uid,)).fetchone()
    if (existing and existing[0]!=uid) or (bound and bound[0]!=tid):raise ValueError("already linked")
    db.execute("INSERT OR IGNORE INTO tg_links VALUES (?,?)",(uid,tid))
    db.execute("DELETE FROM tg_codes WHERE digest=?",(code_hash(code),))
    return uid
def new_order(db,uid,kind,product,amount,nonce,traffic_quote=None):
    if kind not in ("plan","traffic"):raise ValueError("unsupported product")
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,80}",nonce):raise ValueError("invalid reference")
    existing=db.execute("SELECT * FROM payment_orders WHERE nonce=? AND user_id=?",(nonce,uid)).fetchone()
    if existing:
        if existing["kind"]!=kind or existing["product"]!=product:raise ValueError("reference mismatch")
        return existing
    card=setting(db,"card")
    if not re.fullmatch(r"[0-9]{16}",card) or setting(db,"enabled")!="1" or not setting(db,"bot_name") or not owner_chat(db):raise ValueError("payment not configured")
    if db.execute("SELECT count(*) FROM payment_orders WHERE user_id=? AND kind IN ('plan','traffic') AND status IN ('awaiting','pending')",(uid,)).fetchone()[0]>=3:raise ValueError("too many pending orders")
    upgrade=None
    package=None
    quoted_amount=amount
    if kind=="plan":
        if db.execute("SELECT 1 FROM payment_orders WHERE user_id=? AND kind='plan' AND status IN ('awaiting','pending')",(uid,)).fetchone():
            raise ValueError("open plan order")
        plans,_=catalog(db)
        if product not in plans:raise ValueError("unknown plan")
        row,limit=entitlement(db,uid)
        quote=plan_quote(row,limit,plans,product)
        if quote["amount"] is None:raise ValueError("plan unavailable")
        amount=quote["amount"]
        if quoted_amount not in (0,amount):raise ValueError("price changed")
        if quote["action"]=="upgrade":
            upgrade=(row["plan"],row["subscription_start"],row["subscription_end"],plans[row["plan"]]["price"],plans[product]["price"])
    elif kind=="traffic":
        if not re.fullmatch(r"pkg:[0-9]{1,15}",product):raise ValueError("traffic package unavailable")
        package=next((p for p in traffic_packages(db) if str(p["id"])==product[4:] and p["ready"]),None)
        if not package:raise ValueError("traffic package unavailable")
        if traffic_quote is not None and not hmac.compare_digest(str(traffic_quote),package["quote_token"]):raise ValueError("traffic package changed")
        amount=package["price"]
        if quoted_amount not in (0,amount):raise ValueError("price changed")
    else:raise ValueError("unsupported product")
    # Immutable transfer details for existing web payment orders; legacy holder stays NULL.
    holder=setting(db,"cardholder") or None
    oid=db.execute("INSERT INTO payment_orders(user_id,kind,product,amount,card,cardholder_snapshot,status,created,nonce) VALUES (?,?,?,?,?,?,'awaiting',?,?)",(uid,kind,product,amount,card,holder,int(time.time()),nonce)).lastrowid
    if package:
        db.execute("UPDATE payment_orders SET traffic_gb_snapshot=? WHERE id=?",(package["gb"],oid))
        db.executemany("INSERT INTO traffic_order_nodes VALUES (?,?)",[(oid,n["id"]) for n in package["nodes"]])
    if upgrade:
        db.execute("UPDATE payment_orders SET upgrade_from=?,upgrade_start=?,upgrade_end=?,upgrade_price_from=?,upgrade_price_to=? WHERE id=?",(*upgrade,oid))
    target=owner_chat(db)
    if target:db.execute("INSERT OR IGNORE INTO tg_outbox(target,text,ref) VALUES (?,?,?)",(target,"🧾 سفارش جدید #"+str(oid)+"\nمبلغ: "+f"{amount:,}"+" تومان\nدر انتظار پرداخت و ارسال رسید",f"order:{oid}:{target}"))
    if not nonce.startswith("tg_"):
        linked=db.execute("SELECT telegram_id FROM tg_links WHERE user_id=?",(uid,)).fetchone()
        if linked:
            db.execute("INSERT OR IGNORE INTO tg_outbox(target,text,ref,prompt_order) VALUES (?,?,?,?)",(linked[0],"",f"web_receipt:{oid}:{linked[0]}",oid))
    return db.execute("SELECT * FROM payment_orders WHERE id=?",(oid,)).fetchone()
def attach_receipt(db,box,uid,oid,file_id,unique,bot_id):
    if not file_id or not unique or len(file_id)>512 or len(unique)>256:raise ValueError("invalid receipt")
    row=db.execute("SELECT * FROM payment_orders WHERE id=? AND user_id=? AND kind IN ('plan','traffic') AND status='awaiting'",(oid,uid)).fetchone()
    if not row:raise ValueError("order not awaiting receipt")
    if db.execute("SELECT 1 FROM payment_orders WHERE receipt_unique=?",(unique,)).fetchone():raise ValueError("receipt already submitted")
    db.execute("UPDATE payment_orders SET status='pending',receipt=?,receipt_unique=?,receipt_bot=? WHERE id=?",(box.encrypt(file_id.encode()),unique,bot_id,oid))
    notify(db,uid,"🧾 رسید سفارش #"+str(oid)+"\nمبلغ: "+f"{row['amount']:,}"+" تومان\nلطفاً دریافت وجه را بررسی کنید.","receipt:"+str(oid),oid)
def review(db,owner,oid,approve):
    if not db.execute("SELECT 1 FROM users WHERE id=? AND role='owner'",(owner,)).fetchone():raise PermissionError()
    row=db.execute("SELECT * FROM payment_orders WHERE id=? AND status='pending'",(oid,)).fetchone()
    if not row:raise ValueError("already reviewed")
    now=int(time.time());uid=row["user_id"]
    if row["kind"] not in ("plan","traffic"):raise ValueError("legacy order requires reconciliation")
    if approve:
        if row["kind"]=="plan":
            if row["upgrade_from"]:
                if row["amount"]<=0 or row["amount"]!=row["upgrade_price_to"]-row["upgrade_price_from"]:raise ValueError("invalid upgrade quote")
                end=activate_upgrade(db,uid,row["product"],row["upgrade_from"],row["upgrade_start"],row["upgrade_end"],now)
                db.execute("UPDATE payment_orders SET upgrade_result_end=? WHERE id=?",(end,oid))
            else:activate_plan(db,uid,row["product"],now)
        elif row["kind"]=="traffic":
            if row["traffic_gb_snapshot"] is not None:
                if not db.execute("SELECT 1 FROM traffic_order_nodes WHERE order_id=?",(oid,)).fetchone():raise ValueError("all scoped nodes removed")
                total=row["traffic_gb_snapshot"]*GB
                db.execute("INSERT INTO traffic_grants VALUES (?,?,?,?)",(oid,uid,total,total))
            else:
                # Historical orders paid before dynamic packages were introduced.
                db.execute("UPDATE users SET traffic_bytes=traffic_bytes+? WHERE id=?",(int(row["product"])*GB,uid))
        else:raise ValueError("unsupported")
        db.execute("INSERT INTO wallet_entries(user_id,kind,amount,reference,created) VALUES (?,?,?,?,?)",(uid,"card_"+row["kind"],-row["amount"],"card:"+str(oid),now))
    db.execute("UPDATE payment_orders SET status=?,reviewed=?,reviewer=? WHERE id=?",("approved" if approve else "rejected",now,owner,oid))
    notify(db,uid,("✅ پرداخت تأیید شد" if approve else "❌ پرداخت رد شد")+"\n\nسفارش: #"+str(oid)+"\n"+(("پلن ارتقا یافت و ۲ روز هدیه اضافه شد." if row["upgrade_from"] else "سرویس به حساب اضافه شد.") if approve else "برای پیگیری با پشتیبانی در ارتباط باشید."),"review:"+str(oid))
def record_usage(db,nid,items,now,metered=False):
    if not isinstance(items,list) or len(items)>1000:raise ValueError("invalid usage")
    for item in items:
        if not isinstance(item,dict):raise ValueError("invalid usage")
        uid=item.get("uid");session=item.get("session");count=item.get("bytes")
        if type(uid) is not int or not 1<=uid<2**63 or not isinstance(session,str) or not re.fullmatch(r"[a-fA-F0-9-]{36}",session) or type(count) is not int or not 0<=count<=10**15:raise ValueError("invalid usage")
        if not db.execute("SELECT 1 FROM cluster_streams WHERE node_id=? AND user_id=?",(nid,uid)).fetchone():continue
        old=db.execute("SELECT bytes FROM usage_samples WHERE node_id=? AND user_id=? AND session=?",(nid,uid,session)).fetchone()
        delta=max(0,count-(old[0] if old else 0))
        db.execute("INSERT INTO usage_samples VALUES (?,?,?,?) ON CONFLICT(node_id,user_id,session) DO UPDATE SET bytes=max(bytes,excluded.bytes)",(nid,uid,session,count))
        add_daily(db,uid,now,ingress=delta)
        account,limit=entitlement(db,uid,now)
        if limit:
            base=quota_state(db,uid,account)["remaining"]
            if metered:base=min(base,account["traffic_bytes"])
            from_base=min(delta,base)
            charge_plan_usage(db,uid,from_base,now)
            if metered and from_base:db.execute("UPDATE users SET traffic_bytes=max(0,traffic_bytes-?) WHERE id=?",(from_base,uid))
            scoped_consume(db,uid,nid,delta-from_base)
        elif metered and delta:
            db.execute("UPDATE users SET traffic_bytes=max(0,traffic_bytes-?) WHERE id=?",(delta,uid))
        db.execute("INSERT INTO usage_totals(user_id,ingress_bytes,updated,iran_bytes) VALUES (?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET ingress_bytes=ingress_bytes+excluded.ingress_bytes,iran_bytes=iran_bytes+excluded.iran_bytes,updated=excluded.updated",(uid,delta,now,delta if metered else 0))
def usage(db,uid):
    row=db.execute("SELECT ingress_bytes,updated FROM usage_totals WHERE user_id=?",(uid,)).fetchone()
    return dict(row) if row else None
def stamp(ts,lang):
    if ts is None:return "—"
    dt=datetime.fromtimestamp(ts,ZoneInfo("Asia/Tehran") if lang=="fa" else ZoneInfo("UTC"))
    if lang=="fa":
        import jdatetime
        from portal import local_digits
        return local_digits(jdatetime.datetime.fromgregorian(datetime=dt.replace(tzinfo=None)).strftime("%Y/%m/%d %H:%M:%S")+" تهران",lang)
    return dt.strftime("%Y-%m-%d %H:%M:%S UTC")
def history(db,uid=None,page=1,start=None,end=None,filters=None,export=False):
    # Unified order, top-up and wallet journal. Exclude mirrored journal entries.
    sql="""SELECT * FROM (
        SELECT id,user_id,kind,CASE WHEN traffic_gb_snapshot IS NOT NULL THEN CAST(traffic_gb_snapshot AS TEXT)||' GB' ELSE product END AS product,amount,status,created,reviewed,'card' AS channel,CASE WHEN substr(nonce,1,3)='tg_' THEN 'telegram' ELSE 'web' END AS origin,COALESCE(reviewed,created) AS event_at,upgrade_from FROM payment_orders
        UNION ALL SELECT id,user_id,'wallet','',amount,status,created,reviewed,'legacy','web',COALESCE(reviewed,created),NULL FROM topups
        UNION ALL SELECT id,user_id,kind,'',abs(amount),'approved',created,created,'wallet','web',created,NULL FROM wallet_entries WHERE kind IN ('subscription','traffic')
        UNION ALL SELECT id,user_id,CASE WHEN product LIKE 'gb:%' THEN 'traffic' ELSE 'subscription' END,product,amount,reason,created,created,'wallet','web',created,NULL FROM payment_failures
    ) WHERE 1=1"""
    args=[]
    if uid is not None:sql+=" AND user_id=?";args.append(uid)
    if start is not None:sql+=" AND event_at>=?";args.append(start)
    if end is not None:sql+=" AND event_at<?";args.append(end)
    filters=filters or {}
    for key in ("status","kind","origin"):
        if filters.get(key):sql+=" AND "+key+"=?";args.append(filters[key])
    if filters.get("q"):
        sql+=" AND (instr(lower(product),lower(?))>0 OR CAST(id AS TEXT)=? OR CAST(user_id AS TEXT)=?)"
        args.extend([filters["q"]]*3)
    if filters.get("from_ts") is not None:sql+=" AND event_at>=?";args.append(filters["from_ts"])
    if filters.get("to_ts") is not None:sql+=" AND event_at<?";args.append(filters["to_ts"])
    if export:return db.execute(sql+" ORDER BY event_at DESC,id DESC LIMIT 10000",args).fetchall()
    return db.execute(sql+" ORDER BY event_at DESC, id DESC LIMIT 51 OFFSET ?",(*args,(page-1)*50)).fetchall()

def transaction_filters(query):
    from datetime import date,datetime,time as daytime,timedelta
    from zoneinfo import ZoneInfo
    result={"q":query.get("q","").strip()[:100]}
    for key,allowed in (("status",{"approved","pending","awaiting","rejected","cancelled","insufficient","active_plan"}),("kind",{"plan","subscription","traffic","wallet"}),("origin",{"web","telegram"})):
        value=query.get(key,"")
        result[key]=value if value in allowed else ""
    for key,out,delta in (("date_from","from_ts",0),("date_to","to_ts",1)):
        try:
            d=date.fromisoformat(query.get(key,""))
            if not 2000<=d.year<=2100:raise ValueError()
            result[out]=int(datetime.combine(d+timedelta(days=delta),daytime.min,tzinfo=ZoneInfo("Asia/Tehran")).timestamp())
            result[key]=d.isoformat()
        except (ValueError,OverflowError):result[key]=""
    result["invalid_range"]=bool(result.get("from_ts") is not None and result.get("to_ts") is not None and result["from_ts"]>=result["to_ts"])
    result["active"]=any(result.get(k) for k in ("q","status","kind","origin","date_from","date_to"))
    return result

def transaction_csv(rows):
    import csv,io
    from flask import Response
    from datetime import datetime,timezone
    output=io.StringIO()
    writer=csv.writer(output)
    writer.writerow(("ID","User ID","Product","Type","Amount (Toman)","Status","Origin","Event (UTC)"))
    def safe(value):
        s=str(value or "")
        return "'"+s if s.lstrip().startswith(("=","+","-","@","\t","\r")) else s
    for row in rows:
        writer.writerow((row["id"],row["user_id"],safe(row["product"]),safe(row["kind"]),row["amount"],safe(row["status"]),safe(row["origin"]),datetime.fromtimestamp(row["event_at"],timezone.utc).isoformat()))
    return Response("\ufeff"+output.getvalue(),mimetype="text/csv",headers={"Content-Disposition":"attachment; filename=d-restream-transactions.csv","Cache-Control":"no-store"})

def weekly_sales(db,start,end):
    result=[]
    cursor=start
    while cursor<end:
        finish=min(end,cursor+7*86400)
        data=financial_period(db,cursor,finish)
        result.append(dict(start=cursor,end=finish-1,subscriptions=data["subscriptions"],traffic=data["traffic"],sales=data["sales"]))
        cursor=finish
    return result

def financial_period(db,start,end):
    # Gross sales are recognized once on activation/purchase, not when money is loaded into a wallet.
    row=db.execute("""SELECT
       COUNT(CASE WHEN kind IN ('subscription','traffic','card_plan','card_traffic') AND amount<0 THEN 1 END) AS sales_records,
       COALESCE(SUM(CASE WHEN kind IN ('subscription','card_plan') AND amount<0 THEN -amount ELSE 0 END),0) AS subscriptions,
       COALESCE(SUM(CASE WHEN kind IN ('traffic','card_traffic') AND amount<0 THEN -amount ELSE 0 END),0) AS traffic,
       COALESCE(SUM(CASE WHEN kind IN ('topup','card_wallet') AND amount>0 THEN amount ELSE 0 END),0) AS topups,
       COALESCE(SUM(CASE WHEN kind IN ('card_plan','card_traffic') AND amount<0 THEN -amount ELSE 0 END),0) AS direct_sales
       FROM wallet_entries WHERE created>=? AND created<?""",(start,end)).fetchone()
    result=dict(row);result["sales"]=result["subscriptions"]+result["traffic"]
    result["cash_received"]=result["topups"]+result["direct_sales"]
    result["pending"]=db.execute("SELECT count(*) FROM payment_orders WHERE status='pending' AND kind IN ('plan','traffic')").fetchone()[0]
    return result

def install_telegram(app,connect,box):
    from telegram_bot import api
    def owner():
        if not g.user or g.user["role"]!="owner":abort(403)
        return g.user["id"]
    def customer():
        if not g.user or g.admin:abort(403)
        return g.user["id"]
    @app.get("/telegram")
    def telegram_link():
        with connect() as db:
            cfg=config(db);linked=db.execute("SELECT telegram_id FROM tg_links WHERE user_id=?",(g.user["id"],)).fetchone()
        return render_template("telegram.html",page="telegram_link",cfg=cfg,linked=linked,code=None)
    @app.post("/telegram/link")
    def telegram_code():
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cfg=config(db)
            code=create_code(db,g.user["id"])
        return render_template("telegram.html",page="telegram_link",cfg=cfg,linked=None,code=code)
    @app.post("/telegram/unlink")
    def telegram_unlink():
        with connect() as db:
            db.execute("DELETE FROM tg_state WHERE telegram_id IN (SELECT telegram_id FROM tg_links WHERE user_id=?)",(g.user["id"],))
            db.execute("DELETE FROM tg_links WHERE user_id=?",(g.user["id"],))
            db.execute("DELETE FROM tg_codes WHERE user_id=?",(g.user["id"],))
        return redirect(url_for("telegram_link"),303)
    @app.route("/admin/telegram",methods=["GET","POST"])
    def telegram_settings():
        owner()
        error=""
        if request.method=="POST":
            token=request.form.get("token","").strip()
            card=request.form.get("card","").strip().replace(" ","")
            with connect() as db:
                cfg=config(db)
                site=cfg["site"] if cfg["site_managed"] else request.form.get("site","").strip().rstrip("/")
            support=request.form.get("support","").strip()
            holder=request.form.get("holder","").strip()
            if (card and not re.fullmatch(r"[0-9]{16}",card)) or not re.fullmatch(r"https://[A-Za-z0-9.-]+\.[A-Za-z]{2,63}",site) or (support and not re.fullmatch(r"@[A-Za-z0-9_]{5,32}",support)) or len(holder)>100:abort(400)
            meta=None
            if token:
                try:meta=api(token,"getMe",{})
                except Exception:
                    abort(400,description="bot_token_invalid")
            if not error:
                with connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    current=config(db)
                    if current["site_managed"]:site=current["site"]
                    if meta:
                        old=setting(db,"bot_id")
                        if old and str(old)!=str(meta["id"]) and db.execute("SELECT 1 FROM payment_orders WHERE status IN ('awaiting','pending')").fetchone():abort(409)
                        if old and str(old)!=str(meta["id"]):
                            db.execute("DELETE FROM tg_links");db.execute("DELETE FROM tg_codes");db.execute("DELETE FROM tg_state");db.execute("DELETE FROM tg_runtime");db.execute("DELETE FROM tg_outbox WHERE sent=0")
                        put(db,"token",box.encrypt(token.encode()));put(db,"bot_id",str(meta["id"]));put(db,"bot_name",meta["username"])
                    for k,v in (("card",card),("cardholder",holder),("site",site),("support",support),("enabled","1" if request.form.get("enabled") and setting(db,"token") else "0"),("chat_payments","0"),("diagnostics_enabled","1" if request.form.get("diagnostics_enabled") else "0")):put(db,k,v)
                return redirect(url_for("telegram_settings"),303)
        with connect() as db:
            cfg=config(db);plans,traffic=catalog(db)
            from diagnostics import runtime
            cfg["diagnostics_enabled"]=setting(db,"diagnostics_enabled","1")
            cfg["diagnostics_linked"]=owner_chat(db) is not None
            cfg["diagnostics_pending"]=db.execute("SELECT count(*) FROM operational_events WHERE sent=0").fetchone()[0]
            cfg["diagnostics_last_sent"]=runtime(db,"last_sent")
            cfg["diagnostics_attempts"]=runtime(db,"attempts")
            last=db.execute("SELECT value FROM tg_runtime WHERE key=\'last_ok\'").fetchone()
            cfg["online"]=bool(last and cfg["enabled"]=="1" and int(time.time())-int(last[0])<60)
        return render_template("telegram_settings.html",page="telegram_settings",cfg=cfg,plans=plans,traffic=traffic,error=error)
    @app.post("/admin/prices")
    def update_prices():
        owner()
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for key in PLANS:
                value=request.form.get(key,"")
                if not re.fullmatch(r"[0-9]{1,9}",value) or not 1000<=int(value)<=100000000:abort(400)
                db.execute("INSERT INTO billing_prices VALUES (?,?) ON CONFLICT(product) DO UPDATE SET price=excluded.price",(key,int(value)))
        return redirect(url_for("telegram_settings"),303)
    @app.get("/transactions")
    def transactions():
        current=max(1,min(100000,request.args.get("p",1,type=int)))
        filters=transaction_filters(request.args)
        export=request.args.get("export")=="csv"
        transaction_error=False
        try:
            with connect() as db:rows=[] if filters["invalid_range"] else history(db,None if g.admin else g.user["id"],current,filters=filters,export=export)
        except sqlite3.Error:
            rows=[]
            transaction_error=True
        if export and not filters["invalid_range"] and not transaction_error:return transaction_csv(rows)
        return render_template("transactions.html",page="transactions",rows=rows[:50],stamp=stamp,current=current,more=len(rows)>50,filters=filters,transaction_error=transaction_error),503 if transaction_error else 200
    @app.get("/admin/users")
    def user_directory():
        owner()
        current=max(1,min(100000,request.args.get("p",1,type=int)))
        with connect() as db:
            rows=db.execute("""SELECT u.id,u.username,u.first_name,u.last_name,u.email,u.created,u.role,u.plan,u.subscription_start,u.subscription_end,u.traffic_gb,u.traffic_bytes,
              l.telegram_id,t.ingress_bytes,t.iran_bytes,t.updated,(SELECT count(*) FROM cluster_destinations d WHERE d.user_id=u.id) AS outputs,
              (SELECT count(*) FROM payment_orders p WHERE p.user_id=u.id) AS orders FROM users u LEFT JOIN tg_links l ON l.user_id=u.id LEFT JOIN usage_totals t ON t.user_id=u.id ORDER BY u.id DESC LIMIT 51 OFFSET ?""",((current-1)*50,)).fetchall()
        return render_template("users.html",page="user_directory",rows=rows[:50],stamp=stamp,current=current,more=len(rows)>50)
    @app.get("/admin/card/<int:oid>/receipt")
    def card_receipt(oid):
        owner()
        with connect() as db:
            row=db.execute("SELECT receipt,receipt_bot FROM payment_orders WHERE id=?",(oid,)).fetchone()
            token=setting(db,"token");bot=setting(db,"bot_id")
        if not row or not row["receipt"] or not token or str(row["receipt_bot"])!=str(bot):abort(404)
        from telegram_bot import receipt_bytes
        try:data=receipt_bytes(box.decrypt(token).decode(),box.decrypt(row["receipt"]).decode())
        except Exception:abort(503)
        return Response(data,mimetype="image/jpeg",headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
    @app.post("/admin/card/<int:oid>/<action>")
    def card_review(oid,action):
        uid=owner()
        if action not in ("approve","reject"):abort(404)
        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE");review(db,uid,oid,action=="approve")
        except ValueError:abort(409,description="order_conflict")
        return redirect(url_for("transactions"),303)
    @app.post("/card/order")
    def card_order():
        uid=customer()
        kind=request.form.get("kind","");product=request.form.get("product","")
        amount=request.form.get("amount","0")
        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE");row=new_order(db,uid,kind,product,int(amount),request.form.get("nonce",""),request.form.get("traffic_quote","") if kind=="traffic" else None)
        except (ValueError,OverflowError):return form_failure(409,"traffic_order_unavailable" if kind=="traffic" else "plan_order_unavailable",url_for("traffic_shop" if kind=="traffic" else "subscriptions",notice="card_unavailable"))
        return redirect(url_for("card_detail",oid=row["id"]),303)
    @app.get("/card/<int:oid>")
    def card_detail(oid):
        with connect() as db:
            row=db.execute("SELECT * FROM payment_orders WHERE id=? AND user_id=?",(oid,customer())).fetchone();cfg=config(db)
            scope_names=[n[0] for n in db.execute("SELECT n.name FROM traffic_order_nodes x JOIN nodes n ON n.id=x.node_id WHERE x.order_id=? ORDER BY n.id",(oid,))]
        if not row:abort(404)
        return render_template("card.html",page="transactions",row=row,cfg=cfg,scope_names=scope_names)
    @app.post("/card/<int:oid>/cancel")
    def card_cancel(oid):
        with connect() as db:
            db.execute("UPDATE payment_orders SET status='cancelled',reviewed=? WHERE id=? AND user_id=? AND status='awaiting'",(int(time.time()),oid,customer()))
        return redirect(url_for("transactions"),303)
