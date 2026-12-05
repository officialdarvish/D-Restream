"""Direct card-order storefront; legacy financial records retained for reconciliation."""
import secrets,time,re,sqlite3
from flask import abort,g,render_template,request,redirect,url_for,current_app

PLANS={
 "bronze":dict(fa="برونز",en="Bronze",outputs=2,price=250000,ingress_gb=200),
 "silver":dict(fa="سیلور",en="Silver",outputs=3,price=350000,ingress_gb=250),
 "gold":dict(fa="طلایی",en="Gold",outputs=4,price=450000,ingress_gb=300),
 "platinum":dict(fa="پلاتینیوم",en="Platinum",outputs=5,price=550000,ingress_gb=350)}
TRAFFIC={10:60000,20:100000,30:150000,40:190000,50:230000,60:270000,80:360000,100:450000,150:675000,200:900000}
PERIOD=30*86400
UPGRADE_GIFT=2*86400
def init_billing(db):
    cols={r["name"] for r in db.execute("PRAGMA table_info(users)")}
    for name,decl in (("plan","TEXT"),("traffic_gb","INTEGER NOT NULL DEFAULT 0"),("traffic_bytes","INTEGER NOT NULL DEFAULT 0 CHECK(traffic_bytes>=0)")):
        if name not in cols: db.execute("ALTER TABLE users ADD COLUMN "+name+" "+decl)
    db.execute("""CREATE TABLE IF NOT EXISTS plan_quotas(
        user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        subscription_start INTEGER NOT NULL, plan TEXT NOT NULL,
        total_bytes INTEGER NOT NULL CHECK(total_bytes>=0),
        used_bytes INTEGER NOT NULL DEFAULT 0 CHECK(used_bytes>=0))""")
    db.execute("""CREATE TABLE IF NOT EXISTS wallet_entries(
        id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
        kind TEXT NOT NULL, amount INTEGER NOT NULL, reference TEXT NOT NULL UNIQUE,
        created INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS topups(
        id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
        amount INTEGER NOT NULL CHECK(amount>0), status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','approved','rejected')), created INTEGER NOT NULL,
        reviewed INTEGER, reviewer INTEGER REFERENCES users(id))""")
    db.execute("CREATE TABLE IF NOT EXISTS billing_prices(product TEXT PRIMARY KEY,price INTEGER NOT NULL CHECK(price>0))")
    db.execute("""CREATE TABLE IF NOT EXISTS purchase_requests(
        nonce TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
        created INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS extension_batches(
        nonce TEXT PRIMARY KEY, actor INTEGER NOT NULL REFERENCES users(id), scope TEXT NOT NULL, target INTEGER,
        days INTEGER NOT NULL, created INTEGER NOT NULL, affected INTEGER NOT NULL DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS extension_audit(
        batch TEXT NOT NULL REFERENCES extension_batches(nonce), user_id INTEGER NOT NULL REFERENCES users(id),
        old_end INTEGER, new_end INTEGER NOT NULL, plan TEXT NOT NULL, PRIMARY KEY(batch,user_id))""")
def extend_subscriptions(db,actor,scope,target,days,nonce,fallback="",now=None):
    if not db.execute("SELECT 1 FROM users WHERE id=? AND role IN ('owner','admin')",(actor,)).fetchone():raise PermissionError()
    if type(days) is not int or not 1<=days<=365 or scope not in ("single","active","all") or not re.fullmatch(r"[A-Za-z0-9_-]{32}",nonce):raise ValueError("invalid extension")
    if scope=="single" and (type(target) is not int or target<=0):raise ValueError("invalid target")
    if scope!="single":target=None
    if fallback and fallback not in PLANS:raise ValueError("invalid plan")
    old=db.execute("SELECT * FROM extension_batches WHERE nonce=?",(nonce,)).fetchone()
    if old:
        if (old["actor"],old["scope"],old["target"],old["days"])!=(actor,scope,target,days):raise ValueError("reference mismatch")
        return old["affected"]
    now=int(time.time()) if now is None else now
    sql="SELECT id,plan,subscription_start,subscription_end FROM users WHERE role='user'"
    args=[]
    if scope=="single":sql+=" AND id=?";args.append(target)
    if scope=="active":sql+=" AND plan IN ('bronze','silver','gold','platinum') AND subscription_start<=? AND subscription_end>?";args.extend((now,now))
    rows=db.execute(sql,args).fetchall()
    if not rows:raise ValueError("no eligible users")
    if any(r["plan"] not in PLANS for r in rows) and not fallback:raise ValueError("select a plan for unsubscribed users")
    db.execute("INSERT INTO extension_batches VALUES (?,?,?,?,?,?,?)",(nonce,actor,scope,target,days,now,len(rows)))
    for row in rows:
        plan=row["plan"] if row["plan"] in PLANS else fallback
        active=bool(row["plan"] in PLANS and row["subscription_start"] is not None and row["subscription_start"]<=now and row["subscription_end"] is not None and row["subscription_end"]>now)
        start=row["subscription_start"] if active else now
        end=(row["subscription_end"] if active else now)+days*86400
        if not active:save_quota(db,row["id"],start,plan,PLANS[plan]["ingress_gb"]*GB,0)
        db.execute("UPDATE users SET plan=?,subscription_start=?,subscription_end=? WHERE id=?",(plan,start,end,row["id"]))
        if not active:db.execute("DELETE FROM cluster_streams WHERE user_id=?",(row["id"],))
        db.execute("UPDATE cluster_destinations SET enabled=0 WHERE user_id=? AND id NOT IN (SELECT id FROM cluster_destinations WHERE user_id=? ORDER BY id LIMIT ?)",(row["id"],row["id"],PLANS[plan]["outputs"]))
        db.execute("INSERT INTO extension_audit VALUES (?,?,?,?,?)",(nonce,row["id"],row["subscription_end"],end,plan))
    return len(rows)
