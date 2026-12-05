"use strict";
(() => {
 const fa=document.documentElement.lang==="fa",tr=(a,b)=>fa?a:b;
 let stack;
 const active=new Map();
 function glyph(kind){
   const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");
   svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("fill","none");svg.setAttribute("stroke","currentColor");svg.setAttribute("stroke-width","1.8");svg.setAttribute("stroke-linecap","round");svg.setAttribute("aria-hidden","true");svg.setAttribute("focusable","false");
   const path=document.createElementNS(ns,"path");
   path.setAttribute("d",kind==="close"?"M6 6l12 12M18 6 6 18":"M12 8v5m0 3h.01");
   if(kind!=="close"){const circle=document.createElementNS(ns,"circle");circle.setAttribute("cx","12");circle.setAttribute("cy","12");circle.setAttribute("r","9");svg.append(circle);}
   svg.append(path);return svg;
 }
 function show(message,key="error",action=null){
   if(typeof message!=="string"||!message.trim()||active.has(key))return;
   if(!stack){stack=document.createElement("div");stack.className="dr-notice-stack";stack.setAttribute("aria-label",tr("اعلان‌ها","Notifications"));document.body.append(stack);}
   if(active.size>=4){const first=active.keys().next().value;active.get(first).remove();active.delete(first);}
   const box=document.createElement("div");box.className="dr-notice dr-notice-error";box.setAttribute("role","alert");
   const icon=document.createElement("span");icon.className="dr-notice-icon";icon.setAttribute("aria-hidden","true");icon.append(glyph("error"));
   const title=document.createElement("strong");title.className="dr-notice-title";title.textContent=tr("خطا در انجام عملیات","Unable to complete operation");
   const body=document.createElement("div");body.className="dr-notice-text";
   const p=document.createElement("p");p.textContent=message;body.append(p);
   if(typeof action==="string"&&/^\/(?:servers|my-stream|my-destinations|manage\/destinations|subscriptions|traffic|admin\/traffic|transactions|login)?$/.test(action)&&action!==location.pathname){
     const a=document.createElement("a");a.className="dr-notice-action";a.href=action;a.textContent=tr("رفتن به بخش مربوطه","Open relevant page");body.append(a);
   }
   const close=document.createElement("button");close.type="button";close.className="dr-notice-close";close.append(glyph("close"));close.setAttribute("aria-label",tr("بستن اعلان","Dismiss notification"));
   close.addEventListener("click",()=>{box.remove();active.delete(key)});
   box.append(icon,title,close,body);stack.append(box);active.set(key,box);
 }
 window.DRestreamNotice=show;
 const quotaCards=[...document.querySelectorAll("[data-plan-quota]")];
 const fmt=new Intl.NumberFormat(fa?"fa-IR-u-nu-latn":"en-US",{minimumFractionDigits:3,maximumFractionDigits:3});
 let warned=false;
 function updateQuota(q){
   if(!q||!Number.isSafeInteger(q.total)||!Number.isSafeInteger(q.used)||!Number.isSafeInteger(q.remaining)||q.total<0||q.used<0||q.remaining<0)return;
   for(const card of quotaCards){
     card.querySelector("[data-quota-remaining]").textContent=fmt.format(q.remaining/1e9);
     card.querySelector("[data-quota-used]").textContent=fmt.format(q.used/1e9);
     card.querySelector("[data-quota-percent]").textContent=new Intl.NumberFormat(fa?"fa-IR-u-nu-latn":"en-US",{minimumFractionDigits:1,maximumFractionDigits:1}).format(q.total?Math.min(100,q.used*100/q.total):0);
     card.querySelector("[data-quota-total]").textContent=new Intl.NumberFormat(fa?"fa-IR-u-nu-latn":"en-US",{maximumFractionDigits:0}).format(q.total/1e9);
     const progress=card.querySelector("[data-quota-progress]");progress.max=Math.max(1,q.total);progress.value=Math.min(q.total,q.used);
     card.dataset.exhausted=String(Number(q.total>0&&!q.remaining));
     card.querySelector("[data-quota-warning]").hidden=!(q.total>0&&!q.remaining);
   }
   if(q.total>0&&!q.remaining&&!warned){
      warned=true;show(tr("سهمیه پایه اشتراک به پایان رسیده است. حجم خریداری‌شده مجاز را بررسی کنید یا بسته جدیدی بخرید.","Your base subscription quota is exhausted. Check eligible purchased traffic or buy a package."),"quota_exhausted","/traffic");
   }else if(q.remaining>0)warned=false;
 }
 window.DRestreamQuota=updateQuota;
 if(quotaCards.some(c=>c.dataset.exhausted==="1")){
   warned=true;show(tr("سهمیه پایه اشتراک به پایان رسیده است. حجم خریداری‌شده مجاز را بررسی کنید یا بسته جدیدی بخرید.","Your base subscription quota is exhausted. Check eligible purchased traffic or buy a package."),"quota_exhausted","/traffic");
 }
 // Other pages use their existing status poll; use a lightweight account
 // refresh on the stream, profile and subscription pages only.
 if(quotaCards.length&&["my_stream","profile","subscriptions"].includes(document.body.dataset.page)){
   async function refreshQuota(){
     try{if(!document.hidden){const r=await fetch("/api/my-stream/outputs",{cache:"no-store",signal:AbortSignal.timeout(6000)});if(r.ok)updateQuota((await r.json()).quota);}}catch{}
     setTimeout(refreshQuota,10000);
   }
   setTimeout(refreshQuota,10000);
 }

 // Preserve existing inline alerts and add a single toast for each failure.
 for(const item of document.querySelectorAll('.notice.bad,.notice.error,.auth-alert-error,.auth-alert.error,.auth-alert.bad,.auth-error,[role="alert"]')){
   if(item.closest("template,.dr-notice-stack")||!item.textContent.trim())continue;
   show(item.textContent.trim(),"inline:"+item.textContent.trim());
 }
 // Only redirect-on-success operations are enhanced. Direct HTML/token/receipt
 // responses keep native navigation. Server errors still have a localized page.
 document.addEventListener("submit",async e=>{
   const form=e.target;if(e.defaultPrevented||!(form instanceof HTMLFormElement)||form.method.toLowerCase()!=="post"||form.target||!document.body.classList.contains("panel-ui"))return;
   const url=new URL(form.action,location.href);
   if(url.origin!==location.origin||!/^\/(?:my-stream(?:\/.*)?|destinations(?:\/\d+\/(?:edit|enable|disable|delete))?|servers\/preference|admin\/traffic|card\/order|card\/\d+\/cancel|admin\/card\/\d+\/(?:approve|reject))$/.test(url.pathname))return;
   if(form.dataset.noticeBusy==="1"){e.preventDefault();return;}
   const submitter=e.submitter;
   let data;
   try{data=new FormData(form,submitter)}catch{return;}
   e.preventDefault();form.dataset.noticeBusy="1";
   if(submitter)submitter.disabled=true;
   try{
     const response=await fetch(url.href,{method:"POST",body:data,headers:{Accept:"application/json"},cache:"no-store"});
     if(response.redirected){location.assign(response.url);return;}
     if(!response.ok){
       const result=await response.json().catch(()=>({}));
       show(result.message||tr("درخواست انجام نشد. صفحه را تازه‌سازی کنید.","Request failed. Refresh the page."),result.error||"request:"+response.status,result.action);
       if(result.error==="aparat_server"||result.error==="aparat_key"){form.elements.namedItem(result.error==="aparat_server"?"server":"key")?.focus();}
       return;
     }
     location.assign(location.href);
   }catch{show(tr("پاسخ سرور دریافت نشد. پیش از تلاش دوباره وضعیت عملیات را بررسی کنید.","No server response. Check whether the operation completed before retrying."),"network");}
   finally{delete form.dataset.noticeBusy;if(submitter)submitter.disabled=false;}
 });
})();
