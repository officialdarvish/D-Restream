(() => {
  "use strict";
  const tg = window.Telegram?.WebApp;
  const byId = id => document.getElementById(id);
  const number = new Intl.NumberFormat("fa-IR-u-nu-latn", {maximumFractionDigits: 2});
  const date = new Intl.DateTimeFormat("fa-IR-u-nu-latn", {dateStyle:"medium", timeZone:"Asia/Tehran"});
  const bytes = n => Number.isFinite(n) ? number.format(n / 1e9) + " GB" : "داده نداریم";
  const orders = {"awaiting":"در انتظار رسید","pending":"در انتظار بررسی","approved":"تأییدشده","rejected":"ردشده","cancelled":"لغوشده"};
  const labels = {"bronze":"برنزی","silver":"نقره‌ای","gold":"طلایی","platinum":"پلاتینی"};
  const errors = {
    unavailable:"مینی‌اپ موقتاً در دسترس نیست.",
    account_not_linked:"ابتدا از بخش «اتصال تلگرام» در پنل، حساب مشتری خود را به ربات وصل کنید.",
    invalid_session:"برای بررسی دوباره، مینی‌اپ را ببندید و از ربات باز کنید.",
    invalid_request:"اتصال تلگرام قابل بررسی نیست."
  };
  function facts(id, rows) {
    const root = byId(id); root.replaceChildren();
    for (const [label, value] of rows) {
      const row = document.createElement("div");
      const term = document.createElement("dt"); term.textContent = label;
      const desc = document.createElement("dd"); desc.textContent = value;
      row.append(term, desc); root.append(row);
    }
  }
  function list(id, values, empty) {
    const root = byId(id); root.replaceChildren();
    for (const value of values.length ? values : [empty]) {
      const line = document.createElement("li"); line.textContent = value; root.append(line);
    }
  }
  async function load() {
    byId("mini-retry").hidden = true; byId("mini-overview").hidden = true;
    if (!tg?.initData) {
      byId("mini-status").textContent = "این صفحه فقط با بازکردن مینی‌اپ از ربات تلگرام به حساب وصل می‌شود.";
      return;
    }
    byId("mini-status").textContent = "در حال دریافت اطلاعات حساب…";
    try {
      const result = await fetch("/api/telegram/miniapp/overview", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({init_data:tg.initData}), credentials:"omit", cache:"no-store"
      });
      const value = await result.json();
      if (!result.ok) {
        byId("mini-status").textContent = errors[value.error] || errors.unavailable;
        byId("mini-retry").hidden = value.error === "invalid_session";
        return;
      }
      facts("mini-plan", [
        ["پلن فعال",value.subscription.plan || "بدون اشتراک فعال"],
        ["پایان اعتبار",value.subscription.expires ? date.format(value.subscription.expires * 1000) : "—"],
        ["مقصد فعال / مجاز",number.format(value.subscription.outputs_used) + " / " + number.format(value.subscription.outputs_limit)]
      ]);
      facts("mini-quota", [
        ["باقی‌ماندهٔ سهمیهٔ ورودی",bytes(value.quota.remaining)],
        ["کل سهمیهٔ ورودی",bytes(value.quota.total)],
        ["موجودی قدیمی ایران",bytes(value.legacy_iran_bytes)]
      ]);
      list("mini-grants",value.scoped.map(x => bytes(x.remaining) + " مانده از " + bytes(x.total) +
        " · " + (x.nodes.join("، ") || "بدون سرور در دسترس")), "بستهٔ اختصاصی با ماندهٔ مثبت ثبت نشده است.");
      list("mini-days",value.traffic.days.slice().reverse().map(x => x.day + " · ورودی " + bytes(x.ingress) +
        " · خروجی " + bytes(x.egress)), "دادهٔ ثبت‌شده‌ای نیست.");
      list("mini-orders",value.orders.map(x => {
        const name = x.kind === "plan" ? (labels[x.product] || "اشتراک") :
          (x.traffic_gb_snapshot ? number.format(x.traffic_gb_snapshot) + " GB حجم" : "بستهٔ حجم");
        return "#" + number.format(x.id) + " · " + name + " · " + number.format(x.amount) +
          " تومان · " + (orders[x.status] || "نامشخص");
      }), "سفارشی ثبت نشده است.");
      byId("mini-status").textContent = "اطلاعات از حساب سایت دریافت شد.";
      byId("mini-overview").hidden = false; byId("mini-retry").hidden = false;
      byId("mini-retry").textContent = "به‌روزرسانی";
    } catch (error) {
      byId("mini-status").textContent = "گرفتن اطلاعات ممکن نشد. اینترنت را بررسی و دوباره تلاش کنید.";
      byId("mini-retry").hidden = false;
    }
  }
  byId("mini-retry").addEventListener("click",load);
  tg?.ready(); load();
})();
