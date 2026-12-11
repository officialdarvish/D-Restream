"""Persian, server-rendered public site. Streaming and existing orders remain separate."""
from flask import abort, g, redirect, render_template, request, url_for, Response, current_app
from billing import catalog, PERIOD, PLANS, entitlement, plan_quote
from domain_state import public_origin,former_web_hosts
from site_content import content_db, read_article, save_article, IMAGES, dates, valid_slug, media_key, image_info
from xml.etree import ElementTree as ET
import sqlite3
from site_content import open_content

def site_origin():
    if "site_origin" not in g:
        with current_app.extensions["site_connect"]() as db:g.site_origin=public_origin(db)
    return g.site_origin

def site_host():
    return site_origin().split("://",1)[1]
PUBLIC_ENDPOINTS={"site_features","site_guide","site_plans","site_trust","site_blog","site_article","site_sitemap","site_robots","site_media"}
PLATFORMS=(("aparat","آپارات"),("kick","Kick"),("youtube","YouTube"),("twitch","Twitch"),("telelive","TeleLive"))

TRUST={
    "about":("درباره ما","Service Gaming ابزار مدیریت پخش هم‌زمان است. اطلاعات هویت حقوقی یا حقیقی مالک، نشانی ثبتی و مشخصات کسب‌وکار پس از تأیید مالک درج می‌شوند."),
    "contact":("تماس و پشتیبانی","راه ارتباطی رسمی، ساعات پاسخ‌گویی و اطلاعات تماس هنوز برای انتشار تأیید نشده‌اند. در صورت پیکربندی پشتیبانی حساب، کاربران فعلی می‌توانند از همان مسیر استفاده کنند."),
    "terms":("شرایط استفاده و خرید","پلن‌ها دوره، تعداد مقصد و سهمیه ورودی مشخص دارند. مبلغ خرید، تمدید یا ارتقا در حساب محاسبه می‌شود. شرایط قراردادی، زمان فعال‌سازی، محدودیت مصرف و تعهدات پشتیبانی هنوز برای خرید عمومی تأیید نشده‌اند."),
    "privacy":("حریم خصوصی","پنل برای ایجاد حساب، اطلاعات ثبت‌نام و برای مدیریت سرویس اطلاعات اشتراک و تنظیمات مقصد را پردازش می‌کند. سیاست کامل نگهداری، حذف داده، حقوق کاربران و مسئول تماس نیازمند تأیید مالک است."),
    "refund":("لغو و بازگشت وجه","سیاست لغو، بازگشت وجه و استثناهای آن هنوز تأیید نشده است. در این نسخه فروش عمومی و درگاه ملت فعال نیستند."),
    "complaints":("ثبت و پیگیری شکایت","کانال رسمی ثبت شکایت، شماره پیگیری، زمان پاسخ‌گویی و مسیر ارجاع هنوز از مالک دریافت نشده است. مسیر رسمی پیش از فعال شدن فروش عمومی تکمیل خواهد شد.")
}
def selected_plan():
    value=request.args.get("plan","")
    return value if value in PLANS else None

def public_root():
    if request.path!="/":return False
    host=request.host.lower()
    if host in (site_host(),"www."+site_host()):return True
    with current_app.extensions["site_connect"]() as db:old=former_web_hosts(db)
    return host in old or (host.startswith("www.") and host[4:] in old)

def is_public_indexable(response):
    return response.status_code==200 and bool(getattr(g,"site_indexable",False))

def canonical_location(path):
    return site_origin()+path+("?" + request.query_string.decode("ascii","replace") if request.query_string else "")

def canonical_host(path=None):
    # Never derive a redirect scheme from the internal HTTP transport or forwarded headers.
    path=request.path if path is None else path
    if request.host.lower()!=site_host() or path!=request.path:
        return redirect(canonical_location(path),301)

def public_not_found():
    if request.method not in ("GET","HEAD") or request.accept_mimetypes.best=="application/json":return False
    if request.host.lower() not in (site_host(),"www."+site_host()):return False
    if request.endpoint in {"site_features","site_guide","site_plans","site_blog","site_article","site_trust"}:return True
    if request.endpoint is not None:return False
    # Public unknown URLs only; leave private namespaces and known private paths alone.
    first=request.path.strip("/").split("/",1)[0]
    private={"admin","api","preview","chat-dock","platform-chat","my-stream","my-destinations","manage","dashboard","login","register","logout","profile","servers","subscriptions","traffic","telegram","transactions","purchase","static","callback","webhook"}
    if first in private:return False
    if first in {"blog","legal","features","guide","plans"}:return True
    return not any(rule.rule.strip("/").split("/",1)[0]==first for rule in current_app.url_map.iter_rules())