def catalog(db):
    prices={r["product"]:r["price"] for r in db.execute("SELECT product,price FROM billing_prices")}
    return {k:dict(v,price=prices.get(k,v["price"])) for k,v in PLANS.items()}, {k:prices.get("gb:"+str(k),v) for k,v in TRAFFIC.items()}

GB=10**9

def quota_state(db,uid,row=None):
    """Existing subscriptions get a fresh allowance when this release is installed.
    No historical usage is retroactively charged."""
    if row is None:
        row=db.execute("SELECT plan,subscription_start,subscription_end FROM users WHERE id=?",(uid,)).fetchone()
    if not row or row["plan"] not in PLANS or row["subscription_start"] is None:
        return dict(total=0,used=0,remaining=0)
    q=db.execute("SELECT total_bytes,used_bytes FROM plan_quotas WHERE user_id=? AND subscription_start=? AND plan=?",
        (uid,row["subscription_start"],row["plan"])).fetchone()
    total,used=(q[0],q[1]) if q else (PLANS[row["plan"]]["ingress_gb"]*GB,0)
    return dict(total=total,used=used,remaining=max(0,total-used))

def save_quota(db,uid,start,plan,total,used):
    db.execute("""INSERT INTO plan_quotas VALUES (?,?,?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET subscription_start=excluded.subscription_start,
        plan=excluded.plan,total_bytes=excluded.total_bytes,used_bytes=excluded.used_bytes""",
        (uid,start,plan,total,used))

def charge_plan_usage(db,uid,delta,now):
    if delta<=0:return
    row,limit=entitlement(db,uid,now)
    if not limit:return
    q=quota_state(db,uid,row)
    save_quota(db,uid,row["subscription_start"],row["plan"],q["total"],q["used"]+delta)

def plan_quote(row,limit,plans,target):
    """Full catalog price difference; no proration or downgrade credit."""
    if target not in plans:raise ValueError("unknown plan")
    price=plans[target]["price"]
    if not limit:return dict(action="buy",amount=price,gift=0)
    current=row["plan"]
    if current==target:return dict(action="renew",amount=price,gift=0)
    if plans[target]["outputs"]<=plans[current]["outputs"]:
        return dict(action="downgrade",amount=None,gift=0)
    difference=price-plans[current]["price"]
    if difference<=0:return dict(action="unavailable",amount=None,gift=0)
    return dict(action="upgrade",amount=difference,gift=2)

def activate_upgrade(db,uid,target,source,start,end,now):
    row,_=entitlement(db,uid,now)
    if (not row or source not in PLANS or target not in PLANS
            or PLANS[target]["outputs"]<=PLANS[source]["outputs"]
            or row["plan"]!=source or row["subscription_start"]!=start
            or row["subscription_end"] is None or row["subscription_end"]<end):
        raise ValueError("upgrade account changed")
    # Honor the paid quote even if manual review happens after expiry.
    # An admin extension to the same subscription is preserved.
    new_end=max(now,row["subscription_end"])+UPGRADE_GIFT
    new_start=start if row["subscription_end"]>now else now
    q=quota_state(db,uid,row)
    extra=(PLANS[target]["ingress_gb"]-PLANS[source]["ingress_gb"])*GB
    save_quota(db,uid,new_start,target,q["total"]+extra,q["used"])
    db.execute("UPDATE users SET plan=?,subscription_start=?,subscription_end=? WHERE id=?",
        (target,new_start,new_end,uid))
    return new_end

def activate_plan(db,uid,plan,now):
    row,limit=entitlement(db,uid,now)
    if limit and row["plan"]!=plan:raise ValueError("active_plan")
    start=row["subscription_start"] if limit else now
    end=row["subscription_end"]+PERIOD if limit else now+PERIOD
    q=quota_state(db,uid,row) if limit else dict(total=0,used=0)
    save_quota(db,uid,start,plan,q["total"]+PLANS[plan]["ingress_gb"]*GB,q["used"])
    db.execute("UPDATE users SET plan=?,subscription_start=?,subscription_end=? WHERE id=?",(plan,start,end,uid))
    if not limit:db.execute("DELETE FROM cluster_streams WHERE user_id=?",(uid,))
    db.execute("UPDATE cluster_destinations SET enabled=0 WHERE user_id=? AND id NOT IN (SELECT id FROM cluster_destinations WHERE user_id=? ORDER BY id LIMIT ?)",(uid,uid,PLANS[plan]["outputs"]))

