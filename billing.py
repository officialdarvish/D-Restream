"""Integer-toman billing, atomic wallet purchases and owner-approved top-ups."""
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
    row=db.execute("SELECT plan,subscription_start,subscription_end,wallet_toman,traffic_gb,traffic_bytes FROM users WHERE id=?",(uid,)).fetchone()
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
            requests=db.execute("SELECT id,amount,status FROM topups WHERE user_id=? ORDER BY id DESC LIMIT 20",(uid,)).fetchall()
        return render_template("billing.html",page=kind,account=row,limit=limit,plans=plans,traffic=traffic,traffic_ready=ready,topups=requests,nonce=secrets.token_urlsafe(24),traffic_nonces={gb:secrets.token_urlsafe(24) for gb in traffic},notice=request.args.get("notice",""))
    @app.get("/subscriptions")
    def subscriptions():return page("subscriptions")
    @app.get("/traffic")
    def traffic_shop():return page("traffic_shop")
    @app.get("/wallet")
    def wallet():return page("wallet")
    @app.post("/wallet/request")
    def topup_request():
        uid=customer()
        raw=request.form.get("amount","").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","01234567890123456789"))
        if not re.fullmatch(r"[0-9]{1,9}",raw) or not 1000<=int(raw)<=100000000:abort(400)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM topups WHERE user_id=? AND status='pending'",(uid,)).fetchone()[0]>=3:abort(409)
            tid=db.execute("INSERT INTO topups(user_id,amount,created) VALUES (?,?,?)",(uid,int(raw),int(time.time()))).lastrowid
            from telegram_payments import notify
            notify(db,uid,"درخواست شارژ کیف پول #"+str(tid),"topup-request:"+str(tid))
        return redirect(url_for("wallet",notice="requested"),303)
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
    @app.post("/admin/billing/<int:i>/<action>")
    def review_topup(i,action):
        if not g.user or g.user["role"]!="owner":abort(403)
        if action not in ("approve","reject"):abort(404)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM topups WHERE id=? AND status='pending'",(i,)).fetchone()
            if not row:abort(409)
            now=int(time.time())
            db.execute("UPDATE topups SET status=?,reviewed=?,reviewer=? WHERE id=?",("approved" if action=="approve" else "rejected",now,g.user["id"],i))
            if action=="approve":
                db.execute("UPDATE users SET wallet_toman=wallet_toman+? WHERE id=?",(row["amount"],row["user_id"]))
                db.execute("INSERT INTO wallet_entries(user_id,kind,amount,reference,created) VALUES (?,?,?,?,?)",(row["user_id"],"topup",row["amount"],"topup:"+str(i),now))
            from telegram_payments import notify
            notify(db,row["user_id"],"وضعیت درخواست شارژ #"+str(i)+": "+("تأیید" if action=="approve" else "رد"),"topup-review:"+str(i))
        return redirect(url_for("billing_admin"),303)
    @app.post("/subscriptions/buy/<plan>")
    def buy_plan(plan):
        uid=customer()
        if plan not in PLANS:abort(404)
        nonce=request.form.get("nonce","")
        if not re.fullmatch(r"[A-Za-z0-9_-]{32}",nonce):abort(400)
        now=int(time.time())
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row,limit=entitlement(db,uid,now)
            item=catalog(db)[0][plan]
            prior=db.execute("SELECT user_id FROM purchase_requests WHERE nonce=?",(nonce,)).fetchone()
            if prior:
                if prior["user_id"]!=uid:abort(409)
                return redirect(url_for("subscriptions",notice="purchased"),303)
            failure="active_plan" if limit and row["plan"]!=plan else "insufficient" if row["wallet_toman"]<item["price"] else None
            if failure:
                db.execute("INSERT OR IGNORE INTO payment_failures(user_id,product,amount,reason,created,nonce) VALUES (?,?,?,?,?,?)",(uid,plan,item["price"],failure,now,nonce))
                return redirect(url_for("subscriptions",notice=failure),303)
            db.execute("INSERT INTO purchase_requests VALUES (?,?,?)",(nonce,uid,now))
            activate_plan(db,uid,plan,now)
            db.execute("UPDATE users SET wallet_toman=wallet_toman-? WHERE id=?",(item["price"],uid))
            db.execute("INSERT INTO wallet_entries(user_id,kind,amount,reference,created) VALUES (?,?,?,?,?)",(uid,"subscription",-item["price"],"subscription:"+nonce,now))
            from telegram_payments import notify
            notify(db,uid,"خرید یا تمدید اشتراک "+plan+" — "+str(item["price"])+" تومان","web:"+nonce)
        return redirect(url_for("subscriptions",notice="purchased"),303)
    @app.post("/traffic/buy/<int:gb>")
    def buy_traffic(gb):
        uid=customer()
        if gb not in TRAFFIC:abort(404)
        nonce=request.form.get("nonce","")
        if not re.fullmatch(r"[A-Za-z0-9_-]{32}",nonce):abort(400)
        now=int(time.time())
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            prior=db.execute("SELECT user_id FROM purchase_requests WHERE nonce=?",(nonce,)).fetchone()
            if prior:
                if prior[0]!=uid:abort(409)
                return redirect(url_for("traffic_shop",notice="purchased"),303)
            if not traffic_ready(db):return redirect(url_for("traffic_shop",notice="traffic_unavailable"),303)
            price=catalog(db)[1][gb]
            if not db.execute("UPDATE users SET wallet_toman=wallet_toman-?,traffic_bytes=traffic_bytes+? WHERE id=? AND wallet_toman>=?",(price,gb*10**9,uid,price)).rowcount:
                db.execute("INSERT OR IGNORE INTO payment_failures(user_id,product,amount,reason,created,nonce) VALUES (?,?,?,?,?,?)",(uid,"gb:"+str(gb),price,"insufficient",now,nonce))
                return redirect(url_for("traffic_shop",notice="insufficient"),303)
            db.execute("INSERT INTO purchase_requests VALUES (?,?,?)",(nonce,uid,now))
            db.execute("INSERT INTO wallet_entries(user_id,kind,amount,reference,created) VALUES (?,?,?,?,?)",(uid,"traffic",-price,"traffic:"+nonce,now))
            from telegram_payments import notify
            notify(db,uid,"خرید حجم ایران "+str(gb)+" GB — "+str(price)+" تومان","traffic:"+nonce)
        return redirect(url_for("traffic_shop",notice="purchased"),303)

def traffic_ready(db):
    return bool(db.execute("SELECT 1 FROM nodes WHERE traffic_mode='iran' AND meter_version>=1 AND relay_ready=1 AND maintenance=0 AND last_seen>? LIMIT 1",(int(time.time())-20,)).fetchone())

