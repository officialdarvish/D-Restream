"""Independent SQLite content store. No account DB schema or streaming changes."""
from contextlib import contextmanager
from datetime import datetime,timezone
import re,sqlite3,time
from flask import current_app

# Existing local brand artwork only; arbitrary HTML, URLs and uploaded executable files are not accepted.
IMAGES={"youtube":"/static/platforms/youtube.png","telelive":"/static/platforms/telelive.png","aparat":"/static/platforms/aparat.svg","kick":"/static/platforms/kick.svg","twitch":"/static/platforms/twitch.svg"}
SEEDS=[
("obs-multistream","راه‌اندازی پخش هم‌زمان با OBS","راهنمای عملی انتخاب سرور، تنظیم مقصدها و اتصال OBS به سرویس پخش هم‌زمان.",
"""پخش هم‌زمان به این معناست که یک ورودی از OBS به سرویس می‌رسد و سرویس آن را به مقصدهای تنظیم‌شده ارسال می‌کند. ابتدا ظرفیت اشتراک و دسترسی حساب مقصدها را بررسی کنید؛ یک اتصال ورودی به معنی تضمین کیفیت یا دسترسی همه مقصدها نیست.

در پنل Service Gaming اشتراک فعال و یک سرور مناسب انتخاب کنید. از داشبورد هر پلتفرم نشانی سرور پخش و کلید اختصاصی را دریافت کنید. هر مقصد را جداگانه اضافه کنید و کلیدها را در پیام یا تصویر عمومی قرار ندهید.

در OBS، بخش Settings سپس Stream را باز کنید. سرویس Custom را انتخاب کنید و نشانی ورودی و کلید اختصاصی حساب را از صفحه اطلاعات ری‌استریم وارد کنید. پس از شروع پخش، ابتدا وضعیت ورودی را بررسی کنید و سپس مقصدها را کنترل کنید.

اگر ورودی برقرار است اما مقصد فعال نیست، نشانی مقصد، اعتبار کلید و وضعیت حساب همان پلتفرم را بررسی کنید. اگر ورودی قطع است، شبکه ارسال و تنظیمات OBS را بررسی کنید. قبل از پخش اصلی، یک آزمون کوتاه در شرایط مجاز انجام دهید."""),
("aparat-youtube-multistream","پخش هم‌زمان در آپارات و یوتیوب","مراحل تنظیم دو مقصد و بررسی مستقل وضعیت ارسال در آپارات و YouTube.",
"""برای ارسال هم‌زمان به آپارات و YouTube، ابتدا مطمئن شوید هر دو حساب اجازه پخش زنده دارند. نشانی پخش و کلید هر پلتفرم از داشبورد همان سرویس دریافت می‌شود؛ این مقادیر را از منابع غیررسمی کپی نکنید.

در پنل Service Gaming دو مقصد مستقل با نوع پلتفرم مناسب ایجاد کنید. اشتراک باید حداقل دو مقصد هم‌زمان را پوشش دهد و سرور انتخاب‌شده ظرفیت لازم را داشته باشد. کلید هر مقصد فقط برای همان مقصد استفاده می‌شود.

OBS را به ورودی اختصاصی پنل متصل کنید. پس از شروع ارسال، وضعیت هر دو مقصد را جداگانه در پنل و داشبورد رسمی پلتفرم بررسی کنید. برقرار بودن یک مقصد تضمین‌کننده ارسال مقصد دیگر نیست.

اگر یکی از مقصدها قطع شد، ابتدا خطای همان مقصد، مجوز پخش و اعتبار کلید را بررسی کنید. تغییر دادن کلید یا نشانی ورودی OBS برای حل خطای یک مقصد معمولاً اولین اقدام مناسب نیست."""),
("stream-bitrate-troubleshooting","انتخاب بیت‌ریت و رفع قطعی استریم","روش انتخاب نرخ ارسال مناسب و بررسی قطعی ورودی، مقصد و شبکه.",
"""بیت‌ریت مقدار داده ارسالی در واحد زمان است. انتخاب آن به کیفیت تصویر، وضوح و نرخ فریم، ظرفیت آپلود پایدار و محدودیت پلتفرم مقصد بستگی دارد. یک عدد ثابت برای همه شبکه‌ها و پلتفرم‌ها مناسب نیست.

ابتدا توصیه‌های جاری پلتفرم مقصد و توان واقعی آپلود را بررسی کنید. برای نوسان شبکه حاشیه ظرفیت در نظر بگیرید. در OBS پنجره Stats را باز کنید و افت فریم شبکه، بار رمزگذار و افت فریم رندر را جدا بررسی کنید؛ هر کدام منشأ متفاوتی دارند.

در Service Gaming وضعیت ورودی و ارسال هر مقصد را جدا بخوانید. وقتی ورودی قطع است، بررسی اتصال OBS، نشانی ورودی و شبکه اولویت دارد. وقتی ورودی برقرار اما یک مقصد قطع است، تنظیمات و شرایط همان مقصد را بررسی کنید.

سهمیه ورودی پلن نیز با مصرف داده کاهش می‌یابد. قبل از پخش طولانی، سهمیه و ظرفیت سرور را بررسی کنید. پس از تغییر یک تنظیم، تست کوتاهی انجام دهید تا بتوانید اثر آن را از تغییرات دیگر جدا کنید.""")
]

