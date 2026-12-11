# Responsive audit corrections
Baseline f4e0a86 (PR #22 already merged); no CLI, VPS, DNS, roles or payment configuration changes.
- Authentication: remove obsolete active-tab overrides from portal.css; existing Signal components use shared light/primary tokens and 44px control target; reduced registration padding/gap and independent top-aligned art. No authentication/CSRF/rate-limit changes. Retained actual fields, plan parameter and existing login/register tests.
- Public: native disclosure plus tiny self-hosted Escape handler; no dialog. Existing purchase review route now renders anonymous, read-only catalog details with explicit login continuation and noindex. Existing logged-in quote and payment flow unchanged. Site sitemap, canonical and OBS article regression preserved.
- Panel: existing API now provides only current-account pending plan order, stored destination count, entitlement limit; same input-state helper for server-side initial render and polling. Action derives from current state, not its previous href. Unknown data distinct from offline/zero. Existing comparison table is intentionally horizontally scrollable with a labelled focusable region and clear indicator. Shared button/control targets use existing tokens. Admin preview only expands automatically with available media. Role access unchanged.
- Mini App: no re-show on refresh, preserve view/subview, scroll and focus; last successful timestamp and stale label on transient failure; erase account DOM on 401/403. No native Telegram auth changes or purchasing. Safe-area and footer tested with synthetic SDK.
- CI: old/new fixture measurements and screenshots, actual application regression and browser matrix; synthetic data, not a live account, OBS client or native Telegram. No staging. Complete global CSS deduplication and formal WCAG conformance are not claimed.

## پیگیری ممیزی — ۱۲ دسامبر ۲۰۲۶

- [x] ادغام اصلاحات قبلی در main (60e4e46) و موفقیت CI پس از ادغام: [48863202776](https://github.com/officialdarvish/D-Restream/actions/runs/48863202776).
- [x] پاک‌سازی قواعد خالی و یک رنگ متداخل در CSS؛ حذف قواعد غیرخالی دور از هم بدون تحلیل آبشار انجام نشد.
- [x] اصلاح حلقه تمرکز و مرز فیلد در فرم روشن ورود، کنتراست میان‌بر فعال پنل و فضای پیمایش برای تمرکز در نوار ثابت موبایل و مینی‌اپ.
- [x] افزودن آزمون رگرسیون برای رنگ حلقه تمرکز و فضای پیمایش؛ تغییر نسخه فایل‌های CSS برای جلوگیری از کش قدیمی.
- [ ] تأیید CI همین تغییرات و بررسی تصویری بعد از اجرا.
- [ ] ممیزی کامل دسترسی‌پذیری WCAG 2.2 AA شامل آزمون صفحه‌خوان، بزرگ‌نمایی، بازچینی، کنتراست همه حالت‌ها و فرایندهای کامل. آزمون‌های محدود خودکار معادل انطباق کامل نیستند.
- [ ] تحلیل کامل CSS باقی‌مانده با ثبت مالکیت هر کامپوننت و مقایسه تصویری تمام صفحات و حالت‌ها؛ حذف کور قواعد مجاز نیست.
- [ ] آزمون تلگرام واقعی با حساب آزمایشی متصل: ورود، پنج نما، بازگشت، تغییر اندازه/ناحیه امن، قطع شبکه، بازیابی، لغو دسترسی و عدم نمایش داده حساب دیگر. بدون ثبت سفارش یا پرداخت واقعی.
- [ ] آزمون OBS واقعی با حساب و کلید آزمایشی مجاز: ورودی، قطع و اتصال مجدد، وضعیت مقصد و سهمیه، بدون قطع پخش کاربران فعلی. هیچ کلید یا داده شخصی در گزارش ثبت نشود.
- [ ] تأیید نصب سرور اصلی و بررسی HTTP/HTTPS و صفحات زنده؛ این تغییر صرفاً سورس است و استقرار انجام نشده است.