def entitlement(db,uid,now=None):
    now=int(time.time()) if now is None else now
    row=db.execute("SELECT plan,subscription_start,subscription_end,traffic_gb,traffic_bytes FROM users WHERE id=?",(uid,)).fetchone()
    if not row:return None,0
    plan=PLANS.get(row["plan"])
    active=bool(plan and row["subscription_start"] is not None and row["subscription_start"]<=now and row["subscription_end"] is not None and row["subscription_end"]>now)
    return row,plan["outputs"] if active else 0
def install_billing(app,connect):
    def customer():
        if not g.user or g.admin: abort(403)
        return g.user["id"]
    def page(kind):
        uid=customer()
        with connect() as db:
            row,limit=entitlement(db,uid)
            plans,traffic=catalog(db)
            ready=traffic_ready(db)
            quota=quota_state(db,uid,row) if limit else dict(total=0,used=0,remaining=0)
            quotes={k:plan_quote(row,limit,plans,k) for k in plans}
            pending=db.execute("SELECT id FROM payment_orders WHERE user_id=? AND kind='plan' AND status IN ('awaiting','pending') ORDER BY id LIMIT 1",(uid,)).fetchone()
        return render_template("billing.html",quota=quota,quotes=quotes,pending_plan=pending,page=kind,account=row,limit=limit,plans=plans,traffic=traffic,traffic_ready=ready,nonce=secrets.token_urlsafe(24),notice=request.args.get("notice",""))
    @app.get("/subscriptions")
    def subscriptions():return page("subscriptions")
    @app.get("/traffic")
    def traffic_shop():return page("traffic_shop")
    @app.route("/admin/subscriptions",methods=["GET","POST"])
    def subscription_admin():
        if not g.admin:abort(403)
        if request.method=="POST":
            scope=request.form.get("scope","")
            if scope!="single" and request.form.get("confirm_bulk")!="yes":abort(400)
            try:
                days=int(request.form.get("days",""))
                target=int(request.form.get("target","0")) if scope=="single" else None
                with connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    count=extend_subscriptions(db,g.user["id"],scope,target,days,request.form.get("nonce",""),request.form.get("fallback",""))
            except PermissionError:abort(403)
            except sqlite3.Error:
                current_app.logger.exception("Subscription extension failed for actor=%s",g.user["id"])
                return redirect(url_for("subscription_admin",notice="database_error",q=request.form.get("q","")[:254]),303)
            except (ValueError,OverflowError):return redirect(url_for("subscription_admin",notice="invalid"),303)
            return redirect(url_for("subscription_admin",notice="done",count=count,q=request.form.get("q","")[:254]),303)
        q=request.args.get("q","").strip()[:254]
        now=int(time.time())
        with connect() as db:
            rows=db.execute("SELECT id,username,email,plan,subscription_start,subscription_end FROM users WHERE role='user' AND (instr(lower(username),lower(?))>0 OR instr(lower(COALESCE(email,'')),lower(?))>0) ORDER BY username LIMIT 50",(q,q)).fetchall() if q else []
            totals=db.execute("SELECT count(*) AS total,COALESCE(sum(CASE WHEN plan IN ('bronze','silver','gold','platinum') AND subscription_start<=? AND subscription_end>? THEN 1 ELSE 0 END),0) AS active FROM users WHERE role='user'",(now,now)).fetchone()
            recent=db.execute("SELECT b.*,u.username AS actor_name FROM extension_batches b JOIN users u ON u.id=b.actor ORDER BY b.created DESC LIMIT 20").fetchall()
        from telegram_payments import stamp
        return render_template("subscription_admin.html",page="subscription_admin",rows=rows,q=q,totals=totals,plans=PLANS,recent=recent,stamp=stamp,now=now,nonce=secrets.token_urlsafe,affected_count=max(0,request.args.get("count",0,type=int)))
    @app.get("/admin/billing")
    def billing_admin():
        if not g.admin:abort(403)
        from telegram_payments import history,stamp,financial_period
        period=max(0,min(120,request.args.get("period",0,type=int)))
        current=max(1,min(100000,request.args.get("p",1,type=int)))
        now=int(time.time())
        end=now+1-period*PERIOD
        start=end-PERIOD
        with connect() as db:
            report=financial_period(db,start,end)
            rows=history(db,None,current,start,end)
        return render_template("billing_admin.html",page="billing_admin",rows=rows[:50],stamp=stamp,current=current,more=len(rows)>50,period=period,start=start,end=end,report=report)

def traffic_ready(db):
    return bool(db.execute("SELECT 1 FROM nodes WHERE traffic_mode='iran' AND meter_version>=1 AND relay_ready=1 AND maintenance=0 AND last_seen>? LIMIT 1",(int(time.time())-20,)).fetchone())

