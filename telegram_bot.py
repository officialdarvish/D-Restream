from branding import BRAND_NAME
"""Single lightweight Telegram long-polling thread; no inbound webhook or extra dependency."""
import os,json,re,time,secrets,logging,urllib.request,urllib.error
from billing import catalog,entitlement,PLANS,plan_quote,quota_state
from telegram_payments import setting,put,config,consume_code,new_order,attach_receipt,review,usage,owner_chat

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
def send_log_document(token,tid,filename,content,count):
    if not re.fullmatch(r"[0-9]{5,20}:[A-Za-z0-9_-]{20,100}",token) or type(tid) is not int or tid<=0 or not re.fullmatch(r"d-restream-[0-9]{8}-[0-9]{6}Z\.log",filename) or not isinstance(content,bytes) or len(content)>512*1024:
        raise ValueError("invalid log document")
    boundary="DRestream"+secrets.token_hex(16)
    parts=[]
    for name,value in (("chat_id",str(tid)),("caption",f"{BRAND_NAME} | گزارش خطاهای عملیاتی\nتعداد رویدادها: "+str(count))):
        parts.append(("--"+boundary+"\r\nContent-Disposition: form-data; name=\""+name+"\"\r\n\r\n"+value+"\r\n").encode())
    parts.append(("--"+boundary+"\r\nContent-Disposition: form-data; name=\"document\"; filename=\""+filename+"\"\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n").encode()+content+b"\r\n")
    body=b"".join(parts)+("--"+boundary+"--\r\n").encode()
    req=urllib.request.Request("https://api.telegram.org/bot"+token+"/sendDocument",data=body,headers={"Content-Type":"multipart/form-data; boundary="+boundary})
    try:
        with OPENER.open(req,timeout=12) as res:result=json.loads(res.read(1024*1024))
        if not result.get("ok"):raise ValueError()
    except Exception:raise RuntimeError("Telegram document delivery failed") from None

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
# Plain text by design: dynamic names cannot inject Telegram HTML/Markdown.
HOME_TEXT=f"🎥 {BRAND_NAME} | مرکز پخش هم‌زمان\n\nیک استریم، چندین مقصد؛ مدیریت ساده و یکپارچه پخش شما.\n\n✨ کیفیت و پایداری، اولویت ماست.\n🧪 وب‌سایت در نسخه Beta قرار دارد و در حال بهبود است.\n\nاز منوی زیر سرویس خود را مدیریت کنید."
TIER_ICONS={"bronze":"🥉","silver":"🥈","gold":"🥇","platinum":"💎"}
def product_name(kind,product):
    return PLANS[product]["fa"] if kind=="plan" and product in PLANS else product+" GB | ترافیک قدیمی ایران" if kind=="traffic" else "سفارش"
def payment_message(order,cfg):
    product=(str(order['traffic_gb_snapshot'])+' GB | بسته حجمی') if order['kind']=='traffic' and order['traffic_gb_snapshot'] is not None else product_name(order['kind'],order['product'])
    upgrade=(f"ارتقا از {PLANS[order['upgrade_from']]['fa']} به {PLANS[order['product']]['fa']}\n"
        "مابه‌التفاوت کامل + حفظ اعتبار باقی‌مانده + ۲ روز هدیه پس از تأیید\n") if order["upgrade_from"] else ""
    return (f"💳 پرداخت سفارش #{order['id']}\n\n"
        f"سرویس: {product}\n"+upgrade+
        f"مبلغ نهایی: {money(order['amount'])}\n\n"
        f"شماره کارت:\n{order['card']}\n"
        f"دارنده کارت: {cfg['cardholder'] or '—'}\n\n"
        "پس از انتقال مبلغ دقیق، دکمه ارسال رسید واریزی را بزنید و تصویر رسید را ارسال کنید.\n"
        "فعال‌سازی سرویس پس از بررسی دریافت وجه توسط مدیر انجام می‌شود.")
def show_order(token,tid,order,cfg,message=None):
    rows=[[{"text":"📋 کپی شماره کارت","copy_text":{"text":order["card"]}}],[btn("📎 ارسال رسید واریزی","receipt:"+str(order["id"]))],[btn("لغو سفارش","cancel:"+str(order["id"]))]]
    return render(token,tid,payment_message(order,cfg),rows,message,back="plans" if order["kind"]=="plan" else "traffic")

