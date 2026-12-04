"""Single lightweight Telegram long-polling thread; no inbound webhook or extra dependency."""
import json,re,time,secrets,logging,urllib.request,urllib.error
from billing import catalog,entitlement,PLANS,traffic_ready
from telegram_payments import setting,put,config,consume_code,new_order,attach_receipt,review,usage

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
OPENER=urllib.request.build_opener(NoRedirect())
def api(token,method,data):
    if not re.fullmatch(r"[0-9]{5,20}:[A-Za-z0-9_-]{20,100}",token) or not re.fullmatch(r"[A-Za-z]+",method):raise ValueError("invalid API configuration")
    req=urllib.request.Request("https://api.telegram.org/bot"+token+"/"+method,data=json.dumps(data).encode(),headers={"Content-Type":"application/json"})
    try:
        with OPENER.open(req,timeout=30 if method=="getUpdates" else 8) as r:
            result=json.loads(r.read(4*1024*1024))
        if not result.get("ok"):raise ValueError("Telegram API rejected request")
        return result["result"]
    except Exception:raise RuntimeError("Telegram API request failed") from None
def btn(text,action):return {"text":text,"callback_data":action}
def link(text,url):return {"text":text,"url":url}
def state(db,tid,step="",value=""):
    db.execute("INSERT INTO tg_state VALUES (?,?,?) ON CONFLICT(telegram_id) DO UPDATE SET step=excluded.step,value=excluded.value",(tid,step,value))
def money(n):return f"{n:,} تومان"
def render(token,tid,text,rows=None,message=None,back="home"):
    rows=list(rows or [])
    if back:rows.append([btn("↩ بازگشت",back)])
    payload={"chat_id":tid,"text":text,"reply_markup":{"inline_keyboard":rows}}
    if message:
        try:return api(token,"editMessageText",dict(payload,message_id=message))
        except RuntimeError:pass
    return api(token,"sendMessage",payload)
