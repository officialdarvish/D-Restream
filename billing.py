"""Direct card-order storefront; legacy financial records retained for reconciliation."""
import secrets,time,re
from flask import abort,g,render_template,request,redirect,url_for

PLANS={
 "bronze":dict(fa="برونز",en="Bronze",outputs=2,price=250000),
 "silver":dict(fa="سیلور",en="Silver",outputs=3,price=350000),
 "gold":dict(fa="طلایی",en="Gold",outputs=4,price=450000),
 "platinum":dict(fa="پلاتینیوم",en="Platinum",outputs=5,price=550000)}
TRAFFIC={10:60000,20:100000,30:150000,40:190000,50:230000,60:270000,80:360000,100:450000,150:675000,200:900000}
PERIOD=30*86400
def init_billing(db):
    cols={r["name"] for r in db.execute("PRAGMA table_info(users)")}
    for name,decl in (("plan","TEXT"),("traffic_gb","INTEGER NOT NULL DEFAULT 0"),("traffic_bytes","INTEGER NOT NULL DEFAULT 0 CHECK(traffic_bytes>=0)")):
        if name not in cols: db.execute("ALTER TABLE users ADD COLUMN "+name+" "+decl)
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
def catalog(db):
    prices={r["product"]:r["price"] for r in db.execute("SELECT product,price FROM billing_prices")}
    return {k:dict(v,price=prices.get(k,v["price"])) for k,v in PLANS.items()}, {k:prices.get("gb:"+str(k),v) for k,v in TRAFFIC.items()}

def activate_plan(db,uid,plan,now):
    row,limit=entitlement(db,uid,now)
    if limit and row["plan"]!=plan:raise ValueError("active_plan")
    start=row["subscription_start"] if limit else now
    end=row["subscription_end"]+PERIOD if limit else now+PERIOD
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
        return render_template("billing.html",page=kind,account=row,limit=limit,plans=plans,traffic=traffic,traffic_ready=ready,nonce=secrets.token_urlsafe(24),notice=request.args.get("notice",""))
    @app.get("/subscriptions")
    def subscriptions():return page("subscriptions")
    @app.get("/traffic")
    def traffic_shop():return page("traffic_shop")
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

