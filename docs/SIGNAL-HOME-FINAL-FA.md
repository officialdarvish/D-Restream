# Signal Edition — اجرای طرح نهایی صفحه اصلی

مبنا c1550e4 (ادغام PR #27 پس از CI موفق). طرح مرجع دسکتاپ و موبایل کاربر؛ تغییر در قالب SSR واقعی و CSS مشترک عمومی. پنل، مینی‌اپ، پرداخت، دامنه و سئو مسیری تغییر نکرده‌اند. طرح مسیر صرفاً نمونه اتصال است؛ وضعیت واقعی پخش یا همکاری رسمی نیست.

فونت عمومی Vazirmatn variable v33.003 از منبع https://github.com/rastikerdar/vazirmatn/tree/v33.003 ، با مجوز OFL محلی. یک preload و font-display: optional؛ مقایسه Lighthouse با baseline و مرورگر همسان. فونت پنل دست‌نخورده.

PNGها از بسته پیوست Service-Gaming-Official-Transparent-PNGs.zip استخراج شده‌اند. برای نمایش 2x در ابعاد کوچک، فقط حاشیه شفاف (در صورت وجود) و ابعاد با نمونه‌برداری نزدیک‌ترین پیکسل تغییر کرده‌اند؛ بدون بازطراحی، بک‌گراند یا تغییر رنگ پیکسل نمونه. نسبت تصویر با گردکردن یک پیکسل حفظ شده. اصل فایل‌ها در بسته کاربر محفوظ است. بررسی شفافیت و Git blob hash در تست. منابع اعلام‌شده در بسته:
- OBS: https://github.com/obsproject/obs-studio/blob/master/frontend/cmake/linux/icons/obs-logo-scalable.svg
- Aparat: https://www.aparat.com/logo
- Kick: https://static.kick.com/kick-logo.svg
- YouTube: https://brand.youtube/youtube-icon/
- Twitch: https://brand.twitch.com/
- TeleLive: https://telelivee.ir/icon/telelive-wordmark-en.png

CI دو بخش مستقل: Full regression و Signal home before-after. تصاویر مرورگر و Lighthouse محلی در artifact؛ امتیاز سایت زنده یا CWV میدانی نیست. نصب VPS خارج از درخواست. علت job publish قبلی باید با لاگ یا اطلاعات GitHub اثبات شود؛ در زمان بررسی لاگ 404 و steps خالی بود.

کارت پلن در صفحه مستقل پلن‌ها H2 و زیر بخش پلن‌ها در صفحه اصلی H3 است. آزمون مرورگر سلسله مراتب تیترها را بدون پرش بررسی می‌کند.