def handle(connect,box,token,update):
    q=update.get("callback_query");m=q.get("message",{}) if q else update.get("message",{})
    sender=q.get("from",{}) if q else m.get("from",{})
    tid=sender.get("id")
    if type(tid) is not int or m.get("chat",{}).get("type")!="private" or m["chat"]["id"]!=tid:return
    action=q.get("data","") if q else ""
    mid=m.get("message_id") if q else None
    if q:
        try:api(token,"answerCallbackQuery",{"callback_query_id":q["id"]})
        except RuntimeError:pass
    msg=m.get("text","") if not q else ""
    with connect() as db:
        cfg=config(db);row=db.execute("SELECT u.* FROM users u JOIN tg_links l ON l.user_id=u.id WHERE l.telegram_id=?",(tid,)).fetchone()
        st=db.execute("SELECT step,value FROM tg_state WHERE telegram_id=?",(tid,)).fetchone()
        plans,traffic=catalog(db)
        ready_traffic=traffic_ready(db)
    if msg.startswith("/start "):
        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE");consume_code(db,msg.split(maxsplit=1)[1],tid);state(db,tid)
            return render(token,tid,"حساب متصل شد. برای ادامه منوی اصلی را بزنید.",[[btn("منوی اصلی","home")]],back=None)
        except ValueError:return render(token,tid,"کد نامعتبر، منقضی یا حساب قبلاً متصل است.",[[link("ورود به سایت",cfg["site"]+"/telegram")]],back="home")
    if not row:
        return render(token,tid,"برای اتصال امن، وارد حساب سایت شوید و از بخش اتصال تلگرام، لینک یک‌بارمصرف دریافت کنید.",[[link("اتصال حساب کاربری",cfg["site"]+"/telegram")]],back=None)
    uid=row["id"];owner=row["role"]=="owner";customer=row["role"]=="user";site=cfg["site"]
    if msg in ("/start","/menu","/cancel") or action=="home":
        with connect() as db:state(db,tid)
        rows=[[btn("👤 حساب کاربری","account"),btn("💬 ارتباط با پشتیبانی","support")]]
        if customer:rows=[[btn("💎 خرید اشتراک","plans"),btn("📦 شارژ حجم","traffic")],[btn("💳 شارژ کیف پول","wallet"),btn("🧾 ثبت رسید","orders")]]+rows
        if owner:rows.append([btn("⚙ تنظیمات ربات","settings")])
        return render(token,tid,"D Restream | منوی اصلی",rows,mid,back=None)
    if action in ("support","account","settings","orders","traffic","plans") or msg in ("/support","/paysupport"):
        with connect() as db:state(db,tid)
    if action=="support" or msg in ("/support","/paysupport"):
        return render(token,tid,"برای پیگیری پرداخت، شماره سفارش را به پشتیبانی اعلام کنید.",[[link("پشتیبانی","https://t.me/"+cfg["support"][1:])]] if cfg["support"] else [[link("حساب سایت",site+"/profile")]],mid)
    if action=="account":
        with connect() as db:
            acct,limit=entitlement(db,uid);u=usage(db,uid)
        days=max(0,(acct["subscription_end"]-int(time.time())+86399)//86400) if limit else 0
        text=f"شناسه: {uid}\nنام کاربری: {row['username']}\nاشتراک: {PLANS[acct['plan']]['fa'] if limit else 'بدون اشتراک'}\nمانده: {days} روز\nخروجی مجاز: {limit}\nکیف پول: {money(acct['wallet_toman'])}\nورودی اندازه‌گیری‌شده: "+(f"{u['ingress_bytes']/1e9:.3f} GB" if u else "داده موجود نیست")+f"\nمانده حجم ایران: {acct['traffic_bytes']/1e9:.3f} GB\nسرور خارج: نامحدود با اشتراک فعال"
        return render(token,tid,text,[[link("تاریخچه تراکنش‌ها",site+"/transactions")]],mid)
    if action=="settings" and owner:
        return render(token,tid,"تعرفه‌ها، کارت بانکی و تنظیم پرداخت از پنل مرکزی تغییر می‌کنند.",[[link("تعرفه اشتراک",site+"/admin/telegram#prices"),link("تعرفه حجم",site+"/admin/telegram#prices")],[link("شماره کارت و پرداخت",site+"/admin/telegram")],[link("مدیریت کاربران",site+"/admin/users")]],mid)
    if action.startswith("review:") and owner:
        match=re.fullmatch(r"review:(approve|reject):([0-9]{1,15})",action)
        if not match:return
        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE");review(db,uid,int(match[2]),match[1]=="approve")
            return render(token,tid,"وضعیت سفارش ثبت شد.",[[link("تاریخچه",site+"/transactions")]])
        except (ValueError,PermissionError):return render(token,tid,"سفارش قبلاً بررسی شده یا نیاز به رسیدگی در سایت دارد.",[[link("بررسی سفارش",site+"/transactions")]])
    if not customer:return render(token,tid,"این بخش برای حساب کاربری عادی است.",message=mid)
    if action=="plans":
        with connect() as db:state(db,tid)
        return render(token,tid,"اشتراک ۳۰ روزه را انتخاب کنید.",[[btn(p["fa"]+" | "+money(p["price"]),"plan:"+k)] for k,p in plans.items()],mid)
    if action=="traffic":
        with connect() as db:state(db,tid)
        return render(token,tid,"تعرفه ترافیک داخلی:\n"+"\n".join(f"{n} GB — {money(p)}" for n,p in traffic.items())+("\nبرای خرید به سایت مراجعه کنید." if ready_traffic else "\nهنوز سرور ایران آماده شمارش نیست."),[[link("بسته‌های سایت",site+"/traffic")]],mid)
    if action=="wallet":
        with connect() as db:state(db,tid,"amount" if cfg["chat_payments"]=="1" else "")
        if cfg["chat_payments"]!="1":return render(token,tid,"شارژ کیف پول در وب‌سایت انجام می‌شود.",[[link("شارژ کیف پول",site+"/wallet")]],mid)
        return render(token,tid,"مبلغ شارژ را به تومان وارد کنید.",message=mid)
    if action.startswith("plan:") and action[5:] in plans:
        k=action[5:]
        if cfg["chat_payments"]!="1":return render(token,tid,plans[k]["fa"]+" — "+money(plans[k]["price"]),[[link("خرید در سایت",site+"/subscriptions")]],mid,back="plans")
        return render(token,tid,plans[k]["fa"]+" — "+money(plans[k]["price"])+"\n۳۰ روز / "+str(plans[k]["outputs"])+" خروجی",[[btn("تأیید سفارش","buy:"+k)]],mid,back="plans")
    if (action.startswith("buy:") and action[4:] in plans) or (st and st["step"]=="amount" and msg and not msg.startswith("/")):
        if cfg["chat_payments"]!="1":return render(token,tid,"پرداخت در چت فعال نیست.",[[link("وب‌سایت",site+"/wallet")]])
        k=action[4:] if action.startswith("buy:") else ""
        try:
            amount=0 if k else int(msg.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","01234567890123456789")))
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                order=new_order(db,uid,"plan" if k else "wallet",k,amount,"tg_"+str(update["update_id"])+"_"+str(tid)+"_order")
                state(db,tid,"receipt",str(order["id"]))
            return render(token,tid,f"سفارش #{order['id']}\nمبلغ: {money(order['amount'])}\nشماره کارت: {order['card']}\nدارنده: {cfg['cardholder']}\nپس از انتقال وجه، عکس رسید را ارسال کنید. رسید به‌تنهایی اثبات پرداخت نیست.",[[{"text":"📋 کپی شماره کارت","copy_text":{"text":order["card"]}}],[btn("لغو سفارش","cancel:"+str(order["id"]))]],mid)
        except (ValueError,OverflowError):return render(token,tid,"امکان ثبت سفارش نیست؛ مبلغ، اشتراک فعال یا سفارش‌های در انتظار را بررسی کنید.",[[link("تاریخچه",site+"/transactions")]],mid)
    if action.startswith("receipt:") or msg.startswith("/receipt "):
        # A receipt for an existing website order is bound to the linked account.
        raw=action[8:] if action else msg.split(maxsplit=1)[1]
        if not re.fullmatch(r"[0-9]{1,15}",raw):return render(token,tid,"شماره سفارش نامعتبر است.")
        with connect() as db:
            order=db.execute("SELECT id FROM payment_orders WHERE id=? AND user_id=? AND status='awaiting'",(int(raw),uid)).fetchone()
            if order:state(db,tid,"receipt",raw)
        return render(token,tid,"عکس رسید را ارسال کنید." if order else "سفارش قابل ثبت رسید نیست.",message=mid)
    if action.startswith("cancel:"):
        raw=action[7:]
        if re.fullmatch(r"[0-9]{1,15}",raw):
            with connect() as db:
                db.execute("UPDATE payment_orders SET status='cancelled',reviewed=? WHERE id=? AND user_id=? AND status='awaiting'",(int(time.time()),int(raw),uid));state(db,tid)
        return render(token,tid,"سفارش در انتظار رسید لغو شد؛ اگر وجه منتقل شده با پشتیبانی تماس بگیرید.",message=mid)
    if m.get("photo") and st and st["step"]=="receipt":
        photo=m["photo"][-1]
        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE");attach_receipt(db,box,uid,int(st["value"]),photo["file_id"],photo["file_unique_id"],int(cfg["bot_id"]));state(db,tid)
            return render(token,tid,"رسید ثبت شد و در انتظار بررسی مدیر کل است.",[[link("پیگیری وضعیت",site+"/transactions")]])
        except ValueError:return render(token,tid,"رسید تکراری یا سفارش نامعتبر است. وضعیت را در سایت بررسی کنید.")
    if action=="orders":
        with connect() as db:rows=db.execute("SELECT id,amount FROM payment_orders WHERE user_id=? AND status='awaiting' ORDER BY id DESC",(uid,)).fetchall()
        return render(token,tid,"سفارش‌های در انتظار رسید",[[btn("#"+str(r["id"])+" — "+money(r["amount"]),"receipt:"+str(r["id"]))] for r in rows],mid)
    return render(token,tid,"منوی اصلی یا سفارش در انتظار را انتخاب کنید.",[[btn("منوی اصلی","home"),btn("ثبت رسید سفارش","orders")]],back=None)
def flush(connect,box,token,bot_id):
    with connect() as db:
        rows=db.execute("SELECT * FROM tg_outbox WHERE sent=0 AND next_attempt<=? ORDER BY id LIMIT 10",(int(time.time()),)).fetchall()
    for r in rows:
        try:
            if r["order_id"]:
                with connect() as db:order=db.execute("SELECT * FROM payment_orders WHERE id=?",(r["order_id"],)).fetchone()
                if not order or order["receipt_bot"]!=bot_id:raise ValueError()
                api(token,"sendPhoto",{"chat_id":r["target"],"photo":box.decrypt(order["receipt"]).decode(),"caption":r["text"]+"\nابتدا دریافت واقعی وجه را بررسی کنید.","reply_markup":{"inline_keyboard":[[btn("تأیید دریافت وجه","review:approve:"+str(order["id"])),btn("رد","review:reject:"+str(order["id"]))]]}})
            else:api(token,"sendMessage",{"chat_id":r["target"],"text":r["text"]})
            with connect() as db:db.execute("UPDATE tg_outbox SET sent=1 WHERE id=?",(r["id"],))
        except Exception:
            with connect() as db:db.execute("UPDATE tg_outbox SET attempts=attempts+1,next_attempt=? WHERE id=?",(int(time.time())+min(3600,15*2**min(r["attempts"],8)),r["id"]))
def run(connect,box):
    while True:
        try:
            with connect() as db:
                cfg=config(db);encrypted=setting(db,"token");r=db.execute("SELECT value FROM tg_runtime WHERE key='offset'").fetchone()
            if cfg["enabled"]!="1" or not encrypted:time.sleep(5);continue
            token=box.decrypt(encrypted).decode();bot_id=int(cfg["bot_id"]);offset=int(r[0]) if r else 0
            flush(connect,box,token,bot_id)
            updates=api(token,"getUpdates",{"offset":offset,"timeout":15,"limit":20,"allowed_updates":["message","callback_query"]})
            for update in updates:
                try:handle(connect,box,token,update)
                except Exception:logging.warning("Telegram update failed; retrying without exposing details");break
                with connect() as db:db.execute("INSERT INTO tg_runtime VALUES ('offset',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(str(update["update_id"]+1),))
            with connect() as db:db.execute("INSERT INTO tg_runtime VALUES ('last_ok',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(str(int(time.time())),))
        except Exception:
            logging.warning("D Restream Telegram connection unavailable; retrying")
            time.sleep(8)

def receipt_bytes(token,file_id):
    meta=api(token,"getFile",{"file_id":file_id})
    path=meta.get("file_path","")
    if not re.fullmatch(r"photos/[A-Za-z0-9_.-]+\.jpg",path) or meta.get("file_size",0)>8*1024*1024:raise ValueError()
    with OPENER.open("https://api.telegram.org/file/bot"+token+"/"+path,timeout=10) as r:data=r.read(8*1024*1024+1)
    if len(data)>8*1024*1024 or not data.startswith(b"\xff\xd8"):raise ValueError()
    return data
