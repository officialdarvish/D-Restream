"""Persian, server-rendered public site. Streaming and existing orders remain separate."""
from flask import abort, g, redirect, render_template, request, url_for, Response, current_app
from billing import catalog, PERIOD, PLANS, entitlement, plan_quote
from domain_state import public_origin,former_web_hosts
from site_content import content_db, read_article, save_article, IMAGES, dates, valid_slug, media_key, image_info, article_blocks
from xml.etree import ElementTree as ET
import sqlite3
from site_content import open_content

def site_origin():
    if "site_origin" not in g:
        with current_app.extensions["site_connect"]() as db:g.site_origin=public_origin(db)
    return g.site_origin

def site_host():
    return site_origin().split("://",1)[1]
PUBLIC_ENDPOINTS={"site_features","site_guide","site_plans","site_trust","site_blog","site_article","site_sitemap","site_robots","site_media","site_order_review"}
PLATFORMS=(("aparat","آپارات"),("kick","Kick"),("youtube","YouTube"),("twitch","Twitch"),("telelive","TeleLive"))

# Editorial content only. Trust pages remain noindex until separately approved.
TRUST={
    "about": {
        "heading": "درباره ما",
        "title": "درباره Service Gaming و شیوه پخش هم‌زمان",
        "description": "Service Gaming برای مدیریت یک ورودی استریم و ارسال به چند مقصد ساخته شده است؛ با هدف محصول، کاربران آن و شیوه کار سرویس آشنا شوید.",
        "lead": "Service Gaming یک سرویس مدیریت پخش هم‌زمان برای استریمرها، تولیدکنندگان محتوا و برگزارکنندگان پخش زنده است که می‌خواهند از یک ورودی OBS به چند مقصد ارسال کنند.",
        "notice": "",
        "sections": [
            {
                "heading": "چه مسئله‌ای را حل می‌کنیم؟",
                "paragraphs": [
                    "وقتی پخش در چند پلتفرم انجام می‌شود، تنظیم چند اتصال مستقل و بررسی جداگانه وضعیت هر خروجی می‌تواند دشوار باشد. Service Gaming مسیر تنظیم مقصدها و مشاهده وضعیت آن‌ها را در یک پنل جمع می‌کند. کاربر یک ورودی را به سرور اختصاص‌یافته ارسال می‌کند و سرویس تلاش می‌کند آن را به مقصدهای فعال حساب منتقل کند."
                ],
                "links": []
            },
            {
                "heading": "فرایند کار سرویس",
                "paragraphs": [
                    "پس از آماده بودن حساب و اشتراک، کاربر سرور قابل انتخاب را اختصاص می‌دهد، مقصدها را با اطلاعات رسمی حساب‌های خود ثبت می‌کند و OBS را به نشانی و کلید ورودی اختصاصی متصل می‌کند. وضعیت ورودی و خروجی‌ها از پنل قابل بررسی است؛ دریافت نهایی تصویر و صدا باید در پلتفرم مقصد هم بررسی شود."
                ],
                "links": []
            },
            {
                "heading": "برای چه کسانی مناسب است؟",
                "paragraphs": [
                    "برای پخش‌کننده‌ای که می‌خواهد چند مقصد را از یک رابط مدیریت کند و بر ظرفیت اشتراک و مصرف ترافیک نظارت داشته باشد. انتخاب پلن، سرور و کیفیت استریم به نیاز کاربر، توان شبکه و شرایط پلتفرم‌های مقصد بستگی دارد. این سرویس جایگزین حساب پلتفرم مقصد یا مجوز پخش آن نیست."
                ],
                "links": [
                    {
                        "label": "امکانات سرویس",
                        "href": "/features/"
                    },
                    {
                        "label": "راهنمای اولین پخش",
                        "href": "/guide/"
                    }
                ]
            },
            {
                "heading": "معرفی محصول",
                "paragraphs": [
                    "تمرکز Service Gaming بر ساده‌تر کردن مدیریت مسیر پخش است: یک ورودی، مقصدهای قابل تنظیم و وضعیت قابل بررسی. این معرفی درباره خود محصول است؛ مشخصات قانونی کسب‌وکار و اطلاعات تماس رسمی تا زمان تأیید منتشر نمی‌شوند."
                ],
                "links": [
                    {
                        "label": "تماس و پشتیبانی",
                        "href": "/legal/contact/"
                    },
                    {
                        "label": "مقایسه پلن‌ها",
                        "href": "/plans/"
                    }
                ]
            }
        ]
    },
    "contact": {
        "heading": "تماس و پشتیبانی",
        "title": "تماس و پشتیبانی Service Gaming؛ راهنمای پیگیری مشکل",
        "description": "مسیرهای بررسی مشکل OBS، اختلال مقصد، حساب و اشتراک، اطلاعات ضروری گزارش و وضعیت فعلی کانال رسمی پشتیبانی Service Gaming.",
        "lead": "برای پیگیری یک مشکل ابتدا مشخص کنید موضوع به اتصال OBS، ارسال به یک مقصد، حساب یا اشتراک مربوط است. مسیرهای زیر کمک می‌کنند اطلاعات درست را پیدا کنید و از ارسال اطلاعات محرمانه جلوگیری شود.",
        "notice": "کانال مستقیم تماس در تلگرام در همین صفحه آمده است. ارسال پیام در تلگرام به‌خودی‌خود تیکت یا شمارهٔ پیگیری ایجاد نمی‌کند.",
        "sections": [
            {
                "heading": "تماس مستقیم در تلگرام",
                "paragraphs": ["برای تماس با پشتیبانی Service Gaming از لینک مستقیم زیر استفاده کنید. فقط شرح مسئله و اطلاعات لازم را ارسال کنید."],
                "links": [{"label": "تماس مستقیم در تلگرام", "href": "https://t.me/itsme_Darvish"}]
            },
            {
                "heading": "مشکل در راه‌اندازی OBS",
                "paragraphs": [
                    "ابتدا راهنمای اتصال را دنبال کنید و در پنل از بخش «اطلاعات ری‌استریم» اشتراک، سرور و وضعیت ورودی را بررسی کنید. اگر OBS اتصال دارد اما یکی از مقصدها ارسال نمی‌شود، در «مقصدها» وضعیت همان خروجی را ببینید و حساب مقصد را جدا بررسی کنید."
                ],
                "links": [
                    {
                        "label": "راهنمای اتصال OBS",
                        "href": "/guide/"
                    }
                ]
            },
            {
                "heading": "قطعی پخش یا مشکل حساب و اشتراک",
                "paragraphs": [
                    "برای قطعی پخش، زمان تقریبی مشکل، وضعیت ورودی و نام پلتفرم خروجی درگیر را یادداشت کنید. در «سرورها» وضعیت دسترسی و در «حساب کاربری» یا «خرید اشتراک» اعتبار و سهمیه را بررسی کنید. برای مسئله مالی، «تاریخچه تراکنش‌ها» محل مشاهده شناسه و وضعیت سفارش حساب است. باز کردن این صفحات به معنی ثبت درخواست پشتیبانی نیست."
                ],
                "links": [
                    {
                        "label": "ورود برای بررسی حساب",
                        "href": "/login"
                    },
                    {
                        "label": "شرایط خرید و استفاده",
                        "href": "/legal/terms/"
                    }
                ]
            },
            {
                "heading": "مسیر ارتباط در حساب متصل به تلگرام",
                "paragraphs": [
                    "پنل مسیر «اتصال تلگرام» دارد. اگر ربات سرویس برای حساب شما فعال است و حساب خود را به آن متصل کرده‌اید، در چت خصوصی ربات گزینه «ثبت تیکت» را بررسی کنید. در نسخه دارای این قابلیت، موضوع را انتخاب کنید، شرح را بنویسید و پیش‌نمایش را تأیید کنید تا شماره SG دریافت کنید. از «تیکت‌های من» وضعیت و پاسخ را ببینید. باز کردن پروفایل، پیام مستقیم به مخاطب رسمی یا نوشتن پیش‌نویس بدون تأیید، ثبت درخواست محسوب نمی‌شود. اگر گزینه تیکت در ربات موجود نیست، از تماس مستقیم استفاده کنید.",
                    "از رباتی که خود پنل معرفی می‌کند استفاده کنید؛ به شناسه‌های مشابه اعتماد نکنید. تماس مستقیم با مخاطب رسمی در بالای همین صفحه بدون اتصال حساب نیز در دسترس است و شماره تیکت ایجاد نمی‌کند."
                ],
                "links": [
                    {
                        "label": "بخش اتصال تلگرام (نیازمند ورود)",
                        "href": "/telegram"
                    }
                ]
            },
            {
                "heading": "برای گزارش چه اطلاعاتی آماده کنیم؟",
                "paragraphs": [
                    "شرح کوتاه مسئله و زمان تقریبی رخداد، و فقط در صورت ارتباط شناسه اشتراک یا سفارش/تراکنش را آماده کنید. برای مشکل استریم نام پلتفرم درگیر و وضعیت ورودی یا خروجی کافی است. در صورت نیاز به تصویر، اطلاعات محرمانه و مشخصات اشخاص دیگر را بپوشانید.",
                    "رمز عبور، کد ورود، کد اتصال تلگرام، کلید استریم یا لینک خصوصی Dock را برای پشتیبانی نفرستید. اطلاعات کارت بانکی و تصویر کامل مدارک هویتی را نیز در پیام عمومی قرار ندهید. تنها از کانال رسمی تأییدشده استفاده کنید."
                ],
                "links": [
                    {
                        "label": "لغو و بازگشت وجه",
                        "href": "/legal/refund/"
                    },
                    {
                        "label": "ثبت و پیگیری شکایت",
                        "href": "/legal/complaints/"
                    }
                ]
            }
        ]
    },
    "terms": {
        "heading": "شرایط خرید و استفاده",
        "title": "شرایط خرید و استفاده از اشتراک Service Gaming",
        "description": "وضعیت فروش عمومی، مدت و قیمت اشتراک، ظرفیت مقصد، سهمیه، فعال‌سازی، تمدید، ارتقا و پیگیری سفارش در Service Gaming.",
        "lead": "این صفحه شیوه فعلی استفاده از سرویس و مرور اشتراک را توضیح می‌دهد. خرید عمومی و پرداخت مستقیم ملت هنوز فعال نیست. مشاهده پلن، ورود یا مرور مبلغ به‌تنهایی اشتراک را فعال نمی‌کند و مبلغی نمی‌گیرد.",
        "notice": "این توضیحات بیان عملکرد فعلی پنل است، نه قرارداد نهایی فروش عمومی یا تضمین کیفیت و بازپرداخت. شرایط قراردادی کامل پس از تصویب مالک و بررسی مقررات قابل‌اعمال منتشر می‌شود.",
        "sections": [
            {
                "heading": "مدت سرویس، قیمت و واحد پول",
                "paragraphs": [
                    "دوره استاندارد، مبلغ به تومان، ظرفیت مقصد و سهمیه هر پلن در صفحه پلن‌ها از تعرفه پنل خوانده می‌شوند. مبلغ قابل اعمال برای حساب، با توجه به وضعیت اشتراک در صفحه مرور یا خرید اشتراک محاسبه می‌شود. قیمت درج‌شده در این متن تکرار نمی‌شود تا با تغییر تعرفه اختلاف ایجاد نشود."
                ],
                "links": [
                    {
                        "label": "تعرفه و دوره جاری پلن‌ها",
                        "href": "/plans/"
                    }
                ]
            },
            {
                "heading": "تعداد مقصد، سهمیه و شرایط استفاده",
                "paragraphs": [
                    "تعداد مقصدهای قابل ثبت و فعال‌سازی به ظرفیت پلن و وضعیت اشتراک وابسته است. سهمیه اعلام‌شده مربوط به ترافیک ورودی است و در برخی سرورها حجم قابل استفاده جداگانه نیز محدودکننده است. ظرفیت و وضعیت سرور ممکن است امکان اختصاص یا ارسال را محدود کند. کاربر باید از حساب مقصدی که مجاز به پخش در آن است استفاده کند و شرایط همان پلتفرم را رعایت کند."
                ],
                "links": []
            },
            {
                "heading": "فعال‌سازی اشتراک و رسید",
                "paragraphs": [
                    "مرور پلن در سایت عمومی سفارش یا پرداخت ایجاد نمی‌کند. اگر برای حساب فعلی روش پرداخت موجود در پنل یا ربات متصل فعال باشد، وضعیت سفارش و تأیید پرداخت تعیین‌کننده فعال‌سازی است. ثبت رسید در فرایند موجود به معنی تأیید وجه یا فعال‌سازی قطعی نیست؛ نتیجه را در «تاریخچه تراکنش‌ها» و اعتبار اشتراک بررسی کنید. زمان قطعی فعال‌سازی برای فروش عمومی تأیید نشده است."
                ],
                "links": []
            },
            {
                "heading": "تمدید و تغییر پلن",
                "paragraphs": [
                    "در پنل، تمدید همان پلن با تعرفه جاری محاسبه می‌شود. ارتقا به پلن با ظرفیت بیشتر بر اساس اختلاف قیمت قابل اعمال در پنل انجام می‌شود و تنزل پلن در دوره فعال از مسیر مرور پلن ارائه نمی‌شود. تمدید یا ارتقا صرفاً با مشاهده پیشنهاد یا کلیک روی بررسی پلن اعمال نمی‌شود. تاریخ پایان، سهمیه و ظرفیت جدید را پس از تأیید در حساب خود بررسی کنید."
                ],
                "links": []
            },
            {
                "heading": "پیگیری اختلال، سفارش و لغو",
                "paragraphs": [
                    "اگر اتصال یا خروجی دچار مشکل است، ابتدا وضعیت ورودی، سرور، مقصد و سهمیه را بررسی کنید. برای سفارش یا رسید، شناسه و وضعیت ثبت‌شده در تاریخچه تراکنش‌ها را نگه دارید. راه‌های موجود بررسی و ارتباط در صفحه تماس توضیح داده شده است. سیاست بازگشت وجه و شکایت را جدا بخوانید؛ ثبت درخواست یا لغو یک سفارش به معنی بازپرداخت خودکار نیست."
                ],
                "links": [
                    {
                        "label": "تماس و پشتیبانی",
                        "href": "/legal/contact/"
                    },
                    {
                        "label": "لغو و بازگشت وجه",
                        "href": "/legal/refund/"
                    },
                    {
                        "label": "ثبت و پیگیری شکایت",
                        "href": "/legal/complaints/"
                    }
                ]
            }
        ]
    },
    "privacy": {
        "heading": "حریم خصوصی",
        "title": "حریم خصوصی و اطلاعات پردازش‌شده در Service Gaming",
        "description": "اطلاعات حساب، اشتراک، کلیدهای اتصال، کوکی نشست، گزارش‌های عملیاتی و سرویس‌های ثالث در پنل چگونه استفاده می‌شوند و چه مواردی هنوز نیازمند سیاست مصوب هستند.",
        "lead": "پنل برای ایجاد حساب، کنترل دسترسی، مدیریت اشتراک و ارسال پخش، اطلاعاتی را پردازش می‌کند. این توضیح بر عملکرد فعلی نرم‌افزار استوار است و سیاست جامع نگهداری و حقوق کاربران هنوز برای انتشار نهایی تأیید نشده است.",
        "notice": "",
        "sections": [
            {
                "heading": "حساب کاربری و دسترسی",
                "paragraphs": [
                    "نام و نام خانوادگی، نام کاربری، تاریخ تولد، ایمیل، شناسه حساب، نقش و اطلاعات ورود برای ثبت حساب، شناسایی کاربر و کنترل دسترسی استفاده می‌شوند. در کد پنل، رمز عبور به‌صورت هش Argon2 ذخیره می‌شود، نه متن قابل نمایش. کاربر در حساب خود بخشی از مشخصات را می‌بیند و مدیران مجاز در حدود مسیرهای مدیریتی به اطلاعات لازم برای اداره حساب دسترسی دارند. سطح دسترسی کاربر عادی با مدیر یکسان نیست.",
                    "بخش «حساب کاربری» محل مشاهده اطلاعات حساب است؛ در نسخه بررسی‌شده مسیر خودکار درخواست اصلاح همه مشخصات یا حذف کامل حساب احراز نشده است. برای درخواست اصلاح یا حذف، از راه تماس مستقیم تأییدشده در صفحه تماس استفاده کنید؛ در صورت دسترسی به تیکت حساب نیز می‌توانید درخواست را ثبت کنید. زمان انجام، شرایط احراز هویت و نحوه رسیدگی هنوز سیاست تأییدشده ندارند."
                ],
                "links": [
                    {
                        "label": "مسیرهای تماس موجود",
                        "href": "/legal/contact/"
                    }
                ]
            },
            {
                "heading": "اشتراک، ترافیک و تراکنش",
                "paragraphs": [
                    "نوع پلن، شروع و پایان اعتبار، سهمیه و مصرف، شناسه و مبلغ سفارش، وضعیت و زمان بررسی برای محاسبه دسترسی و مدیریت تراکنش‌ها پردازش می‌شوند. کاربر تاریخچه مربوط به حساب خود را می‌بیند و مسیرهای مالی مدیریتی برای افراد دارای نقش مجاز در دسترس هستند. در فرایند رسید تلگرامی، شناسه فایل رسید به‌صورت رمزگذاری‌شده در نرم‌افزار ثبت می‌شود و مدیر مجاز می‌تواند در شرایط لازم رسید را از ربات دریافت کند. این بیان به معنی تأیید فعال بودن روش پرداخت در همه حساب‌ها نیست."
                ],
                "links": []
            },
            {
                "heading": "اتصال استریم، مقصدها و چت",
                "paragraphs": [
                    "نشانی و کلید ورودی اختصاصی، تنظیمات مقصد، وضعیت اتصال و اطلاعات لازم برای تخصیص سرور پردازش می‌شوند تا سرویس بتواند ورودی را به مقصد بفرستد. در کد، کلید ورودی و اطلاعات مقصد در پایگاه داده با Fernet رمزگذاری می‌شوند. مؤلفه‌های مجاز ارسال برای انجام کار به اطلاعات لازم دسترسی دارند؛ این موضوع تضمین رمزگذاری همه داده‌های زیرساخت یا بکاپ‌ها نیست.",
                    "برای چت پلتفرم، نام کانال و توکن لینک خصوصی پردازش می‌شوند. توکن ذخیره‌شده رمزگذاری می‌شود و اعتبارسنجی با هش انجام می‌شود. پیام‌های دریافتی چت در یک بافر محدود حافظه برای نمایش Dock استفاده می‌شوند. هر شخصی که لینک خصوصی معتبر را در اختیار داشته باشد می‌تواند داک را باز کند. از پنل می‌توانید مقصد یا لینک چت را حذف و لینک چت را تعویض کنید؛ این اقدامات معادل حذف کامل تاریخچه، لاگ یا حساب نیستند."
                ],
                "links": []
            },
            {
                "heading": "کوکی نشست و امنیت ورود",
                "paragraphs": [
                    "کوکی نشست برای حفظ ورود، کوکی موقت مهمان برای اعتبارسنجی فرم و کوکی زبان برای یادآوری انتخاب فارسی یا انگلیسی استفاده می‌شوند. نشست‌های وب در کد با توکن هش‌شده و زمان انقضا ثبت می‌شوند و خروج از حساب نشست جاری را لغو می‌کند. محدودسازی تلاش‌های ورود و اعتبارسنجی فرم برای جلوگیری از درخواست‌های نامعتبر به کار می‌روند. می‌توانید از حساب خارج شوید یا کوکی‌ها را از مرورگر پاک کنید؛ پاک کردن کوکی به معنی حذف حساب نیست."
                ],
                "links": []
            },
            {
                "heading": "آمار، گزارش‌های عملیاتی و پشتیبانی",
                "paragraphs": [
                    "مقادیر مصرف داده، وضعیت اتصال سرورها، رخداد خطا و شناسه‌های عملیاتی برای محاسبه سهمیه و عیب‌یابی پردازش می‌شوند. سازوکار گزارش ساختاریافته، رخدادها را به فیلدهای محدود فنی تبدیل می‌کند و در صورت فعال بودن گزارش تلگرامی، گزارش عملیاتی به مدیر مربوط می‌رسد. این توصیف فقط مربوط به همان سازوکار است؛ تنظیم واقعی لاگ‌های وب‌سرور، میزبان، مدت نگهداری و آمارگیری ثالث در محیط نصب‌شده احراز نشده است.",
                    "اگر برای پشتیبانی اطلاعاتی ارسال می‌کنید، فقط شرح مشکل، زمان و شناسه مرتبط را ارائه دهید و از ارسال رمز، کد ورود یا کلید استریم خودداری کنید. نحوه رسیدگی به درخواست‌های اصلاح یا حذف اطلاعات پشتیبانی هنوز تأیید نشده است."
                ],
                "links": []
            },
            {
                "heading": "سرویس‌های ثالث و نگهداری داده",
                "paragraphs": [
                    "ارسال استریم با پلتفرم‌های مقصد تنظیم‌شده ارتباط برقرار می‌کند و داک چت برای نمایش پیام‌ها به سرویس‌های Kick و Twitch متصل می‌شود. در صورت استفاده از اتصال تلگرام، شناسه تلگرام به حساب مرتبط می‌شود و ربات برای مدیریت حساب و فرایند سفارش با تلگرام ارتباط دارد. سیاست‌های این سرویس‌ها مستقل از Service Gaming هستند. قطع اتصال تلگرام در پنل، پیوند حساب را حذف می‌کند اما تضمین حذف اطلاعات نزد سرویس ثالث نیست.",
                    "مدت کلی نگهداری داده‌ها و بکاپ، محل میزبانی، فهرست دسترسی‌های عملیاتی، رویه حذف کامل و سیاست آمارگیری یا سرویس‌های ثالث هنوز برای انتشار نهایی تأیید نشده‌اند. برای درخواست مربوط به داده، مسیر رسمی در صورت موجود بودن از صفحه تماس قابل پیگیری است؛ هیچ مهلت یا حذف خودکار کلی در این صفحه وعده داده نمی‌شود."
                ],
                "links": [
                    {
                        "label": "تماس و پشتیبانی",
                        "href": "/legal/contact/"
                    },
                    {
                        "label": "ثبت و پیگیری شکایت",
                        "href": "/legal/complaints/"
                    }
                ]
            }
        ]
    },
    "refund": {
        "heading": "لغو و بازگشت وجه",
        "title": "لغو اشتراک، وضعیت سفارش و بازگشت وجه",
        "description": "راهنمای پیگیری سفارش فعال‌نشده، اختلال پس از فعال‌سازی، پرداخت ناموفق یا کسر وجه و درخواست لغو در Service Gaming.",
        "lead": "وضعیت سفارش، فعال شدن اشتراک و انتقال واقعی وجه سه موضوع جدا هستند. خرید عمومی و پرداخت مستقیم ملت هنوز فعال نیست؛ این صفحه برای شناخت وضعیت حساب‌ها و سفارش‌های موجود و آماده کردن اطلاعات پیگیری است.",
        "notice": "سیاست نهایی بازپرداخت، مهلت، مبلغ، استثناها، روش و زمان برگشت وجه هنوز برای انتشار تصویب نشده است. این متن قرارداد نهایی نیست و نتیجه هیچ درخواست بازپرداختی را از پیش تعیین نمی‌کند.",
        "sections": [
            {
                "heading": "سفارشی که هنوز فعال نشده است",
                "paragraphs": [
                    "در پنل به «تاریخچه تراکنش‌ها» بروید و وضعیت سفارش و شناسه آن را بررسی کنید. اگر سفارش در انتظار ارسال رسید باشد و گزینه لغو در جزئیات آن نمایش داده شود، از همان گزینه می‌توان سفارش واجد شرایط را لغو کرد. لغو سفارش در انتظار رسید با برگشت وجه یکسان نیست. اگر وجه انتقال داده‌اید یا رسید در انتظار بررسی است، وضعیت را دوباره بررسی کنید و موضوع را از مخاطب رسمی موجود پیگیری کنید."
                ],
                "links": []
            },
            {
                "heading": "اختلال پس از فعال‌سازی",
                "paragraphs": [
                    "اگر اشتراک فعال است ولی پخش مشکل دارد، وضعیت ورودی OBS، سرور، سهمیه و خروجی درگیر را بررسی کنید. شرح اختلال، زمان تقریبی، شناسه مرتبط و مدت مشکل مشاهده‌شده را آماده کنید. این اطلاعات برای بررسی فنی و تصمیم درباره درخواست لازم است؛ وجود اختلال به‌تنهایی به معنی تأیید بازپرداخت یا تمدید نیست."
                ],
                "links": [
                    {
                        "label": "راهنمای عیب‌یابی",
                        "href": "/guide/"
                    }
                ]
            },
            {
                "heading": "پرداخت ناموفق یا کسر وجه",
                "paragraphs": [
                    "ابتدا وضعیت سفارش را در تاریخچه حساب و نتیجه انتقال را در مسیر رسمی پرداخت خود بررسی کنید. در صورت اختلاف، قبل از پرداخت مجدد وضعیت را روشن کنید. شناسه سفارش، مبلغ، زمان تقریبی و شماره پیگیری تراکنش در صورت وجود را نگه دارید. از تماس مستقیم تأییدشده یا تیکت پرداخت در ربات متصل، در صورت دسترسی، پیگیری کنید. رمز کارت، کد پیامکی، اطلاعات کامل کارت یا کلید استریم را ارسال نکنید."
                ],
                "links": []
            },
            {
                "heading": "درخواست لغو اشتراک یا بازپرداخت",
                "paragraphs": [
                    "برای درخواست مربوط به اشتراک فعال، شناسه اشتراک یا سفارش، علت درخواست و تاریخ تقریبی را آماده کنید. در نسخه بررسی‌شده مسیر خودکار لغو اشتراک فعال و بازپرداخت عمومی تأیید نشده است. نتیجه درخواست به بررسی وضعیت حساب و سیاست مصوب و مقررات قابل‌اعمال وابسته است. از بیان مبلغ، مهلت یا نتیجه قطعی پیش از تصویب سیاست خودداری می‌شود."
                ],
                "links": []
            },
            {
                "heading": "از کجا پیگیری کنیم؟",
                "paragraphs": [
                    "تاریخچه تراکنش‌ها برای مشاهده وضعیت سفارش حساب است و به معنی ثبت درخواست بازپرداخت نیست. از تماس مستقیم تلگرام در صفحه تماس یا در صورت دسترسی، «ثبت تیکت» ربات متصل با موضوع سفارش و پرداخت استفاده کنید. در صورت حل‌نشدن مسئله، وضعیت مسیر شکایت را در صفحه مربوط بخوانید."
                ],
                "links": [
                    {
                        "label": "تماس و پشتیبانی",
                        "href": "/legal/contact/"
                    },
                    {
                        "label": "شرایط خرید و استفاده",
                        "href": "/legal/terms/"
                    },
                    {
                        "label": "ثبت و پیگیری شکایت",
                        "href": "/legal/complaints/"
                    }
                ]
            }
        ]
    },
    "complaints": {
        "heading": "ثبت و پیگیری شکایت",
        "title": "ثبت و پیگیری شکایت و اختلاف سرویس",
        "description": "نحوه آماده‌سازی گزارش شکایت درباره پخش، حساب یا اشتراک، مسیر ارتباط موجود، پیگیری و وضعیت فعلی ارجاع در Service Gaming.",
        "lead": "اگر مشکل فنی، اختلاف در وضعیت اشتراک یا تراکنش پس از بررسی اولیه حل نشده است، اطلاعات مرتبط را به‌صورت مشخص و بدون داده محرمانه آماده کنید.",
        "notice": "کانال عمومی ثبت شکایت، سامانه صدور شناسه شکایت، زمان پاسخ‌گویی و مرجع ارجاع رسمی هنوز برای انتشار تأیید نشده‌اند. این صفحه فرم ثبت شکایت نیست و ارسال یا مشاهده آن پرونده ایجاد نمی‌کند.",
        "sections": [
            {
                "heading": "1. مشخص کردن موضوع",
                "paragraphs": [
                    "نوع مسئله را تعیین کنید: اختلال پخش، مشکل حساب یا اشتراک، اختلاف در وضعیت سفارش یا درخواست لغو و بازپرداخت. شرح کوتاه رخداد، زمان تقریبی و نتیجه پیگیری قبلی را آماده کنید. در صورت ارتباط، شناسه اشتراک یا سفارش و شماره پیگیری پرداخت را یادداشت کنید."
                ],
                "links": []
            },
            {
                "heading": "2. ارسال امن از مسیر رسمی موجود",
                "paragraphs": [
                    "از تماس مستقیم تلگرام معرفی‌شده در صفحه تماس استفاده کنید یا اگر ربات متصل حساب گزینه «ثبت تیکت» را دارد، درخواست پشتیبانی را با موضوع مرتبط ثبت کنید. تیکت داخلی پشتیبانی شماره SG دارد؛ این شماره معادل شماره ثبت شکایت رسمی یا ارجاع بیرونی نیست. هیچ فرم عمومی شکایت رسمی تأیید نشده است.",
                    "از ارسال رمز، کد ورود، کلید استریم، لینک خصوصی Dock، اطلاعات کامل کارت یا اطلاعات اشخاص دیگر خودداری کنید. برای تصویر یا مدرک، بخش‌های غیرمرتبط و محرمانه را بپوشانید."
                ],
                "links": [
                    {
                        "label": "مسیر ارتباط و پشتیبانی",
                        "href": "/legal/contact/"
                    }
                ]
            },
            {
                "heading": "3. پیگیری وضعیت",
                "paragraphs": [
                    "زمان ارسال، متن گزارش و پاسخ دریافتی را نزد خود نگه دارید. اگر موضوع مالی است، وضعیت سفارش را در تاریخچه تراکنش‌های حساب بررسی کنید. شناسه سفارش فقط شناسه همان سفارش است؛ شماره شکایت مستقل محسوب نمی‌شود. صدور خودکار شناسه شکایت و امکان پیگیری پرونده در پنل تأیید نشده‌اند. اگر مخاطب رسمی پاسخی داده است، ادامه موضوع را از همان مسیر و با ارجاع به گزارش قبلی پیگیری کنید."
                ],
                "links": []
            },
            {
                "heading": "4. اگر موضوع حل نشد",
                "paragraphs": [
                    "نتیجه و مستندات پیگیری قبلی را حفظ کنید و درخواست بررسی مجدد را در صورت وجود کانال رسمی مطرح کنید. مرجع ارجاع داخلی یا رسمی، زمان رسیدگی و سازوکار شکایت خارج از سرویس هنوز احراز نشده‌اند. هیچ نشان، سامانه رسمی یا شماره ثبت شکایت تأییدنشده در این صفحه معرفی نمی‌شود. این توضیح محدودیتی برای حقوق قانونی قابل‌اعمال کاربران ایجاد نمی‌کند."
                ],
                "links": [
                    {
                        "label": "شرایط خرید و استفاده",
                        "href": "/legal/terms/"
                    },
                    {
                        "label": "لغو و بازگشت وجه",
                        "href": "/legal/refund/"
                    }
                ]
            }
        ]
    }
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
    recent_articles=[]
    try:
        with open_content(current_app.config["PUBLIC_CONTENT_DB"]) as db:
            recent_articles=db.execute("SELECT slug,title,description FROM articles WHERE state='published' ORDER BY published DESC,id DESC LIMIT 3").fetchall()
    except sqlite3.Error:
        current_app.logger.warning("Optional home article list unavailable")
    return page("home","سرویس پخش هم‌زمان استریم با OBS | Service Gaming",
                "با یک ورودی OBS مقصدهای پخش خود را تنظیم کنید و وضعیت ارسال، ظرفیت سرور و سهمیه اشتراک را در Service Gaming ببینید.",
                plans=plans,days=PERIOD//86400,platforms=PLATFORMS,recent_articles=recent_articles)

def install_site(app,connect):
    app.extensions['site_connect']=connect
    @app.get("/features/",strict_slashes=False)
    def site_features():
        other=canonical_host("/features/")
        if other:return other
        return page("features","امکانات پخش هم‌زمان، مدیریت مقصد و چت | Service Gaming",
                    "با امکانات ورودی OBS، انتخاب سرور، مدیریت مقصدهای پخش، وضعیت ارسال، سهمیه ترافیک، اشتراک و داک خواندنی چت آشنا شوید.",platforms=PLATFORMS)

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
        return page("guide","راهنمای راه‌اندازی OBS و اولین پخش هم‌زمان | Service Gaming",
                    "از انتخاب سرور و افزودن اولین مقصد تا تنظیم Server URL و Stream Key در OBS، آزمون اتصال و رفع مشکل پخش را مرحله‌به‌مرحله دنبال کنید.",obs_article=obs_article)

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
        copy=TRUST[kind]
        return page("trust",copy["title"]+" | Service Gaming",copy["description"],index=False,copy=copy)

    @app.get("/purchase/<plan>/")
    def site_order_review(plan):
        if plan not in PLANS:abort(404)
        other=canonical_host()
        if other:return other
        if g.admin:return redirect(url_for("home"),303)
        with connect() as db:
            plans,_=catalog(db)
            quote=None
            if g.user:
                row,limit=entitlement(db,g.user["id"])
                quote=plan_quote(row,limit,plans,plan)
        return page("purchase","مرور انتخاب اشتراک | Service Gaming","مرور مبلغ و شرایط اشتراک؛ پرداخت عمومی غیرفعال است.",index=False,plan=plans[plan],plan_key=plan,quote=quote,days=PERIOD//86400)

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
        return page("article",row["seo_title"]+" | Service Gaming",row["description"],index=not preview,row=row,stamp=stamp,updated=updated,preview=preview,schema=schema,media=media,origin=site_origin(),blocks=article_blocks(row['body'],headings=row['slug']=='obs-multistream'))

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

    @app.get("/sitemap.xml",strict_slashes=False)
    def site_sitemap():
        other=canonical_host("/sitemap.xml")
        if other:return other
        with content_db() as db:
            rows=db.execute("SELECT slug,updated FROM articles WHERE state='published' ORDER BY slug").fetchall()
        root=ET.Element("urlset",xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
        for path,modified in [("/",None),("/features/",None),("/guide/",None),("/plans/",None),("/blog/",None)]+[("/blog/"+r["slug"]+"/",dates(r["updated"])) for r in rows]:
            item=ET.SubElement(root,"url");ET.SubElement(item,"loc").text=site_origin()+path
            if modified:ET.SubElement(item,"lastmod").text=modified
        g.site_indexable=True
        return Response(ET.tostring(root,encoding="utf-8",xml_declaration=True),mimetype="application/xml")

    @app.get("/robots.txt",strict_slashes=False)
    def site_robots():
        other=canonical_host("/robots.txt")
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
