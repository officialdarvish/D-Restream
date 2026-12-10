"""Direct card-order storefront; legacy financial records retained for reconciliation."""
import secrets,time,re,sqlite3,hashlib
from flask import abort,g,render_template,request,redirect,url_for,current_app
from error_notices import form_failure

PLANS={
 "bronze":dict(fa="برنز",en="Bronze",outputs=2,price=250000,ingress_gb=200),
 "silver":dict(fa="سیلور",en="Silver",outputs=3,price=350000,ingress_gb=250),
 "gold":dict(fa="طلایی",en="Gold",outputs=4,price=450000,ingress_gb=300),
 "platinum":dict(fa="پلاتینیوم",en="Platinum",outputs=5,price=550000,ingress_gb=350)}
PERIOD=30*86400
UPGRADE_GIFT=2*86400
def init_billing(db):
    cols={r["name"] for r in db.execute("PRAGMA table_info(users)")}
    for name,decl in (("plan","TEXT"),("traffic_gb","INTEGER NOT NULL DEFAULT 0"),("traffic_bytes","INTEGER NOT NULL DEFAULT 0 CHECK(traffic_bytes>=0)")):
        if name not in cols: db.execute("ALTER TABLE users ADD COLUMN "+name+" "+decl)
    db.execute("CREATE TABLE IF NOT EXISTS traffic_packages(id INTEGER PRIMARY KEY AUTOINCREMENT,gb INTEGER NOT NULL CHECK(gb>0),price INTEGER NOT NULL CHECK(price>0),enabled INTEGER NOT NULL DEFAULT 1)")
    if "revision" not in {r["name"] for r in db.execute("PRAGMA table_info(traffic_packages)")}:
        db.execute("ALTER TABLE traffic_packages ADD COLUMN revision INTEGER NOT NULL DEFAULT 1")
    db.execute("CREATE TABLE IF NOT EXISTS traffic_package_nodes(package_id INTEGER NOT NULL REFERENCES traffic_packages(id),node_id INTEGER NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,PRIMARY KEY(package_id,node_id))")
    db.execute("CREATE TABLE IF NOT EXISTS traffic_order_nodes(order_id INTEGER NOT NULL REFERENCES payment_orders(id),node_id INTEGER NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,PRIMARY KEY(order_id,node_id))")
    db.execute("CREATE TABLE IF NOT EXISTS traffic_grants(order_id INTEGER PRIMARY KEY REFERENCES payment_orders(id),user_id INTEGER NOT NULL REFERENCES users(id),total INTEGER NOT NULL,remaining INTEGER NOT NULL CHECK(remaining>=0))")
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
    return {k:dict(v,price=prices.get(k,v["price"])) for k,v in PLANS.items()}, {}

GB=10**9

def traffic_packages(db,enabled_only=True):
    rows=db.execute("SELECT * FROM traffic_packages"+(" WHERE enabled=1" if enabled_only else "")+" ORDER BY id").fetchall()
    result=[]
    for r in rows:
        nodes=db.execute("SELECT n.id,n.name,n.domain,n.meter_version,n.relay_ready,n.maintenance,n.last_seen FROM traffic_package_nodes p JOIN nodes n ON n.id=p.node_id WHERE p.package_id=? ORDER BY n.id",(r["id"],)).fetchall()
        d=dict(r);d["nodes"]=nodes
        d["quote_token"]=hashlib.sha256((":"+":".join(map(str,(r["id"],r["revision"],r["gb"],r["price"],*(n["id"] for n in nodes))))).encode()).hexdigest()
        d["ready"]=any(n["domain"] and n["meter_version"]>=1 and n["relay_ready"] and not n["maintenance"] and (n["last_seen"] or 0)>int(time.time())-20 for n in nodes)
        result.append(d)
    return result

class PackageConflict(ValueError):
    pass

def validate_traffic_package(db,gb,price,node_ids,enabled=True):
    if type(gb) is not int or not 1<=gb<=100000 or type(price) is not int or not 1000<=price<=100000000 or len(node_ids)>100 or (enabled and not node_ids):
        raise ValueError("invalid package")
    ids=set(node_ids)
    if any(type(n) is not int or n<=0 for n in ids):raise ValueError("invalid node")
    for nid in ids:
        if not db.execute("SELECT 1 FROM nodes WHERE id=? AND domain IS NOT NULL",(nid,)).fetchone():raise ValueError("invalid node")
    return sorted(ids)

