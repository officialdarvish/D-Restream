"""Read-only Telegram Mini App; no portal-session or payment privileges."""
import hashlib
import hmac
import json
import os
import re
import time
from urllib.parse import parse_qsl

from flask import abort, jsonify, render_template, request
from billing import catalog, entitlement, quota_state, plan_quote, traffic_packages, PERIOD
from telegram_payments import setting
from traffic_stats import report

MAX_AGE = 300
MAX_INIT_DATA = 8192


def telegram_identity(init_data, token, now):
    """Return a verified Telegram ID (never accept a client-supplied account ID)."""
    if not isinstance(init_data, str) or not 1 <= len(init_data) <= MAX_INIT_DATA:
        raise ValueError("invalid Telegram authorization")
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True,
                          max_num_fields=24, errors="strict")
        data = dict(pairs)
        if len(pairs) != len(data) or any(not re.fullmatch(r"[a-z_]+",k) or "\n" in v or "\r" in v for k,v in pairs):
            raise ValueError
        if data.get("chat_type","private") not in ("private","sender") or "chat" in data:
            raise ValueError
        signature = data.pop("hash", "")
        if not re.fullmatch(r"[a-f0-9]{64}", signature):
            raise ValueError
        checked = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
        key = hmac.new(b"WebAppData", token.encode("utf-8"), hashlib.sha256).digest()
        actual = hmac.new(key, checked.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(actual, signature):
            raise ValueError
        date = data.get("auth_date", "")
        if not re.fullmatch(r"[0-9]{1,12}", date) or not -30 <= now - int(date) <= MAX_AGE:
            raise ValueError
        user = json.loads(data.get("user", "null"))
        tid = user.get("id") if isinstance(user, dict) else None
        if type(tid) is not int or not 1 <= tid < 2**52:
            raise ValueError
        return tid
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError("invalid Telegram authorization") from None


def account_snapshot(db, uid, now):
    plans, _ = catalog(db)
    account, limit = entitlement(db, uid, now)
    plan = plans.get(account["plan"]) if limit else None
    q = quota_state(db, uid, account) if limit else {"total": 0, "used": 0, "remaining": 0}
    slots = db.execute("SELECT count(*) FROM cluster_destinations WHERE user_id=? AND enabled=1", (uid,)).fetchone()[0]
    grants = db.execute("""SELECT remaining, total, order_id FROM traffic_grants
        WHERE user_id=? AND remaining>0 ORDER BY order_id DESC LIMIT 20""", (uid,)).fetchall()
    scoped = []
    for grant in grants:
        names = db.execute("""SELECT n.name FROM traffic_order_nodes s JOIN nodes n ON n.id=s.node_id
            WHERE s.order_id=? ORDER BY n.name LIMIT 30""", (grant["order_id"],)).fetchall()
        scoped.append({"remaining": grant["remaining"], "total": grant["total"], "nodes": [row[0] for row in names]})
    orders = db.execute("""SELECT id,kind,product,amount,status,created,traffic_gb_snapshot,upgrade_from,
        receipt IS NOT NULL AS receipt_received FROM payment_orders
        WHERE user_id=? AND kind IN ('plan','traffic') ORDER BY id DESC LIMIT 10""", (uid,)).fetchall()
    order_views=[]
    for row in orders:
        value=dict(row)
        value["nodes"]=[n[0] for n in db.execute("SELECT n.name FROM traffic_order_nodes s JOIN nodes n ON n.id=s.node_id WHERE s.order_id=? ORDER BY n.name",(row["id"],))]
        value["receipt_received"]=bool(value["receipt_received"])
        order_views.append(value)
    quotes=[]
    for key,p in plans.items():
        quote=plan_quote(account,limit,plans,key)
        quotes.append(dict(key=key,name=p["fa"],web_price=p["price"],amount=quote["amount"],action=quote["action"],outputs=p["outputs"],ingress_gb=p["ingress_gb"],days=PERIOD//86400,gift=quote["gift"]))
    packages=[dict(id=p["id"],gb=p["gb"],web_price=p["price"],ready=p["ready"],nodes=[n["name"] for n in p["nodes"]]) for p in traffic_packages(db)]
    traffic=report(db,uid,now=now)
    # A missing row or zero in one unmeasured direction is not evidence of zero use.
    measured={r["day"]:r for r in db.execute("SELECT day,ingress,egress FROM media_usage_daily WHERE scope=?",(uid,))}
    for day in traffic["days"]:
        source=measured.get(day["day"])
        for direction in ("ingress","egress"):
            day[direction]=source[direction] if source and source[direction]>0 else None
    usage=db.execute("SELECT ingress_bytes,updated FROM usage_totals WHERE user_id=?",(uid,)).fetchone()
    traffic["lifetime"]["ingress"]=usage["ingress_bytes"] if usage else None
    traffic["lifetime"]["egress"]=traffic["lifetime"]["egress"] if any(r["egress"]>0 for r in measured.values()) else None
    traffic["last_ingress_sample"]=usage["updated"] if usage else None
    traffic["last_egress_day"]=max((r["day"] for r in measured.values() if r["egress"]>0),default=None)
    tickets=[dict(r) for r in db.execute("""SELECT t.id,t.topic,t.status,t.created,
        (SELECT count(*) FROM tg_support_replies r WHERE r.ticket_id=t.id) AS replies
        FROM tg_support_tickets t WHERE t.user_id=? ORDER BY t.id DESC LIMIT 20""",(uid,))]
    return {
        "subscription": {"plan": plan["fa"] if plan else None,
                         "expires": account["subscription_end"] if plan else None,
                         "outputs_used": slots, "outputs_limit": limit},
        "quota": q,
        "legacy_iran_bytes": account["traffic_bytes"],
        "scoped": scoped,
        "traffic": traffic,
        "plans":quotes, "packages":packages, "orders":order_views, "tickets":tickets,
        "purchases_enabled":False,
    }


def install_miniapp(app, connect, box):
    app.config.setdefault("TELEGRAM_MINIAPP_ENABLED", os.getenv("TELEGRAM_MINIAPP_ENABLED") == "1")

    @app.get("/telegram/miniapp")
    def miniapp_shell():
        if not app.config["TELEGRAM_MINIAPP_ENABLED"]:
            abort(404)
        return render_template("miniapp.html")

    @app.post("/api/telegram/miniapp/overview")
    def miniapp_overview():
        if not app.config["TELEGRAM_MINIAPP_ENABLED"]:
            abort(404)
        if request.content_length is not None and request.content_length>16384:
            return jsonify(error="invalid_request"),400
        payload = request.get_json(silent=True) if request.is_json else None
        if not isinstance(payload, dict) or set(payload) != {"init_data"}:
            return jsonify(error="invalid_request"), 400
        with connect() as db:
            encrypted = setting(db, "token")
            if setting(db, "enabled") != "1" or not encrypted:
                return jsonify(error="unavailable"), 503
            try:
                tid = telegram_identity(payload["init_data"], box.decrypt(encrypted).decode("utf-8"), int(time.time()))
            except ValueError:
                return jsonify(error="invalid_session"), 401
            except Exception:
                # A misconfigured bot credential isn't a user authentication failure.
                return jsonify(error="unavailable"), 503
            row = db.execute("""SELECT u.id FROM tg_links l JOIN users u ON u.id=l.user_id
                WHERE l.telegram_id=? AND u.role='user'""", (tid,)).fetchone()
            if not row:
                return jsonify(error="account_not_linked"), 403
            return jsonify(account_snapshot(db, row[0], int(time.time())))
