(() => {
  "use strict";
  const tg=window.Telegram?.WebApp, el=id=>document.getElementById(id);
  const number=new Intl.NumberFormat("fa-IR-u-nu-latn",{maximumFractionDigits:2});
  const date=new Intl.DateTimeFormat("fa-IR-u-nu-latn",{dateStyle:"medium",timeStyle:"short",timeZone:"Asia/Tehran"});
  const bytes=n=>Number.isFinite(n)?number.format(n/1e9)+" GB":"داده موجود نیست";
  const when=n=>Number.isFinite(n)?date.format(n*1000):"داده موجود نیست";
  const money=n=>Number.isFinite(n)?number.format(n)+" تومان":"در دسترس نیست";
  const labels={bronze:"برنزی",silver:"نقره‌ای",gold:"طلایی",platinum:"پلاتینی"};
  const statuses={awaiting:"در انتظار رسید",pending:"در انتظار بررسی",approved:"تأییدشده",rejected:"ردشده",cancelled:"لغوشده"};
  const actions={buy:"اشتراک جدید",renew:"تمدید",upgrade:"ارتقا",downgrade:"تنزل در دوره فعال نامتاح",unavailable:"در دسترس نیست"};
  const topics={stream:"اتصال OBS و پخش",account:"حساب",subscription:"اشتراک و حجم",payment:"سفارش و پرداخت",other:"سایر موارد"};
  const errors={unavailable:"مینی‌اپ موقتاً در دسترس نیست؛ دوباره تلاش کنید.",account_not_linked:"حساب مشتری متصل نیست. از پنل، اتصال تلگرام را انجام دهید و از ربات دوباره باز کنید.",invalid_session:"اتصال نامعتبر یا منقضی است؛ مینی‌اپ را ببندید و از ربات باز کنید.",invalid_request:"درخواست اتصال معتبر نیست."};
  const text=(tag,value,cls)=>{const n=document.createElement(tag);n.textContent=value;if(cls)n.className=cls;return n;};
  function facts(id,rows){const root=el(id);root.replaceChildren();for(const [k,v] of rows){const row=document.createElement("div");const dd=text("dd",v);if(/^[-0-9., /]+(?: GB)?$/.test(v)){dd.textContent="";const isolated=text("bdi",v);isolated.dir="ltr";dd.append(isolated);}row.append(text("dt",k),dd);root.append(row);}}
  function list(id,rows,empty){const root=el(id);root.replaceChildren();for(const value of rows.length?rows:[empty])root.append(text("li",value));}
  function cards(id,rows,empty){const root=el(id);root.replaceChildren();if(!rows.length){root.append(text("p",empty,"mini-muted"));return;}for(const row of rows){const item=document.createElement("section");item.className="mini-item";item.append(text("h3",row.title));for(const line of row.lines)item.append(text("p",line,"mini-muted"));if(row.support){const a=text("a","پیگیری این سفارش","mini-order-support");a.href="https://t.me/itsme_Darvish";a.dataset.focusKey=String(row.id);item.append(a);}root.append(item);}}
  let current="home",subview="usage",generation=0,lastReceived=null,loading=false;
  function focusPanel(panel){const target=panel?.querySelector("h2");if(target){target.tabIndex=-1;target.focus({preventScroll:true});}}
  function volume(view,focus=false){subview=view;document.querySelectorAll("[data-volume-panel]").forEach(n=>n.hidden=n.dataset.volumePanel!==view);document.querySelectorAll("[data-volume]").forEach(n=>n.setAttribute("aria-pressed",String(n.dataset.volume===view)));if(focus)focusPanel(document.querySelector('[data-volume-panel="'+view+'"]'));}
  function show(view,focus=false){const panel=document.querySelector('[data-panel="'+view+'"]');if(!panel)return;current=view;document.querySelectorAll("[data-panel]").forEach(n=>n.hidden=n!==panel);document.querySelectorAll("[data-view]").forEach(n=>{if(n.dataset.view===view)n.setAttribute("aria-current","page");else n.removeAttribute("aria-current");});if(view==="home")tg?.BackButton?.hide();else tg?.BackButton?.show();window.scrollTo(0,0);if(focus)focusPanel(view==="usage"?panel.querySelector('[data-volume-panel="'+subview+'"]'):panel);}
  document.querySelectorAll("[data-volume]").forEach(b=>b.addEventListener("click",()=>volume(b.dataset.volume)));
  document.querySelectorAll("[data-view],[data-go]").forEach(b=>b.addEventListener("click",()=>show(b.dataset.view||b.dataset.go,Boolean(b.dataset.go))));
  tg?.BackButton?.onClick(()=>{if(current==="usage"&&subview==="packages"){volume("usage",true);window.scrollTo(0,0);}else show("home",true);});
  el("mini-close").addEventListener("click",()=>tg?.close());
  document.addEventListener("click",event=>{const anchor=event.target.closest?.('a[href="https://t.me/itsme_Darvish"]');if(anchor&&typeof tg?.openTelegramLink==="function"){event.preventDefault();tg.openTelegramLink(anchor.href);}});
  function populate(v){
    el("mini-balance").textContent=bytes(v.quota.remaining);
    el("mini-progress").value=v.quota.total?Math.min(100,Math.max(0,100*v.quota.used/v.quota.total)):0;
    el("mini-progress").hidden=true;
    const valid=Number.isFinite(v.quota.total)&&v.quota.total>0&&Number.isFinite(v.quota.remaining);
    const remaining=valid?Math.max(0,Math.min(100,100*v.quota.remaining/v.quota.total)):0;
    el("mini-gauge-value").setAttribute("stroke-dasharray",remaining+" 100");
    el("mini-gauge-total").textContent=valid?"از "+bytes(v.quota.total):"سهمیه فعال موجود نیست";
    el("mini-gauge").setAttribute("aria-label",valid?"مانده سهمیه: "+bytes(v.quota.remaining)+" از "+bytes(v.quota.total):"سهمیه فعال موجود نیست");
    if(!valid)el("mini-balance").textContent="—";
    const today=v.traffic.days.find(d=>d.day===v.traffic.today);
    facts("mini-today",[["ورودی",bytes(today?.ingress)],["خروجی",bytes(today?.egress)]]);
    facts("mini-plan",[["پلن فعال",labels[v.subscription.plan]||v.subscription.plan||"بدون اشتراک فعال"],["پایان اعتبار",when(v.subscription.expires)],["مقصد روشن / مجاز",number.format(v.subscription.outputs_used)+" / "+number.format(v.subscription.outputs_limit)]]);
    facts("mini-quota",[["مانده سهمیه ورودی",bytes(v.quota.remaining)],["حجم مصرف‌شده سهمیه پایه",bytes(v.quota.used)],["کل سهمیه ورودی",bytes(v.quota.total)],["حجم قدیمی ایران",bytes(v.legacy_iran_bytes)]]);
    list("mini-grants",v.scoped.map(x=>bytes(x.remaining)+" مانده از "+bytes(x.total)+" · "+(x.nodes.join("، ")||"بدون سرور در دسترس")),"بسته اختصاصی با مانده مثبت ثبت نشده است.");
    cards("mini-plans",v.plans.map(p=>({title:p.name,lines:[number.format(p.outputs)+" مقصد · "+number.format(p.ingress_gb)+" GB سهمیه پایه","تعرفه وب: "+money(p.web_price),"محاسبه برای همین حساب: "+(actions[p.action]||"نامشخص")+" · "+money(p.amount),p.action==="upgrade"?"حفظ اعتبار باقی‌مانده + "+number.format(p.gift)+" روز هدیه پس از تأیید":number.format(p.days)+" روز دوره پایه","خرید تلگرامی غیرفعال"]})),"پلنی برای نمایش موجود نیست.");
    cards("mini-packages",v.packages.map(p=>({title:number.format(p.gb)+" GB",lines:["تعرفه وب: "+money(p.web_price),"سرورها: "+(p.nodes.join("، ")||"داده موجود نیست"),p.ready?"سرور واجد شرایط گزارش شده":"فعلاً سرور واجد شرایط گزارش نشده","خرید تلگرامی غیرفعال"]})),"بسته‌ای برای نمایش موجود نیست.");
    const tr=v.traffic;
    el("mini-period").textContent=tr.days[0]?.day+" تا "+tr.selected+" · ساعت تهران · زمان دریافت: "+when(tr.updated);
    facts("mini-traffic-summary",[["ورودی ثبت‌شده",bytes(tr.lifetime.ingress)],["خروجی ثبت‌شده",bytes(tr.lifetime.egress)],["آخرین نمونه ورودی",when(tr.last_ingress_sample)],["آخرین روز خروجی ثبت‌شده",tr.last_egress_day||"داده موجود نیست"]]);
    const days=el("mini-days");days.replaceChildren();const peak=Math.max(1,...tr.days.flatMap(d=>[d.ingress||0,d.egress||0]));
    for(const d of tr.days.slice().reverse()){const row=document.createElement("div");row.className="mini-day";row.append(text("strong",d.day));for(const [key,label] of [["ingress","ورودی"],["egress","خروجی"]]){const line=document.createElement("div");line.className="mini-day-line";line.append(text("span",label),text("bdi",bytes(d[key])));if(Number.isFinite(d[key])){const bar=document.createElement("progress");bar.max=peak;bar.value=d[key];bar.setAttribute("aria-label",label+" "+d.day);line.append(bar);}row.append(line);}days.append(row);}
    cards("mini-orders",v.orders.map(o=>({id:o.id,title:"#"+number.format(o.id)+" · "+(o.kind==="plan"?(labels[o.product]||"اشتراک"):(o.traffic_gb_snapshot?number.format(o.traffic_gb_snapshot)+" GB":"بسته حجم")),lines:[money(o.amount)+" · "+(statuses[o.status]||"وضعیت نامشخص"),"زمان ثبت: "+when(o.created),"رسید: "+(o.receipt_received?"ثبت شده؛ تأیید جداگانه است":"ثبت نشده"),...(o.nodes.length?["سرورها: "+o.nodes.join("، ")]:[]),...(o.upgrade_from?["ارتقا از "+(labels[o.upgrade_from]||"پلن قبلی")]:[])],support:true})),"سفارشی ثبت نشده است.");
    cards("mini-tickets",v.tickets.map(t=>({title:"SG-"+String(t.id).padStart(6,"0")+" · "+(t.status==="open"?"باز":"بسته"),lines:[topics[t.topic]||topics.other,when(t.created),number.format(t.replies)+" پاسخ · متن و پاسخ در ربات"]})),"تیکتی ثبت نشده است.");
  }
  function clearAccount(){
    lastReceived=null;el("mini-overview").hidden=true;tg?.BackButton?.hide();
    for(const id of ["mini-today","mini-plan","mini-quota","mini-grants","mini-plans","mini-packages","mini-traffic-summary","mini-days","mini-orders","mini-tickets","mini-period","mini-gauge-total"])el(id).replaceChildren();
    el("mini-balance").textContent="—";el("mini-progress").value=0;el("mini-gauge-value").setAttribute("stroke-dasharray","0 100");el("mini-gauge").setAttribute("aria-label","مانده سهمیه ورودی");
  }
  function status(message,stale=false){el("mini-status").textContent=message;el("mini-status-row").dataset.stale=String(stale);el("mini-last-received").textContent=lastReceived===null?"":"آخرین دریافت: "+when(lastReceived);}
  function fail(message){status((lastReceived!==null?"به‌روز نیست؛ ":"")+message,lastReceived!==null);el("mini-retry").hidden=false;el("mini-retry").textContent="تلاش دوباره";}
  async function load(){
    if(loading)return;
    const seq=++generation;
    if(!tg?.initData){clearAccount();status("مینی‌اپ را از چت خصوصی ربات باز کنید.");el("mini-retry").hidden=true;return;}
    loading=true;el("mini-retry").setAttribute("aria-disabled","true");
    const initial=lastReceived===null;
    el("mini-retry").hidden=initial;
    status(initial?"در حال دریافت اطلاعات حساب…":el("mini-status-row").dataset.stale==="true"?"به‌روز نیست؛ در حال تلاش دوباره…":"در حال به‌روزرسانی…",!initial&&el("mini-status-row").dataset.stale==="true");
    const controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),12000);
    try{
      const response=await fetch("/api/telegram/miniapp/overview",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({init_data:tg.initData}),credentials:"omit",cache:"no-store",signal:controller.signal});
      if(seq!==generation)return;
      // Do not retain account information after authorization is revoked,
      // including a non-JSON 401/403 response.
      if(response.status===401||response.status===403){clearAccount();status(response.status===401?errors.invalid_session:errors.account_not_linked);el("mini-retry").hidden=true;return;}
      const v=await response.json();if(seq!==generation)return;
      if(!response.ok){fail(errors[v.error]||errors.unavailable);return;}
      const y=window.scrollY,active=document.activeElement,key=active?.dataset.focusKey;
      populate(v);lastReceived=Date.now()/1000;
      el("mini-overview").hidden=false;el("mini-retry").hidden=false;el("mini-retry").textContent="به‌روزرسانی";
      status("اطلاعات حساب دریافت شد؛ فقط مشاهده.");
      if(initial){show(current);volume(subview);}
      else{
        if(active&&!active.isConnected){
          const replacement=key&&[...document.querySelectorAll("[data-focus-key]")].find(n=>n.dataset.focusKey===key);
          if(replacement)replacement.focus({preventScroll:true});else focusPanel(document.querySelector('[data-panel="'+current+'"]'));
        }
        window.scrollTo(0,y);
      }
    }catch(error){if(seq===generation)fail("گرفتن اطلاعات ممکن نشد. اینترنت را بررسی و دوباره تلاش کنید.");}
    finally{clearTimeout(timeout);if(seq===generation){loading=false;el("mini-retry").removeAttribute("aria-disabled");}}
  }
  function safeInsets(){const content=tg?.contentSafeAreaInset;const safe=tg?.safeAreaInset;document.documentElement.style.setProperty("--tg-bottom",Math.max(0,Number(content?.bottom)||0,Number(safe?.bottom)||0)+"px");}
  safeInsets();tg?.onEvent?.("safeAreaChanged",safeInsets);tg?.onEvent?.("contentSafeAreaChanged",safeInsets);
  el("mini-retry").addEventListener("click",load);tg?.ready();load();
})();
