# راهنمای ثبت Service Gaming در گوگل سرچ کنسول

دامنه: servicegaming.ir — از ویژگی Domain با تأیید DNS TXT استفاده کنید. رکورد تأیید مالکیت را نگه دارید.

## ثبت نقشه سایت
- در گزارش Sitemaps نشانی کامل https://servicegaming.ir/sitemap.xml را ثبت کنید.
- پاسخ مورد انتظار: HTTP 200، application/xml، فهرست URLهای HTTPS بدون www.
- robots.txt باید به همان نشانی اشاره کند: https://servicegaming.ir/robots.txt
- نقشه سایت پویاست: پنج صفحه اصلی و مقالات منتشرشده؛ تاریخ آخرین تغییر مقاله از داده واقعی خوانده می‌شود. پیش‌نویس‌ها، نامک‌های قدیمی، مسیرهای خصوصی، خرید و صفحات حقوقی فعلاً noindex در آن نیستند.
- در صورت Couldn't fetch، پاسخ زنده سرور، DNS، TLS، ریدایرکت‌ها و محدودیت‌های دسترسی Googlebot را بررسی کنید؛ اعتبارسنجی محلی جایگزین بررسی سرور زنده نیست.

## درخواست ایندکس
در URL Inspection هر نشانی را جداگانه بررسی کنید؛ Test live URL و سپس Request indexing را بزنید:
1. https://servicegaming.ir/
2. https://servicegaming.ir/features/
3. https://servicegaming.ir/guide/
4. https://servicegaming.ir/plans/
5. https://servicegaming.ir/blog/
6. https://servicegaming.ir/blog/obs-multistream/ (فقط اگر مقاله در سرور منتشر شده و پاسخ 200 می‌دهد).

ثبت نقشه یا درخواست ایندکس تضمین ایندکس نیست. از ثبت مسیرهای خصوصی و صفحات noindex خودداری کنید. پس از انتشار مقالات، نقشه سایت به‌طور خودکار به‌روز می‌شود.

## بررسی فنی
آزمون test_sitemap_search_console_contract سازگاری نقشه و robots، URLهای canonical، پاسخ صفحات و ریدایرکت GET/HEAD مسیرهای جایگزین را بررسی می‌کند. آزمون‌های قبلی چرخه انتشار/تغییر نامک مقاله نیز حفظ شده‌اند. بررسی زنده و ثبت درخواست‌ها در حساب Search Console جداگانه انجام می‌شود.