def page(template,title,description,*,index=True,**values):
    g.site_indexable=index
    if index and template!="article":
        values["page_schema"]={"@context":"https://schema.org","@type":"WebSite" if template=="home" else "CollectionPage" if template=="blog" else "WebPage","name":title,"description":description,"url":site_origin()+request.path,"inLanguage":"fa"}
    return render_template("site/"+template+".html",site_title=title,site_description=description,
                           canonical=site_origin()+request.path,site_index=index,**values)

def landing(connect):
    other=canonical_host()
    if other:return other
    with connect() as db:plans,_=catalog(db)
    return page("home","سرویس پخش هم‌زمان استریم با OBS | Service Gaming",
                "با یک ورودی OBS مقصدهای پخش خود را تنظیم کنید و وضعیت ارسال، ظرفیت سرور و سهمیه اشتراک را در Service Gaming ببینید.",
                plans=plans,days=PERIOD//86400,platforms=PLATFORMS)

def install_site(app,connect):
    app.extensions['site_connect']=connect
    @app.get("/features/",strict_slashes=False)
    def site_features():
        other=canonical_host("/features/")
        if other:return other
        return page("features","مدیریت مقصدهای استریم، ترافیک و داک چت | Service Gaming",
                    "امکانات مدیریت مقصدهای استریم، بررسی سهمیه ورودی و داک خواندنی چت Kick و Twitch را بشناسید.",platforms=PLATFORMS)

    @app.get("/guide/",strict_slashes=False)
    def site_guide():
        other=canonical_host("/guide/")
        if other:return other
        obs_article=False
        try:
            with open_content(current_app.config["PUBLIC_CONTENT_DB"]) as db:
                row,alias=read_article(db,"obs-multistream")
                obs_article=row["slug"] if row and row["state"]=="published" else False
        except sqlite3.Error:
            current_app.logger.warning("Optional OBS article link unavailable")
        return page("guide","آموزش تنظیم Server URL و Stream Key در OBS | Service Gaming",
                    "مراحل انتخاب سرور، وارد کردن جداگانه Server URL و Stream Key در OBS، افزودن مقصد و بررسی وضعیت ارسال را دنبال کنید.",obs_article=obs_article)

    @app.get("/plans/",strict_slashes=False)
    def site_plans():
        other=canonical_host("/plans/")
        if other:return other
        with connect() as db:plans,_=catalog(db)
        return page("plans","مقایسه قیمت و پلن‌های پخش هم‌زمان | Service Gaming","تعرفه جاری، تعداد مقصدهای هم‌زمان و سهمیه ترافیک ورودی هر اشتراک را مقایسه کنید. پرداخت مستقیم عمومی هنوز فعال نیست.",plans=plans,days=PERIOD//86400)

    @app.get("/legal/<kind>/",strict_slashes=False)
    def site_trust(kind):
        if kind not in TRUST:abort(404)
        other=canonical_host(url_for("site_trust",kind=kind))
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

    @app.get("/blog/",strict_slashes=False)
    def site_blog():
        other=canonical_host("/blog/")
        if other:return other
        with content_db() as db:
            articles=db.execute("SELECT slug,title,description,author,published,updated,image,alt FROM articles WHERE state='published' ORDER BY published DESC,id DESC").fetchall()
        return page("blog","مقاله‌های OBS و مدیریت استریم چندمقصدی | Service Gaming","راهنماهای منتشرشده درباره تنظیم OBS، پخش روی چند پلتفرم و عیب‌یابی کیفیت استریم را مطالعه کنید.",articles=articles,dates=dates,images=IMAGES)

    def article_page(row,preview=False):
        stamp=dates(row["published"]) if row["published"] else None
        updated=dates(row["updated"])
        with content_db() as db:media=image_info(db,row["image"])
        schema=None
        if not preview:
            url=site_origin()+"/blog/"+row["slug"]+"/"
            article={"@context":"https://schema.org","@type":"Article","headline":row["title"],"description":row["description"],"datePublished":stamp,"dateModified":updated,"mainEntityOfPage":url}
            if row["author"]:article["author"]={"@type":"Person","name":row["author"]}
            article["publisher"]={"@type":"Organization","name":"Service Gaming"}
            if media:article["image"]=site_origin()+media["src"]
            schema=[article,{"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":[{"@type":"ListItem","position":1,"name":"خانه","item":site_origin()+"/"},{"@type":"ListItem","position":2,"name":"مقاله‌ها","item":site_origin()+"/blog/"},{"@type":"ListItem","position":3,"name":row["title"],"item":url}]}]
        return page("article",row["seo_title"]+" | Service Gaming",row["description"],index=not preview,row=row,stamp=stamp,updated=updated,preview=preview,schema=schema,media=media,origin=site_origin())

    @app.get("/blog/<slug>/",strict_slashes=False)
    def site_article(slug):
        if not valid_slug(slug):abort(404)
        with content_db() as db:
            row,alias=read_article(db,slug)
        if not row or row["state"]!="published":abort(404)
        other=canonical_host(url_for("site_article",slug=row["slug"]))
        if other:return other
        return article_page(row)

    @app.get("/blog/media/<key>/<variant>.webp")
    def site_media(key,variant):
        if not media_key(key) or variant not in ("full","small"):abort(404)
        with content_db() as db:
            public=db.execute("SELECT 1 FROM articles WHERE image=? AND state='published' LIMIT 1",(key,)).fetchone()
            if not public and not (g.user and g.user["role"]=="owner"):abort(404)
            row=db.execute("SELECT "+variant+" FROM article_media WHERE key=?",(key,)).fetchone()
        if not row:abort(404)
        if public:
            other=canonical_host()
            if other:return other
            g.site_indexable=True
        return Response(row[0],mimetype="image/webp")

    @app.get("/sitemap.xml")
    def site_sitemap():
        other=canonical_host()
        if other:return other
        with content_db() as db:
            rows=db.execute("SELECT slug,updated FROM articles WHERE state='published' ORDER BY slug").fetchall()
        root=ET.Element("urlset",xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
        for path,modified in [("/",None),("/features/",None),("/guide/",None),("/plans/",None),("/blog/",None)]+[("/blog/"+r["slug"]+"/",dates(r["updated"])) for r in rows]:
            item=ET.SubElement(root,"url");ET.SubElement(item,"loc").text=site_origin()+path
            if modified:ET.SubElement(item,"lastmod").text=modified
        g.site_indexable=True
        return Response(ET.tostring(root,encoding="utf-8",xml_declaration=True),mimetype="application/xml")

    @app.get("/robots.txt")
    def site_robots():
        other=canonical_host()
        if other:return other
        g.site_indexable=True
        # Public login and purchase remain crawlable to expose their noindex.
        return Response("User-agent: *\nDisallow: /admin/\nDisallow: /api/\nDisallow: /preview/\nDisallow: /chat-dock\nSitemap: "+site_origin()+"/sitemap.xml\n",mimetype="text/plain")

    def editor_only():
        if not g.user or g.user["role"]!="owner":abort(403)

    @app.get("/admin/site/articles")
    def site_editor():
        editor_only()
        with content_db() as db:
            rows=db.execute("SELECT id,slug,title,state,updated FROM articles ORDER BY updated DESC,id DESC").fetchall()
        return page("editor","مدیریت مقاله‌ها | Service Gaming","ویرایش محتوای سایت.",index=False,rows=rows)

    @app.route("/admin/site/articles/<int:aid>",methods=["GET","POST"])
    def site_edit_article(aid):
        editor_only()
        if request.method=="POST":
            try:
                with content_db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    aid=save_article(db,aid,request.form,request.files.get("image_upload"))
                return redirect(url_for("site_edit_article",aid=aid),303)
            except ValueError as exc:
                return page("edit","ویرایش مقاله | Service Gaming","ویرایش خصوصی.",index=False,row=request.form,aid=aid,error=str(exc),images=IMAGES),400
        with content_db() as db:
            row=db.execute("SELECT * FROM articles WHERE id=?",(aid,)).fetchone() if aid else None
        if aid and not row:abort(404)
        return page("edit","ویرایش مقاله | Service Gaming","ویرایش خصوصی.",index=False,row=dict(row) if row else {},aid=aid,error="",images=IMAGES)

    @app.get("/admin/site/articles/<int:aid>/preview")
    def site_preview_article(aid):
        editor_only()
        with content_db() as db:row=db.execute("SELECT * FROM articles WHERE id=?",(aid,)).fetchone()
        if not row:abort(404)
        return article_page(row,preview=True)