def add_traffic_package(db,gb,price,node_ids,enabled=True):
    ids=validate_traffic_package(db,gb,price,node_ids,enabled)
    pid=db.execute("INSERT INTO traffic_packages(gb,price,enabled) VALUES (?,?,?)",(gb,price,int(enabled))).lastrowid
    db.executemany("INSERT INTO traffic_package_nodes VALUES (?,?)",[(pid,n) for n in ids])
    return pid

def edit_traffic_package(db,pid,revision,gb,price,node_ids,enabled):
    # Caller holds an IMMEDIATE transaction. Validate everything before changing
    # the catalog; paid and pending orders have independent immutable snapshots.
    ids=validate_traffic_package(db,gb,price,node_ids,enabled)
    if db.execute("UPDATE traffic_packages SET gb=?,price=?,enabled=?,revision=revision+1 WHERE id=? AND revision=?",(gb,price,int(enabled),pid,revision)).rowcount!=1:
        raise PackageConflict("stale or missing package")
    db.execute("DELETE FROM traffic_package_nodes WHERE package_id=?",(pid,))
    db.executemany("INSERT INTO traffic_package_nodes VALUES (?,?)",[(pid,n) for n in ids])

def set_traffic_package_enabled(db,pid,revision,enabled):
    row=db.execute("SELECT * FROM traffic_packages WHERE id=?",(pid,)).fetchone()
    if not row or row["revision"]!=revision:raise PackageConflict("stale or missing package")
    ids=[r[0] for r in db.execute("SELECT node_id FROM traffic_package_nodes WHERE package_id=?",(pid,))]
    if enabled:validate_traffic_package(db,row["gb"],row["price"],ids,True)
    db.execute("UPDATE traffic_packages SET enabled=?,revision=revision+1 WHERE id=? AND revision=?",(int(enabled),pid,revision))

def scoped_balance(db,uid,nid):
    return db.execute("SELECT COALESCE(sum(g.remaining),0) FROM traffic_grants g JOIN traffic_order_nodes n ON n.order_id=g.order_id WHERE g.user_id=? AND n.node_id=?",(uid,nid)).fetchone()[0]

def scoped_consume(db,uid,nid,amount):
    if amount<=0:return 0
    for row in db.execute("SELECT g.order_id,g.remaining FROM traffic_grants g JOIN traffic_order_nodes n ON n.order_id=g.order_id WHERE g.user_id=? AND n.node_id=? AND g.remaining>0 ORDER BY g.order_id",(uid,nid)).fetchall():
        take=min(amount,row["remaining"])
        db.execute("UPDATE traffic_grants SET remaining=remaining-? WHERE order_id=?",(take,row["order_id"]))
        amount-=take
        if not amount:break
    return amount

def node_allowance(db,uid,node,account):
    base=quota_state(db,uid,account)["remaining"]
    extra=scoped_balance(db,uid,node["id"])
    if node["traffic_mode"]=="iran":
        # Retain the domestic-package condition; old credits stay Iran-only.
        return min(base+extra,account["traffic_bytes"]+extra)
    return base+extra

