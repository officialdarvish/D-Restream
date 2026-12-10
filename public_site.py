"""Persian, server-rendered public site. Streaming and existing orders remain separate."""
from flask import abort, g, redirect, render_template, request, url_for
from billing import catalog, PERIOD
from branding import DEFAULT_PUBLIC_PANEL_URL

SITE_ORIGIN=DEFAULT_PUBLIC_PANEL_URL
SITE_HOST=SITE_ORIGIN.split("://",1)[1]
PUBLIC_ENDPOINTS={"site_features","site_guide"}
PLATFORMS=(("aparat","آپارات"),("kick","Kick"),("youtube","YouTube"),("twitch","Twitch"),("telelive","TeleLive"))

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