def dates(value):
    return datetime.fromtimestamp(value,timezone.utc).isoformat(timespec="seconds")
def valid_slug(value):
    return isinstance(value,str) and bool(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*",value)) and len(value)<=100
@contextmanager
def open_content(path):
    db=sqlite3.connect(path,timeout=10)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:yield db
    finally:db.close()
def content_db():
    return open_content(current_app.config["PUBLIC_CONTENT_DB"])
def init_content(path):
    with open_content(path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS articles(id INTEGER PRIMARY KEY,slug TEXT UNIQUE NOT NULL,title TEXT NOT NULL,seo_title TEXT NOT NULL,description TEXT NOT NULL,body TEXT NOT NULL,author TEXT NOT NULL DEFAULT '',image TEXT NOT NULL DEFAULT '',alt TEXT NOT NULL DEFAULT '',state TEXT NOT NULL CHECK(state IN ('draft','published')),published INTEGER,updated INTEGER NOT NULL,revision INTEGER NOT NULL DEFAULT 1)""")
        db.execute("CREATE TABLE IF NOT EXISTS article_aliases(slug TEXT PRIMARY KEY,article_id INTEGER NOT NULL REFERENCES articles(id))")
        db.execute("CREATE TABLE IF NOT EXISTS content_meta(key TEXT PRIMARY KEY)")
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM content_meta WHERE key='seed-v1'").fetchone():
            for slug,title,desc,body in SEEDS:
                db.execute("INSERT INTO articles(slug,title,seo_title,description,body,state,updated) VALUES (?,?,?,?,?,'draft',?)",(slug,title,title,desc,body,int(time.time())))
            db.execute("INSERT INTO content_meta VALUES ('seed-v1')")
def read_article(db,slug):
    row=db.execute("SELECT * FROM articles WHERE slug=?",(slug,)).fetchone()
    if row:return row,False
    return db.execute("SELECT a.* FROM article_aliases x JOIN articles a ON a.id=x.article_id WHERE x.slug=?",(slug,)).fetchone(),True
def save_article(db,aid,form):
    limits={"slug":100,"title":150,"seo_title":120,"description":300,"body":18000,"author":100,"image":40,"alt":180}
    v={k:form.get(k,"").strip() for k in limits}
    state=form.get("state","")
    if any(len(v[k])>n for k,n in limits.items()) or not valid_slug(v["slug"]) or not all(v[k] for k in ("title","seo_title","description","body")) or state not in ("draft","published"):
        raise ValueError("نامک و اطلاعات ضروری مقاله را بررسی کنید.")
    if state=="published" and not v["author"]:raise ValueError("نام نویسنده برای انتشار لازم است.")
    if v["image"] and (v["image"] not in IMAGES or not v["alt"]):raise ValueError("تصویر مجاز و متن جایگزین را انتخاب کنید.")
    if not v["image"]:v["alt"]=""
    row=db.execute("SELECT * FROM articles WHERE id=?",(aid,)).fetchone() if aid else None
    if aid and not row:raise ValueError("مقاله پیدا نشد.")
    if row and str(row["revision"])!=form.get("revision",""):raise ValueError("نسخه مقاله تغییر کرده؛ صفحه را تازه‌سازی کنید.")
    other,alias=read_article(db,v["slug"])
    if other and (other["id"]!=aid or alias):raise ValueError("این نامک قبلاً استفاده شده است.")
    now=int(time.time())
    published=row["published"] if row else None
    if state=="published" and published is None:published=now
    args=tuple(v[k] for k in limits)+(state,published,now)
    if row:
        if row["slug"]!=v["slug"]:
            db.execute("INSERT INTO article_aliases VALUES (?,?)",(row["slug"],aid))
        db.execute("UPDATE articles SET slug=?,title=?,seo_title=?,description=?,body=?,author=?,image=?,alt=?,state=?,published=?,updated=?,revision=revision+1 WHERE id=?",args+(aid,))
        return aid
    return db.execute("INSERT INTO articles(slug,title,seo_title,description,body,author,image,alt,state,published,updated) VALUES (?,?,?,?,?,?,?,?,?,?,?)",args).lastrowid
