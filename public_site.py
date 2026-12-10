"""Persian, server-rendered public site. Streaming and existing orders remain separate."""
from flask import abort, g, redirect, render_template, request, url_for
from billing import catalog, PERIOD, PLANS, entitlement, plan_quote
from branding import DEFAULT_PUBLIC_PANEL_URL

SITE_ORIGIN=DEFAULT_PUBLIC_PANEL_URL
SITE_HOST=SITE_ORIGIN.split("://",1)[1]
PUBLIC_ENDPOINTS={"site_features","site_guide","site_plans","site_trust"}
PLATFORMS=(("aparat","آپارات"),("kick","Kick"),("youtube","YouTube"),("twitch","Twitch"),("telelive","TeleLive"))

TRUST={
    "about":("درباره ما","Service Gaming ابزار مدیریت پخش هم‌زمان است. اطلاعات هویت حقوقی یا حقیقی مالک، نشانی ثبتی و مشخصات کسب‌وکار پس از تأیید مالک درج می‌شوند."),
    "contact":("تماس و پشتیبانی","راه ارتباطی رسمی، ساعات پاسخ‌گویی و اطلاعات تماس هنوز برای انتشار تأیید نشده‌اند. کاربران فعلی می‌توانند از مسیر پشتیبانی موجود در حساب خود استفاده کنند."),
    "terms":("شرایط استفاده و خرید","پلن‌ها دوره، تعداد مقصد و سهمیه ورودی مشخص دارند. مبلغ خرید، تمدید یا ارتقا در حساب محاسبه می‌شود. شرایط قراردادی، زمان فعال‌سازی، محدودیت مصرف و تعهدات پشتیبانی هنوز برای خرید عمومی تأیید نشده‌اند."),
    "privacy":("حریم خصوصی","پنل برای ایجاد حساب، اطلاعات ثبت‌نام و برای مدیریت سرویس اطلاعات اشتراک و تنظیمات مقصد را پردازش می‌کند. سیاست کامل نگهداری، حذف داده، حقوق کاربران و مسئول تماس نیازمند تأیید مالک است."),
    "refund":("لغو و بازگشت وجه","سیاست لغو، بازگشت وجه و استثناهای آن هنوز تأیید نشده است. در این نسخه فروش عمومی و درگاه ملت فعال نیستند."),
    "complaints":("ثبت و پیگیری شکایت","کانال رسمی ثبت شکایت، شماره پیگیری، زمان پاسخ‌گویی و مسیر ارجاع هنوز از مالک دریافت نشده است. مسیر رسمی پیش از فعال شدن فروش عمومی تکمیل خواهد شد.")
}
def selected_plan():
    value=request.args.get("plan","")
    return value if value in PLANS else None

def public_root():
    return request.path=="/" and request.host.lower()==SITE_HOST

def is_public_indexable(response):
    return response.status_code==200 and bool(getattr(g,"site_indexable",False))

def canonical_host():
    # The origin is a configured constant, not an untrusted request Host.
    if request.host.lower()!=SITE_HOST:
        return redirect(SITE_ORIGIN+request.path,301)

def page(template,title,description,*,index=True,**values):
    g.site_indexable=index
    return render_template("site/"+template+".html",site_title=title,site_description=description,
                           canonical=SITE_ORIGIN+request.path,site_index=index,**values)

def landing(connect):
    with connect() as db:plans,_=catalog(db)
    return page("home","پخش هم‌زمان روی چند پلتفرم | Service Gaming",
                "سرویس پخش هم‌زمان با OBS، مدیریت مقصدها و مشاهده پلن‌های اشتراک سرویس گیمینگ.",
                plans=plans,days=PERIOD//86400,platforms=PLATFORMS)

def install_site(app,connect):
    @app.get("/features/")
    def site_features():
        other=canonical_host()
        if other:return other
        return page("features","امکانات پخش هم‌زمان | Service Gaming",
                    "مدیریت مقصدهای پخش، سهمیه ورودی و داک چت کیک و توییچ.",platforms=PLATFORMS)

    @app.get("/guide/")
    def site_guide():
        other=canonical_host()
        if other:return other
        return page("guide","راهنمای راه‌اندازی OBS | Service Gaming",
                    "راهنمای انتخاب سرور، افزودن مقصد و اتصال OBS به سرویس پخش هم‌زمان.")

    @app.get("/plans/")
    def site_plans():
        other=canonical_host()
        if other:return other
        with connect() as db:plans,_=catalog(db)
        return page("plans","پلن‌های اشتراک | Service Gaming","قیمت و سهمیه ورودی و تعداد مقصد اشتراک‌های 30 روزه.",plans=plans,days=PERIOD//86400)

    @app.get("/legal/<kind>/")
    def site_trust(kind):
        if kind not in TRUST:abort(404)
        other=canonical_host()
        if other:return other
        title,body=TRUST[kind]
        return page("trust",title+" | Service Gaming",body,index=False,heading=title,body=body)

    @app.get("/purchase/<plan>/")
    def site_order_review(plan):
        if plan not in PLANS:abort(404)
        other=canonical_host()
        if other:return other
        if not g.user:return redirect(url_for("login",plan=plan),303)
        if g.admin:return redirect(url_for("home"),303)
        with connect() as db:
            row,limit=entitlement(db,g.user["id"])
            plans,_=catalog(db)
            quote=plan_quote(row,limit,plans,plan)
        return page("purchase","مرور انتخاب اشتراک | Service Gaming","مرور مبلغ و شرایط اشتراک؛ پرداخت عمومی غیرفعال است.",index=False,plan=plans[plan],quote=quote,days=PERIOD//86400)