SUPPORT_URL="https://t.me/itsme_Darvish"
TICKET_MAX=1500
TICKET_TTL=900

def support_menu(token,tid,mid=None,linked=True,site=""):
    rows=[[link("ارتباط مستقیم با پشتیبانی",SUPPORT_URL)]]
    if linked:rows.append([btn("ثبت تیکت","ticket:new"),btn("تیکت‌های من","ticket:list")])
    else:rows.append([link("اتصال حساب برای ثبت تیکت",site+"/telegram")])
    text="پشتیبانی "+BRAND_NAME+"\n\nبرای ثبت و پیگیری یک درخواست، تیکت بسازید. برای گفت‌وگوی مستقیم از لینک تلگرام استفاده کنید.\nرمز، کد ورود، کلید استریم یا اطلاعات کارت نفرستید."
    return render(token,tid,text,rows,mid,back="home" if linked else None)

def ticket_flow(connect,box,token,tid,uid,owner,action,mid,m,st,msg):
    now=int(time.time())
    back="support"
    reply=re.fullmatch(r"ticket:reply:([0-9]{1,15})",action)
    if action=="ticket:new" or reply:
        target_id=int(reply[1]) if reply else 0
        if reply:
            with connect() as db:
                row=db.execute("SELECT user_id,status FROM tg_support_tickets WHERE id=?",(target_id,)).fetchone()
            if not row or row["status"]!="open" or (not owner and row["user_id"]!=uid):
                return render(token,tid,"این تیکت برای پاسخ در دسترس نیست.",message=mid,back=back)
        prompt=api(token,"sendMessage",{"chat_id":tid,"text":"در پاسخ به همین پیام، موضوع و توضیح کوتاه را بنویسید (حداکثر ۱۵۰۰ نویسه). کلید استریم، کد ورود و اطلاعات کارت را نفرستید. تا پیش از تأیید، پیام در تیکت ثبت نمی‌شود. برای انصراف /cancel را بفرستید.","reply_markup":{"force_reply":True,"input_field_placeholder":"شرح درخواست"}})
        with connect() as db:state(db,tid,"ticket_reply",str(prompt["message_id"])+":"+str(now+TICKET_TTL)+":"+str(uid)+":"+str(target_id))
        return
    if not action and not msg.startswith("/") and st and st["step"]=="ticket_reply":
        prompt,expiry,draft_uid,target_id=st["value"].split(":")
        if draft_uid!=str(uid) or now>=int(expiry):
            with connect() as db:state(db,tid)
            return render(token,tid,"مهلت نوشتن تیکت تمام شد. دوباره تیکت جدید را انتخاب کنید.",[[btn("ثبت تیکت","ticket:new")]],back=back)
        if m.get("reply_to_message",{}).get("message_id")!=int(prompt):return render(token,tid,"شرح تیکت را در پاسخ به همان پیام راهنما بفرستید.",back=back)
        body=msg.strip()
        if not body or len(body)>TICKET_MAX:return render(token,tid,"فقط متن غیرخالی تا ۱۵۰۰ نویسه در پاسخ به پیام راهنما بفرستید.",back=back)
        ref=secrets.token_hex(16)
        with connect() as db:state(db,tid,"ticket_confirm",ref+":"+expiry+":"+str(uid)+":"+target_id+":"+box.encrypt(body.encode()).decode("ascii"))
        label="ارسال پاسخ" if target_id!="0" else "ارسال تیکت"
        return render(token,tid,"پیش‌نویس آماده است. پس از تأیید، متن در تیکت ذخیره می‌شود و صاحب تیکت و مدیرکل می‌توانند آن را ببینند.",[[btn(label,"ticket:submit:"+ref)],[btn("انصراف","support")]],back=None)
    matched=re.fullmatch(r"ticket:submit:([a-f0-9]{32})",action)
    if matched:
        ref=matched[1]
        result="unavailable";ticket=None;is_reply=False
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing=db.execute("SELECT id FROM tg_support_tickets WHERE request_ref=? AND user_id=?",(ref,uid)).fetchone()
            already_reply=db.execute("SELECT ticket_id FROM tg_support_replies WHERE request_ref=? AND user_id=?",(ref,uid)).fetchone()
            fresh=db.execute("SELECT step,value FROM tg_state WHERE telegram_id=?",(tid,)).fetchone()
            if existing:ticket=existing["id"]
            elif already_reply:ticket=already_reply["ticket_id"];is_reply=True
            elif fresh and fresh["step"]=="ticket_confirm" and fresh["value"].startswith(ref+":"):
                _,expiry,draft_uid,target_id,body=fresh["value"].split(":",4)
                if draft_uid!=str(uid) or now>=int(expiry):
                    state(db,tid)
                    result="expired"
                elif target_id!="0":
                    origin=db.execute("SELECT user_id,status FROM tg_support_tickets WHERE id=?",(int(target_id),)).fetchone()
                    if not origin or origin["status"]!="open" or (not owner and origin["user_id"]!=uid):
                        state(db,tid)
                    elif db.execute("SELECT 1 FROM tg_support_replies WHERE user_id=? AND created>?",(uid,now-15)).fetchone():
                        result="rate_reply"
                    else:
                        ticket=int(target_id);is_reply=True
                        reply_id=db.execute("INSERT INTO tg_support_replies(ticket_id,user_id,request_ref,body,created,staff) VALUES (?,?,?,?,?,?)",(ticket,uid,ref,body.encode("ascii"),now,int(owner))).lastrowid
                        state(db,tid)
                        recipient=(db.execute("SELECT telegram_id FROM tg_links WHERE user_id=?",(origin["user_id"],)).fetchone() if owner else None)
                        target=(recipient[0] if recipient else None) if owner else owner_chat(db)
                        if target and target!=tid:
                            db.execute("INSERT OR IGNORE INTO tg_outbox(target,text,ref) VALUES (?,?,?)",(target,f"پاسخ جدید در تیکت SG-{ticket:06d}. متن را در ربات و از فهرست تیکت‌ها بخوانید.",f"ticket-reply:{reply_id}:{target}"))
                elif db.execute("SELECT 1 FROM tg_support_tickets WHERE user_id=? AND created>?",(uid,now-60)).fetchone():
                    result="rate"
                else:
                    ticket=db.execute("INSERT INTO tg_support_tickets(user_id,request_ref,body,created) VALUES (?,?,?,?)",(uid,ref,body.encode("ascii"),now)).lastrowid
                    state(db,tid)
                    target=owner_chat(db)
                    if target:
                        # Only the ticket ID is queued; ticket text never travels in notifications.
                        db.execute("INSERT OR IGNORE INTO tg_outbox(target,text,ref) VALUES (?,?,?)",(target,f"تیکت جدید SG-{ticket:06d}. برای مشاهده، «تیکت‌های پشتیبانی» را در منوی مدیر باز کنید.",f"ticket:{ticket}:{target}"))
        if ticket is None:
            if result=="rate_reply":return render(token,tid,"بین دو پاسخ دست‌کم ۱۵ ثانیه فاصله بگذارید.",[[btn("ارسال دوباره","ticket:submit:"+ref)]],back=back)
            if result=="rate":return render(token,tid,"بین دو ثبت تیکت دست‌کم یک دقیقه فاصله بگذارید.",[[btn("ارسال دوباره","ticket:submit:"+ref)]],back=back)
            if result=="expired":return render(token,tid,"مهلت تأیید گذشته است. تیکت جدید بسازید.",back=back)
            return render(token,tid,"پیش‌نویس این تیکت دیگر فعال نیست.",back=back)
        if is_reply:return render(token,tid,f"پاسخ تیکت SG-{ticket:06d} ثبت شد.",[[btn("مشاهدهٔ تیکت",("ticket:staff:" if owner else "ticket:read:")+str(ticket))]],mid,back=back)
        return render(token,tid,f"تیکت SG-{ticket:06d} ثبت شد.",[[btn("تیکت‌های من","ticket:list")]],mid,back=back)
    if action=="ticket:list" or (action=="ticket:admin" and owner):
        staff=action=="ticket:admin"
        with connect() as db:
            rows=(db.execute("SELECT id,status FROM tg_support_tickets ORDER BY status DESC,id DESC LIMIT 10") if staff else
                  db.execute("SELECT id,status FROM tg_support_tickets WHERE user_id=? ORDER BY id DESC LIMIT 10",(uid,))).fetchall()
        label="آخرین ۱۰ تیکت پشتیبانی (بازها در اولویت)" if staff else "آخرین ۱۰ تیکت من"
        return render(token,tid,label if rows else "تیکتی ثبت نشده است.",[[btn(f"SG-{r['id']:06d} · "+("باز" if r["status"]=="open" else "بسته"),("ticket:staff:" if staff else "ticket:read:")+str(r["id"]))] for r in rows],mid,back=back)
    message=re.fullmatch(r"ticket:message:([0-9]{1,15})",action)
    if message:
        with connect() as db:
            row=db.execute("SELECT t.id AS ticket_id,t.user_id,r.body,r.staff FROM tg_support_replies r JOIN tg_support_tickets t ON t.id=r.ticket_id WHERE r.id=?",(int(message[1]),)).fetchone()
        if not row or (not owner and row["user_id"]!=uid):
            return render(token,tid,"پاسخ پیدا نشد.",message=mid,back=back)
        return render(token,tid,("پاسخ پشتیبانی" if row["staff"] else "پاسخ مشتری")+"\n\n"+box.decrypt(row["body"]).decode("utf-8"),message=mid,back=("ticket:staff:" if owner else "ticket:read:")+str(row["ticket_id"]))
    found=re.fullmatch(r"ticket:(read|staff|close):([0-9]{1,15})",action)
    if found:
        mode,n=found[1],int(found[2]);staff=mode!="read"
        if staff and not owner:return render(token,tid,"این بخش فقط برای مدیرکل است.",message=mid,back=back)
        with connect() as db:
            if mode=="close":
                db.execute("UPDATE tg_support_tickets SET status='closed',closed=? WHERE id=? AND status='open'",(now,n))
            row=(db.execute("SELECT id,status,body FROM tg_support_tickets WHERE id=?",(n,)) if staff else
                 db.execute("SELECT id,status,body FROM tg_support_tickets WHERE id=? AND user_id=?",(n,uid))).fetchone()
            replies=db.execute("SELECT id,staff FROM tg_support_replies WHERE ticket_id=? ORDER BY id DESC LIMIT 10",(n,)).fetchall() if row else ()
        if not row:return render(token,tid,"تیکت پیدا نشد.",message=mid,back=back)
        text=f"تیکت SG-{n:06d} · "+("باز" if row["status"]=="open" else "بسته")+"\n\n"+box.decrypt(row["body"]).decode("utf-8")
        rows=[[btn("پاسخ به تیکت","ticket:reply:"+str(n))]] if row["status"]=="open" else []
        if staff and row["status"]=="open":rows.append([btn("بستن تیکت","ticket:close:"+str(n))])
        rows.extend([[btn(("پاسخ پشتیبانی" if r["staff"] else "پاسخ مشتری")+" · "+str(r["id"]),"ticket:message:"+str(r["id"]))] for r in replies])
        return render(token,tid,text,rows,mid,back="ticket:admin" if staff else "ticket:list")
    return render(token,tid,"این گزینه در دسترس نیست.",message=mid,back=back)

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
        plans,_=catalog(db)
    site=cfg["site"]
    order_start=re.fullmatch(r"/start order_([0-9]{1,15})",msg)
    if msg.startswith("/start ") and not order_start:
        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE");consume_code(db,msg.split(maxsplit=1)[1],tid);state(db,tid)
                row=db.execute("SELECT u.* FROM users u JOIN tg_links l ON l.user_id=u.id WHERE l.telegram_id=?",(tid,)).fetchone()
            action="home"
        except ValueError:return render(token,tid,"🔐 اتصال حساب\n\nلینک نامعتبر یا منقضی شده است. از پنل سایت لینک جدید دریافت کنید.",[[link("ورود به سایت",site+"/telegram")]])
    if not row:
        if action=="support" or msg in ("/support","/paysupport"):return support_menu(token,tid,mid,linked=False,site=site)
        return render(token,tid,HOME_TEXT+"\n\n🔐 برای ادامه، حساب سایت را به تلگرام متصل کنید.",[[link("اتصال حساب کاربری",site+"/telegram")],[link("ارتباط مستقیم با پشتیبانی",SUPPORT_URL)]],back=None)
    uid=row["id"];owner=row["role"]=="owner";customer=row["role"]=="user"
    if msg in ("/start","/menu","/cancel") or action=="home":
        with connect() as db:state(db,tid)
        rows=[[btn("👤 حساب کاربری","account"),btn("💬 ارتباط با پشتیبانی","support")]]
        if customer:rows=[[btn("💎 خرید اشتراک","plans"),btn("📦 شارژ حجم","traffic")]]+rows
        if customer and os.environ.get("TELEGRAM_MINIAPP_ENABLED")=="1" and site=="https://servicegaming.ir":
            rows.insert(0,[{"text":"🎮 باز کردن مینی‌اپ","web_app":{"url":site+"/telegram/miniapp"}}])
        if owner:rows.append([btn("⚙️ تنظیمات ربات","settings"),btn("تیکت‌های پشتیبانی","ticket:admin")])
        return render(token,tid,HOME_TEXT,rows,mid,back=None)
    if action in ("support","account","settings","traffic","plans") or msg in ("/support","/paysupport"):
        with connect() as db:state(db,tid)
    if action=="support" or msg in ("/support","/paysupport"):
        return support_menu(token,tid,mid)
    if action.startswith("ticket:") or (not action and not msg.startswith("/") and st and st["step"]=="ticket_reply"):
        return ticket_flow(connect,box,token,tid,uid,owner,action,mid,m,st,msg)
    if action=="account":
        with connect() as db:
            acct,limit=entitlement(db,uid);u=usage(db,uid);q=quota_state(db,uid,acct) if limit else dict(remaining=0,total=0)
            count=db.execute("SELECT count(*) FROM cluster_destinations WHERE user_id=? AND enabled=1",(uid,)).fetchone()[0]
            pending=db.execute("SELECT id,kind,product FROM payment_orders WHERE user_id=? AND kind IN ('plan','traffic') AND status='awaiting' ORDER BY id DESC LIMIT 3",(uid,)).fetchall()
        days=max(0,(acct["subscription_end"]-int(time.time())+86399)//86400) if limit else 0
        text=(f"👤 حساب کاربری | {BRAND_NAME}\n\n"
            f"نام کاربری: {row['username']}\nشناسه: #{uid}\n\n"
            f"💎 عضویت\n"
            f"نوع اشتراک: {PLANS[acct['plan']]['fa'] if limit else 'بدون اشتراک'}\n"
            f"وضعیت: {'فعال' if limit else 'غیرفعال'}\n"
            f"اعتبار باقی‌مانده: {days} روز\n"
            f"مقصدهای فعال / مجاز: {count} / {limit}\n\n"
            f"📊 ترافیک\n"
            f"مانده حجم ایران: {acct['traffic_bytes']/1e9:,.3f} GB\n"
            f"مصرف ورودی ثبت‌شده: "+(f"{u['ingress_bytes']/1e9:,.3f} GB" if u else "داده‌ای ثبت نشده است")+
            f"\nسهمیه ورودی اشتراک: {q['remaining']/1e9:,.3f} / {q['total']/1e9:,.0f} GB")
        rows=[[link("🌐 پنل کاربری",site+"/profile"),link("🧾 تاریخچه تراکنش‌ها",site+"/transactions")]]
        if customer:
            rows.extend([[btn("ادامه سفارش #"+str(r["id"]),"order:"+str(r["id"]))] for r in pending])
        return render(token,tid,text,rows,mid)
    if action=="settings" and owner:
        return render(token,tid,"⚙️ مرکز مدیریت ربات\n\nتعرفه‌ها، اطلاعات کارت بانکی و تنظیمات پرداخت را از پنل مرکزی مدیریت کنید.\n\nتمام تغییرات برای سایت و ربات مشترک هستند.",[[link("تعرفه اشتراک",site+"/admin/telegram#prices"),link("تعرفه حجم",site+"/admin/traffic")],[link("تنظیمات پرداخت",site+"/admin/telegram")],[link("مدیریت کاربران",site+"/admin/users")]],mid)
    if action.startswith("review:") and owner:
        match=re.fullmatch(r"review:(approve|reject):([0-9]{1,15})",action)
        if not match:return
        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE");review(db,uid,int(match[2]),match[1]=="approve")
            return render(token,tid,"✅ نتیجه بررسی ثبت شد.\n\nوضعیت سفارش در پنل به‌روزرسانی شد.",[[link("تاریخچه تراکنش‌ها",site+"/transactions")]])
        except (ValueError,PermissionError):return render(token,tid,"ℹ️ این سفارش قبلاً بررسی شده یا نیازمند رسیدگی در سایت است.",[[link("بررسی سفارش",site+"/transactions")]])
    if not customer:return render(token,tid,"این بخش برای حساب کاربری عادی است.",message=mid)
    if action=="plans":
        with connect() as db:
            acct,limit=entitlement(db,uid)
            plans,_=catalog(db)
        rows=[]
        for k,p in plans.items():
            quote=plan_quote(acct,limit,plans,k)
            if quote["amount"] is None:continue
            label="ارتقا" if quote["action"]=="upgrade" else "تمدید" if quote["action"]=="renew" else "خرید"
            rows.append([btn(TIER_ICONS[k]+" "+p["fa"]+" · "+label+" · "+money(quote["amount"]),"plan:"+k)])
        return render(token,tid,f"💎 عضویت {BRAND_NAME}\n\nخرید یا تمدید: ۳۰ روز\nارتقا: مابه‌التفاوت کامل + اعتبار باقی‌مانده + ۲ روز هدیه\nخرید اشتراک ارزان‌تر پس از پایان اعتبار اشتراک فعلی امکان‌پذیر است.",rows,mid)
    if action=="traffic" or action.startswith(("volume:","buy_volume:")):
        return render(token,tid,"📦 بسته‌های حجم اختصاصی سرورها\n\nبسته‌های قابل خرید و سرورهای مجاز را در وب‌سایت مشاهده کنید.",[[link("مشاهده بسته‌ها",site+"/traffic")]],mid)
    plan_choice=action[5:] if action.startswith("plan:") else ""
    if plan_choice in plans:
        with connect() as db:
            acct,limit=entitlement(db,uid)
            plans,_=catalog(db)
        p=plans[plan_choice];quote=plan_quote(acct,limit,plans,plan_choice)
        if quote["amount"] is None:return render(token,tid,"این اشتراک در حال حاضر قابل خرید نیست.",[[link("پنل اشتراک",site+"/subscriptions")]],mid,back="plans")
        term="حفظ اعتبار باقی‌مانده + ۲ روز هدیه" if quote["action"]=="upgrade" else "۳۰ روز"
        text=f"{TIER_ICONS[plan_choice]} اشتراک {p['fa']}\n\nاعتبار: {term}\nمقصد هم‌زمان: {p['outputs']}\nمبلغ: {money(quote['amount'])}\n\n🌍 سهمیهٔ ورودی اشتراک: {p['ingress_gb']} GB\nبیت‌ریت بدون سقف ثابت"
        path="/subscriptions";buy="buy:"+plan_choice+":"+str(quote["amount"]);back="plans"
        if cfg["chat_payments"]!="1":return render(token,tid,text,[[link("ادامه خرید در وب‌سایت",site+path)]],mid,back=back)
        return render(token,tid,text,[[btn("ادامه پرداخت",buy)]],mid,back=back)
    if action.startswith("buy:"):
        is_plan=True;product=action.split(":",1)[1];amount=0
        if is_plan:
            parts=product.split(":")
            if len(parts)!=2 or not re.fullmatch(r"[0-9]{1,9}",parts[1]):
                return render(token,tid,"لطفاً پلن را دوباره انتخاب کنید.",[[btn("پلن‌ها","plans")]],mid)
            product,amount=parts[0],int(parts[1])
        path="/subscriptions" if is_plan else "/traffic"
        if cfg["chat_payments"]!="1":return render(token,tid,"برای خرید به پنل وب مراجعه کنید.",[[link("ادامه خرید",site+path)]],mid)
        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                order=new_order(db,uid,"plan" if is_plan else "traffic",product,amount,"tg_"+str(update["update_id"])+"_"+str(tid)+"_order")
                if order["status"]!="awaiting":raise ValueError("order already submitted")
                state(db,tid)
            return show_order(token,tid,order,cfg,mid)
        except (ValueError,OverflowError):return render(token,tid,"⚠️ ثبت سفارش ممکن نیست.\n\nاشتراک فعال، ظرفیت خرید و سفارش‌های باز را بررسی کنید.",[[link("پنل خرید",site+path)]],mid)
    # Explicit, order-bound receipt prompt for website and chat orders.
    if action.startswith("receipt:"):
        raw=action[8:]
        if not re.fullmatch(r"[0-9]{1,15}",raw):return render(token,tid,"شناسه سفارش نامعتبر است.")
        with connect() as db:
            order=db.execute("SELECT id FROM payment_orders WHERE id=? AND user_id=? AND kind IN ('plan','traffic') AND status='awaiting'",(int(raw),uid)).fetchone()
        if not order:return render(token,tid,"این سفارش دیگر در انتظار رسید نیست.",[[link("تاریخچه تراکنش‌ها",site+"/transactions")]],mid)
        prompt=api(token,"sendMessage",{"chat_id":tid,"text":f"📎 ارسال رسید سفارش #{raw}\n\nتصویر رسید واریز را به‌صورت عکس در پاسخ به همین پیام ارسال کنید. پس از دریافت، رسید برای مدیر ارسال می‌شود.","reply_markup":{"force_reply":True,"input_field_placeholder":"تصویر رسید واریزی"}})
        with connect() as db:state(db,tid,"receipt_reply",raw+":"+str(prompt["message_id"]))
        return
    # Continue a specific order from the website or account.
    if order_start or action.startswith("order:") or msg.startswith("/receipt "):
        raw=order_start[1] if order_start else action[6:] if action.startswith("order:") else msg.split(maxsplit=1)[1]
        if not re.fullmatch(r"[0-9]{1,15}",raw):return render(token,tid,"شناسه سفارش نامعتبر است.")
        with connect() as db:
            order=db.execute("SELECT * FROM payment_orders WHERE id=? AND user_id=? AND kind IN ('plan','traffic') AND status='awaiting'",(int(raw),uid)).fetchone()
            if order:state(db,tid)
        if order:return show_order(token,tid,order,cfg,mid)
        return render(token,tid,"ℹ️ این سفارش قابل ادامه نیست. وضعیت پرداخت را در تاریخچه بررسی کنید.",[[link("تاریخچه تراکنش‌ها",site+"/transactions")]],mid)
    if action.startswith("cancel:"):
        raw=action[7:]
        if re.fullmatch(r"[0-9]{1,15}",raw):
            with connect() as db:
                changed=db.execute("UPDATE payment_orders SET status='cancelled',reviewed=? WHERE id=? AND user_id=? AND kind IN ('plan','traffic') AND status='awaiting'",(int(time.time()),int(raw),uid)).rowcount
                state(db,tid)
            return render(token,tid,"سفارش لغو شد. اگر وجه انتقال داده‌اید، با پشتیبانی تماس بگیرید." if changed else "این سفارش دیگر قابل لغو نیست.",message=mid)
    if m.get("photo") and not (st and st["step"]=="receipt_reply"):
        with connect() as db:
            orders=db.execute("SELECT id FROM payment_orders WHERE user_id=? AND kind IN ('plan','traffic') AND status='awaiting' ORDER BY id DESC LIMIT 3",(uid,)).fetchall()
        if orders:return render(token,tid,"ابتدا سفارش مربوط به این رسید را انتخاب کنید و سپس عکس را دوباره بفرستید.",[[btn("ارسال رسید #"+str(r["id"]),"receipt:"+str(r["id"]))] for r in orders],back=None)
    if m.get("photo") and st and st["step"]=="receipt_reply":
        selected=st["value"].split(":")
        if len(selected)!=2 or m.get("reply_to_message",{}).get("message_id")!=int(selected[1]):
            return render(token,tid,"لطفاً عکس را در پاسخ به پیام ارسال رسید همان سفارش بفرستید.",[[btn("ارسال رسید #"+selected[0],"receipt:"+selected[0])]],back=None)
        photo=m["photo"][-1]
        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE");attach_receipt(db,box,uid,int(selected[0]),photo["file_id"],photo["file_unique_id"],int(cfg["bot_id"]));state(db,tid)
            return render(token,tid,"✅ رسید دریافت شد.\n\nسفارش شما در انتظار بررسی مدیرکل است. نتیجه پس از بررسی اعلام می‌شود.",[[link("پیگیری وضعیت سفارش",site+"/transactions")]])
        except ValueError:return render(token,tid,"⚠️ رسید تکراری یا سفارش نامعتبر است.\n\nوضعیت سفارش را از تاریخچه بررسی کنید.",[[link("تاریخچه تراکنش‌ها",site+"/transactions")]])
    # Stale buttons from pre-upgrade menus must return safely to the new menu.
    return render(token,tid,"برای ادامه، منوی اصلی را انتخاب کنید.",[[btn("🏠 منوی اصلی","home")]],back=None)
def flush(connect,box,token,bot_id):
    with connect() as db:
        rows=db.execute("SELECT * FROM tg_outbox WHERE sent=0 AND next_attempt<=? ORDER BY id LIMIT 10",(int(time.time()),)).fetchall()
    for r in rows:
        try:
            if r["prompt_order"]:
                with connect() as db:
                    order=db.execute("SELECT p.* FROM payment_orders p JOIN tg_links l ON l.user_id=p.user_id WHERE p.id=? AND l.telegram_id=? AND p.status='awaiting'",(r["prompt_order"],r["target"])).fetchone()
                    cfg=config(db)
                if order:show_order(token,r["target"],order,cfg)
            elif r["order_id"]:
                with connect() as db:order=db.execute("SELECT * FROM payment_orders WHERE id=?",(r["order_id"],)).fetchone()
                if not order or order["receipt_bot"]!=bot_id:raise ValueError()
                api(token,"sendPhoto",{"chat_id":r["target"],"photo":box.decrypt(order["receipt"]).decode(),"caption":r["text"]+"\nابتدا دریافت واقعی وجه را بررسی کنید.","reply_markup":{"inline_keyboard":[[btn("تأیید دریافت وجه","review:approve:"+str(order["id"])),btn("رد","review:reject:"+str(order["id"]))]]}})
            else:api(token,"sendMessage",{"chat_id":r["target"],"text":r["text"]})
            with connect() as db:db.execute("UPDATE tg_outbox SET sent=1 WHERE id=?",(r["id"],))
        except Exception:
            with connect() as db:db.execute("UPDATE tg_outbox SET attempts=attempts+1,next_attempt=? WHERE id=?",(int(time.time())+min(3600,15*2**min(r["attempts"],8)),r["id"]))
def run(connect,box):
    from diagnostics import LOCAL
    failed=False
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
            if failed:LOCAL.add("telegram_recovered")
            failed=False
        except Exception:
            if not failed:LOCAL.add("telegram_failed",reason="transport")
            failed=True
            logging.warning(f"{BRAND_NAME} Telegram connection unavailable; retrying")
            time.sleep(8)

def receipt_bytes(token,file_id):
    meta=api(token,"getFile",{"file_id":file_id})
    path=meta.get("file_path","")
    if not re.fullmatch(r"photos/[A-Za-z0-9_.-]+\.jpg",path) or meta.get("file_size",0)>8*1024*1024:raise ValueError()
    with OPENER.open("https://api.telegram.org/file/bot"+token+"/"+path,timeout=10) as r:data=r.read(8*1024*1024+1)
    if len(data)>8*1024*1024 or not data.startswith(b"\xff\xd8"):raise ValueError()
    return data
