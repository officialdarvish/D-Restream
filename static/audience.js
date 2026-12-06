"use strict";
const fa=document.documentElement.lang==="fa",tr=(a,b)=>fa?a:b;
const cards=[...document.querySelectorAll("[data-audience]")],num=new Intl.NumberFormat("en-US");
const labels={live:tr("زنده","Live"),offline:tr("آفلاین","Offline"),waiting:tr("منتظر شروع","Waiting"),unconfigured:tr("نیازمند API","API required"),unavailable:tr("در دسترس نیست","Unavailable"),busy:tr("در حال دریافت","Loading"),auth_error:tr("اطلاعات API نامعتبر","Invalid API credentials"),rate_limit:tr("محدودیت API","Rate limited"),unsupported:tr("API آمار تأیید نشده","Viewer API unverified")};
let timer,busy=false;
async function refresh(){
 if(busy||document.hidden||!cards.length)return;
 busy=true;let total=0,known=0,cursor=0,retry=false;
 const updateTotal=()=>{
   document.getElementById("audience-total").textContent=known?num.format(total):"—";
   document.getElementById("audience-coverage").textContent=known+" / "+cards.length+" "+tr("کانال با آمار","channels reported");
 };
 async function run(){
   while(cursor<cards.length&&!document.hidden){
     const card=cards[cursor++];let d;
     try{const r=await fetch("/api/audience/"+card.dataset.audience,{cache:"no-store",signal:AbortSignal.timeout(16000)});if(!r.ok)throw Error();d=await r.json();}catch{d={state:"unavailable",viewers:null};}
     const status=card.querySelector("[data-state]");status.textContent=labels[d.state]||labels.unavailable;status.dataset.state=d.state;
     if(card.dataset.lastError&&card.dataset.lastError!==d.state)window.DRestreamRecovered?.("audience:"+card.dataset.audience+":"+card.dataset.lastError);
     if(["auth_error","rate_limit","unavailable"].includes(d.state)){card.dataset.lastError=d.state;window.DRestreamIncident?.("audience:"+card.dataset.audience+":"+d.state,labels[d.state]);}else delete card.dataset.lastError;
     const valid=Number.isSafeInteger(d.viewers)&&d.viewers>=0;
     card.querySelector("[data-viewers]").textContent=valid?num.format(d.viewers):"—";
     card.querySelector("[data-updated]").textContent=d.updated?tr("آخرین دریافت: ","Updated: ")+new Date(d.updated*1000).toLocaleTimeString(fa?"fa-IR-u-nu-latn":"en-GB"):"—";
     if(valid){total+=d.viewers;known++;}
     if(d.state==="busy")retry=true;
     updateTotal();
   }
 }
 try{updateTotal();await Promise.all([run(),run()]);}
 finally{busy=false;clearTimeout(timer);if(!document.hidden)timer=setTimeout(refresh,retry?10000:60000);}
}
for(const button of document.querySelectorAll("[data-chat]"))button.addEventListener("click",()=>{
 const target=button.closest(".audience-card").querySelector(".audience-chat");
 if(!target.hidden){target.hidden=true;target.replaceChildren();button.textContent=tr("نمایش چت","Show chat");button.setAttribute("aria-expanded","false");return;}
 const iframe=document.createElement("iframe");iframe.src=button.dataset.chat;iframe.title=tr("چت زنده پلتفرم","Platform live chat");iframe.referrerPolicy=button.hasAttribute("data-private-chat")?"no-referrer":"origin";iframe.loading="lazy";target.replaceChildren(iframe);target.hidden=false;button.textContent=tr("بستن چت","Close chat");button.setAttribute("aria-expanded","true");
});
document.addEventListener("visibilitychange",()=>{clearTimeout(timer);if(!document.hidden)refresh();});refresh();

for(const button of document.querySelectorAll("[data-copy-link]"))button.addEventListener("click",async()=>{
 const input=button.previousElementSibling?.querySelector("input");
 if(!input)return;
 try{await navigator.clipboard.writeText(input.value);button.textContent=tr("کپی شد","Copied");}catch{input.focus();input.select();window.DRestreamNotice?.(tr("کپی خودکار ممکن نیست؛ لینک را دستی کپی کنید.","Automatic copy failed; copy the link manually."),"clipboard");}
});
