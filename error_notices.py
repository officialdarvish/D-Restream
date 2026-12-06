"""Localized HTTP failures: preserve status codes, never expose exception details."""
from flask import g,request,current_app,jsonify,abort,redirect
from werkzeug.exceptions import HTTPException

MESSAGES={
    400:("اطلاعات واردشده معتبر نیست. فیلدها را بررسی کنید.","The submitted information is invalid. Check the fields and try again."),
    401:("نشست شما معتبر نیست یا پایان یافته است. دوباره وارد شوید.","Your session is invalid or expired. Sign in again."),
    403:("دسترسی مجاز نیست یا اعتبار فرم پایان یافته است. صفحه را تازه‌سازی کنید.","Access denied or the form expired. Refresh the page and try again."),
    404:("مورد درخواستی پیدا نشد یا دیگر در دسترس نیست.","The requested resource was not found or is no longer available."),
    405:("انجام این عملیات در این صفحه مجاز نیست.","This operation is not allowed for this page."),
    409:("وضعیت درخواست تغییر کرده است. صفحه را به‌روزرسانی و دوباره بررسی کنید.","The request conflicts with the current state. Refresh and check your selections."),
    413:("حجم درخواست بیش از حد مجاز است.","The request exceeds the permitted size."),
    415:("قالب اطلاعات ارسالی پشتیبانی نمی‌شود.","The submitted data format is not supported."),
    429:("تعداد درخواست‌ها زیاد است. کمی بعد دوباره تلاش کنید.","Too many requests. Try again shortly."),
    500:("خطای داخلی سرویس رخ داد. دوباره تلاش کنید؛ در صورت تداوم خطا، با پشتیبانی تماس بگیرید.","An internal service error occurred. Try again or contact support if it persists."),
    502:("ارتباط با سرویس مقصد برقرار نشد.","The upstream service could not be reached."),
    503:("سرویس موقتاً در دسترس نیست. کمی بعد دوباره تلاش کنید.","The service is temporarily unavailable. Try again shortly."),
    504:("زمان انتظار پاسخ سرویس پایان یافت.","The service response timed out."),
}
DETAILS={
    "dock_credentials":(400,"اطلاعات Client ID و Client Secret کامل نیست.","Both Client ID and Client Secret are required.","/audience"),
    "dock_token":(400,"دریافت توکن Kick ناموفق بود. کلیدهای همان برنامه را بررسی کنید.","Kick token request failed. Check the credentials of the same app.","/audience"),
    "dock_channel":(400,"دریافت اطلاعات کانال Kick ناموفق بود. آدرس عمومی کانال را بررسی کنید.","Kick channel lookup failed. Check the public channel URL.","/audience"),
    "dock_subscription_list":(400,"بررسی اشتراک‌های Webhook در Kick ناموفق بود.","Kick webhook subscription lookup failed.","/audience"),
    "dock_subscription_create":(400,"ثبت اشتراک چت Kick ناموفق بود. فعال بودن Webhooks و آدرس ثبت‌شده در برنامه را بررسی کنید.","Kick chat subscription failed. Check that webhooks are enabled and the URL is registered in the app.","/audience"),
    "dock_network":(400,"ارتباط مستر با API پلتفرم ناموفق بود؛ DNS، TLS یا دسترسی شبکه سرور را بررسی کنید.","Master could not reach the platform API; check server DNS, TLS and connectivity.","/audience"),
    "dock_blocked":(400,"API رسمی پلتفرم درخواست سرور را با HTTP 403 رد کرد. دسترسی برنامه و محدودیت‌های سمت پلتفرم را بررسی کنید.","The official platform API rejected the server request with HTTP 403. Check app permissions and provider restrictions.","/audience"),
    "dock_rate_limit":(400,"API پلتفرم درخواست‌ها را محدود کرده است؛ کمی بعد دوباره تلاش کنید.","The platform API is rate-limiting requests. Retry later.","/audience"),
    "dock_response":(400,"پاسخ API پلتفرم ساختار مورد انتظار را ندارد.","The platform API returned an unexpected response.","/audience"),
    "dock_link_invalid":(404,"لینک اختصاصی OBS نامعتبر یا لغو شده است. لینک جدید را از بخش چت و بینندگان دریافت کنید.","This private OBS link is invalid or revoked. Copy a new link from Chat & viewers.","/audience"),
    "node_name_invalid":(400,"نام معتبری با 1 تا 80 نویسه وارد کنید.","Enter a valid name of 1–80 characters.","/servers"),
    "node_name_duplicate":(409,"این نام سرور قبلاً استفاده شده است.","This server name is already in use.","/servers"),
    "audience_invalid":(400,"لینک معتبر کانال یا پخش زنده وارد کنید.","Enter a valid channel or live-stream URL.","/audience"),
    "audience_limit":(409,"ظرفیت کانال‌های پایش تکمیل است.","Monitoring channel limit reached.","/audience"),
    "dock_failed":(400,"تأیید اتصال ناموفق بود. اطلاعات API، آدرس کانال و تنظیمات Webhook را بررسی کنید.","Verification failed. Check API credentials, channel URL and webhook settings.","/audience"),
    "dock_busy":(429,"بررسی اتصال در حال انجام است. کمی بعد دوباره تلاش کنید.","Verification is busy. Try again shortly.","/audience"),
    "extension_invalid":(400,"تعداد روزها، کاربران انتخاب‌شده و نوع اشتراک را بررسی کنید.","Check the number of days, selected users and subscription tier.","/admin/subscriptions"),
    "extension_database":(500,"افزایش اعتبار ذخیره نشد. در صورت تداوم خطا با پشتیبانی تماس بگیرید.","The extension was not saved. Contact support if the error persists.","/admin/subscriptions"),
    "plan_order_unavailable":(409,"ثبت سفارش اشتراک ممکن نیست. تنظیمات پرداخت و سفارش‌های باز را بررسی کنید.","Subscription order unavailable. Check payment configuration and open orders.","/subscriptions"),
    "traffic_order_unavailable":(409,"ثبت سفارش بسته ترافیک ممکن نیست. ممکن است تعرفه تغییر کرده باشد؛ صفحه را تازه‌سازی و تنظیمات پرداخت و سفارش‌های باز را بررسی کنید.","Traffic order unavailable. Refresh to check package changes, payment configuration and open orders.","/traffic"),
    "bot_token_invalid":(400,"توکن ربات تلگرام تأیید نشد. توکن و اتصال را بررسی کنید.","The Telegram bot token could not be verified. Check the token and connection.","/admin/telegram"),
    "server_assigned":(409,"سرور دیگری به حساب شما اختصاص دارد. ابتدا پخش را متوقف و در اطلاعات ری‌استریم سرور قبلی را آزاد کنید.","A different server is assigned to your account. Stop streaming and release it from Restream information first.","/my-stream"),
    "assigned_unavailable":(409,"سرور اختصاص‌یافته در دسترس نیست یا شرایط پلن و حجم را ندارد. پخش را متوقف کنید و سرور را آزاد کنید.","Your assigned server is unavailable or does not meet your plan or traffic requirements. Stop streaming and release it.","/my-stream"),
    "node_unavailable":(409,"سرور انتخاب‌شده ظرفیت یا شرایط لازم را ندارد. وضعیت سرورها، حجم و اشتراک را بررسی کنید.","The selected server lacks capacity or is not eligible. Check server status, traffic and subscription.","/servers"),
    "quota_exhausted":(409,"حجم قابل استفاده در سرورهای مجاز تمام شده است. بسته حجمی یا تمدید اشتراک را بررسی کنید.","Eligible traffic is exhausted. Check traffic packages or renew your subscription.","/traffic"),
    "subscription_required":(403,"برای این عملیات اشتراک فعال لازم است.","An active subscription is required for this operation.","/subscriptions"),
    "traffic_package_invalid":(400,"حجم و قیمت معتبر وارد کنید. برای بسته فعال، حداقل یک سرور معتبر انتخاب کنید.","Enter a valid volume and price. An active package requires at least one eligible server.","/admin/traffic"),
    "traffic_package_conflict":(409,"این بسته در جای دیگری تغییر کرده یا دیگر وجود ندارد. صفحه را تازه‌سازی کنید و دوباره ویرایش کنید.","This package changed elsewhere or no longer exists. Refresh before editing again.","/admin/traffic"),
    "destination_limit":(409,"ظرفیت مقصدهای مجاز اشتراک شما تکمیل است. یک مقصد را حذف یا اشتراک را ارتقا دهید.","Your plan's destination limit has been reached. Remove a destination or upgrade your subscription.","/my-destinations"),
    "aparat_server":(400,"آدرس سرور آپارات معتبر نیست. آدرس RTMP را از داشبورد آپارات کپی کنید؛ نمونه: rtmp://rtmp.cdn.asset.aparat.com:443/event","Invalid Aparat server URL. Copy the RTMP address from Aparat; example: rtmp://rtmp.cdn.asset.aparat.com:443/event","/my-destinations"),
    "aparat_key":(400,"کلید استریم آپارات خالی یا دارای نویسه نامعتبر است. فقط Stream Key را کپی کنید، نه آدرس کامل سرور.","The Aparat stream key is empty or contains an unsupported character. Copy only the Stream Key, not the full server URL.","/my-destinations"),
    "destination_invalid":(400,"پلتفرم، آدرس سرور یا کلید استریم معتبر نیست. اطلاعات رسمی مقصد را بررسی کنید.","The platform, server URL or stream key is invalid. Check the official destination details.","/my-destinations"),
    "order_conflict":(409,"وضعیت سفارش تغییر کرده یا قبلاً بررسی شده است. فهرست تراکنش‌ها را تازه‌سازی کنید.","The order has changed or was already reviewed. Refresh the transaction list.","/transactions"),
}
def form_failure(status,code,location):
    """JSON notifications for enhanced forms; native navigation as fallback."""
    if request.accept_mimetypes.best=="application/json":
        abort(status,description=code)
    return redirect(location,303)

def install_errors(app):
    @app.errorhandler(HTTPException)
    def localized_error(error):
        status=error.code or 500
        lang=getattr(g,"lang",request.cookies.get("dr_lang","fa"))
        lang="en" if lang=="en" else "fa"
        fa,en=MESSAGES.get(status,MESSAGES[500] if status>=500 else MESSAGES[400])
        back="/" if getattr(g,"user",None) is not None else "/login"
        code="http_"+str(status)
        detail=DETAILS.get(error.description) if isinstance(error.description,str) else None
        if detail and detail[0]==status:
            _,fa,en,back=detail;code=error.description
        if back=="/my-destinations" and getattr(g,"admin",False):back="/manage/destinations"
        message=en if lang=="en" else fa
        response=error.get_response()
        if request.path.startswith(("/api/","/preview/")) or request.accept_mimetypes.best=="application/json":
            response.set_data(current_app.json.dumps(dict(error=code,message=message,status=status,action=back)))
            response.content_type="application/json"
        else:
            # Render without the account/database context processor, including on DB failures.
            response.set_data(current_app.jinja_env.get_template("error_notice.html").render(lang=lang,message=message,status=status,back=back))
            response.content_type="text/html; charset=utf-8"
        return response