def account_node_allowance(db,uid,node,account):
    return node["meter_version"]>=1 and node_allowance(db,uid,node,account)>0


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
            packages=traffic_packages(db)
            grants=db.execute("SELECT g.*,group_concat(n.name,', ') AS names FROM traffic_grants g LEFT JOIN traffic_order_nodes x ON x.order_id=g.order_id LEFT JOIN nodes n ON n.id=x.node_id WHERE g.user_id=? GROUP BY g.order_id ORDER BY g.order_id DESC",(uid,)).fetchall()
            quota=quota_state(db,uid,row) if limit else dict(total=0,used=0,remaining=0)
            quotes={k:plan_quote(row,limit,plans,k) for k in plans}
            pending=db.execute("SELECT id,upgrade_from,upgrade_start,upgrade_end FROM payment_orders WHERE user_id=? AND kind='plan' AND status IN ('awaiting','pending') ORDER BY id LIMIT 1",(uid,)).fetchone()
        return render_template("billing.html",quota=quota,quotes=quotes,pending_plan=pending,page=kind,account=row,limit=limit,plans=plans,traffic=traffic,packages=packages,grants=grants,traffic_ready=ready,nonce=secrets.token_urlsafe(24),notice=request.args.get("notice",""))
    @app.get("/subscriptions")
    def subscriptions():return page("subscriptions")
    @app.get("/traffic")
    def traffic_shop():return page("traffic_shop")
    @app.route("/admin/traffic",methods=["GET","POST"])
    def traffic_admin():
        if not g.admin:abort(403)
        if request.method=="POST":
            action=request.form.get("action","")
            try:
                with connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    if action=="add":
                        add_traffic_package(db,int(request.form["gb"]),int(request.form["price"]),[int(n) for n in request.form.getlist("nodes")],request.form.get("enabled")=="1")
                    elif action=="edit":
                        edit_traffic_package(db,int(request.form["id"]),int(request.form["revision"]),int(request.form["gb"]),int(request.form["price"]),[int(n) for n in request.form.getlist("nodes")],request.form.get("enabled")=="1")
                    elif action in ("enable","disable"):
                        set_traffic_package_enabled(db,int(request.form["id"]),int(request.form["revision"]),action=="enable")
                    else:raise ValueError("unknown action")
            except PackageConflict:abort(409,description="traffic_package_conflict")
            except (ValueError,KeyError,OverflowError):abort(400,description="traffic_package_invalid")
            return redirect(url_for("traffic_admin",saved=action),303)
        with connect() as db:
            nodes=db.execute("SELECT id,name,domain,traffic_mode FROM nodes WHERE domain IS NOT NULL ORDER BY name,id").fetchall()
            packages=traffic_packages(db,False)
        return render_template("traffic_admin.html",page="traffic_admin",nodes=nodes,packages=packages,saved=request.args.get("saved",""))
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
                return form_failure(500,"extension_database",url_for("subscription_admin",notice="database_error",q=request.form.get("q","")[:254]))
            except (ValueError,OverflowError):return form_failure(400,"extension_invalid",url_for("subscription_admin",notice="invalid"))
            return redirect(url_for("subscription_admin",notice="done",count=count,q=request.form.get("q","")[:254]),303)
        q=request.args.get("q","").strip()[:254]
        now=int(time.time())
        with connect() as db:
            rows=db.execute("SELECT id,username,email,plan,subscription_start,subscription_end FROM users WHERE role='user' AND (instr(lower(username),lower(?))>0 OR instr(lower(COALESCE(email,'')),lower(?))>0) ORDER BY username,id LIMIT 51",(q,q)).fetchall() if q else []
            totals=db.execute("SELECT count(*) AS total,COALESCE(sum(CASE WHEN plan IN ('bronze','silver','gold','platinum') AND subscription_start<=? AND subscription_end>? THEN 1 ELSE 0 END),0) AS active FROM users WHERE role='user'",(now,now)).fetchone()
            recent=db.execute("SELECT b.*,u.username AS actor_name FROM extension_batches b JOIN users u ON u.id=b.actor ORDER BY b.created DESC LIMIT 20").fetchall()
        from telegram_payments import stamp
        return render_template("subscription_admin.html",page="subscription_admin",rows=rows[:50],more_customers=len(rows)>50,q=q,totals=totals,plans=PLANS,recent=recent,stamp=stamp,now=now,nonce=secrets.token_urlsafe,affected_count=max(0,request.args.get("count",0,type=int)))
    @app.get("/admin/billing")
    def billing_admin():
        if not g.admin:abort(403)
        from telegram_payments import history,stamp,financial_period,transaction_filters,transaction_csv,weekly_sales
        period=max(0,min(120,request.args.get("period",0,type=int)))
        current=max(1,min(100000,request.args.get("p",1,type=int)))
        now=int(time.time())
        end=now+1-period*PERIOD
        start=end-PERIOD
        filters=transaction_filters(request.args)
        export=request.args.get("export")=="csv"
        transaction_error=False
        with connect() as db:
            report=financial_period(db,start,end)
            weeks=weekly_sales(db,start,end)
            try:
                rows=[] if filters["invalid_range"] else history(db,None,current,start,end,filters=filters,export=export)
            except sqlite3.Error:
                rows=[]
                transaction_error=True
        if export and not filters["invalid_range"] and not transaction_error:return transaction_csv(rows)
        return render_template("billing_admin.html",page="billing_admin",rows=rows[:50],stamp=stamp,current=current,more=len(rows)>50,period=period,start=start,end=end,report=report,weeks=weeks,filters=filters,transaction_error=transaction_error),503 if transaction_error else 200

def traffic_ready(db):
    return any(p['ready'] for p in traffic_packages(db))

