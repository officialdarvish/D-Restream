"use strict";
(() => {
 const fa=document.documentElement.lang==="fa",tr=(a,b)=>fa?a:b;
 let stack;
 const active=new Map(),incidents=new Set();
 function glyph(kind){
   const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");
   svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("fill","none");svg.setAttribute("stroke","currentColor");svg.setAttribute("stroke-width","1.8");svg.setAttribute("stroke-linecap","round");svg.setAttribute("aria-hidden","true");svg.setAttribute("focusable","false");
   const path=document.createElementNS(ns,"path");
   path.setAttribute("d",kind==="close"?"M6 6l12 12M18 6 6 18":"M12 8v5m0 3h.01");
   if(kind!=="close"){const circle=document.createElementNS(ns,"circle");circle.setAttribute("cx","12");circle.setAttribute("cy","12");circle.setAttribute("r","9");svg.append(circle);}
   svg.append(path);return svg;
 }
 function show(message,key="error",action=null){
   if(typeof message!=="string"||!message.trim())return false;
   if(active.has(key))return true;
   if(!stack){stack=document.createElement("div");stack.className="dr-notice-stack";stack.setAttribute("aria-label",tr("اعلان‌ها","Notifications"));document.body.append(stack);}
   if(active.size>=4){const first=active.keys().next().value;active.get(first).remove();active.delete(first);}
   const box=document.createElement("div");box.className="dr-notice dr-notice-error";box.setAttribute("role","alert");
   const icon=document.createElement("span");icon.className="dr-notice-icon";icon.setAttribute("aria-hidden","true");icon.append(glyph("error"));
   const title=document.createElement("strong");title.className="dr-notice-title";title.textContent=tr("خطا در انجام عملیات","Unable to complete operation");
   const body=document.createElement("div");body.className="dr-notice-text";
   const p=document.createElement("p");p.textContent=message;body.append(p);
   if(typeof action==="string"&&/^\/(?:servers|my-stream|my-destinations|manage\/destinations|subscriptions|traffic|admin\/traffic|admin\/telegram|admin\/subscriptions|admin\/billing|transactions|login|register|platform-chat|telegram|profile)?$/.test(action)&&action!==location.pathname){
     const a=document.createElement("a");a.className="dr-notice-action";a.href=action;a.textContent=tr("رفتن به بخش مربوطه","Open relevant page");body.append(a);
   }
   const close=document.createElement("button");close.type="button";close.className="dr-notice-close";close.append(glyph("close"));close.setAttribute("aria-label",tr("بستن اعلان","Dismiss notification"));
   close.addEventListener("click",()=>{box.remove();active.delete(key)});
   box.append(icon,title,close,body);stack.append(box);active.set(key,box);return true;
 }
 window.DRestreamNotice=show;
 // One alert per uninterrupted failure episode, even if dismissed.
 window.DRestreamIncident=(key,message,action=null)=>{
   if(incidents.has(key))return;
   incidents.add(key);show(message,key,action);
 };
 window.DRestreamRecovered=key=>{incidents.delete(key);active.get(key)?.remove();active.delete(key);};
 const incident=window.DRestreamIncident,recovered=window.DRestreamRecovered;
 // Only first-party runtime failures; never display exception text or secrets.
 window.addEventListener("error",event=>{
   if(event.target!==window||!event.filename)return;
   try{const source=new URL(event.filename,location.href);if(source.origin===location.origin&&source.pathname.startsWith("/static/")&&!source.pathname.includes("hls.min.js"))incident("runtime",tr("بخشی از رابط کاربری دچار خطا شد. صفحه را تازه‌سازی کنید.","A part of the interface failed. Refresh the page."));}catch{}
 });
 window.addEventListener("offline",()=>incident("offline",tr("اتصال اینترنت قطع شده است. اتصال خود را بررسی کنید.","Internet connection lost. Check your connection.")));
 window.addEventListener("online",()=>recovered("offline"));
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
     const warning=card.querySelector("[data-quota-warning]");warning.hidden=!(q.total>0&&!q.remaining);warning.dataset.noticeEnhanced="1";
   }
   if(q.total>0&&!q.remaining&&!warned){
      warned=true;show(tr("سهمیه پایه اشتراک به پایان رسیده است. حجم خریداری‌شده مجاز را بررسی کنید یا بسته جدیدی بخرید.","Your base subscription quota is exhausted. Check eligible purchased traffic or buy a package."),"quota_exhausted","/traffic");
   }else if(q.remaining>0){warned=false;recovered("quota_exhausted");}
 }
 window.DRestreamQuota=updateQuota;
 for(const card of quotaCards)card.querySelector("[data-quota-warning]").dataset.noticeEnhanced="1";
 if(quotaCards.some(c=>c.dataset.exhausted==="1")){
   warned=true;show(tr("سهمیه پایه اشتراک به پایان رسیده است. حجم خریداری‌شده مجاز را بررسی کنید یا بسته جدیدی بخرید.","Your base subscription quota is exhausted. Check eligible purchased traffic or buy a package."),"quota_exhausted","/traffic");
 }
 // Other pages use their existing status poll; use a lightweight account
 // refresh on the stream, profile and subscription pages only.
 if(quotaCards.length&&["my_stream","profile","subscriptions"].includes(document.body.dataset.page)){
   async function refreshQuota(signal){
     try{const data=await window.DRestreamPoll.json("/api/my-stream/outputs",6000,signal);updateQuota(data.quota);recovered("quota_refresh");}catch(error){if(!document.hidden)incident("quota_refresh",window.DRestreamPoll.message(error,true));throw error;}
   }
   window.DRestreamPoll.loop(refreshQuota,10000);
 }

 // Upgrade only actual failure banners; retain native HTML fallback without JS.
 function enhance(root){
   const selector='.notice.bad,.notice.error,.auth-alert-error,.auth-alert.error,.auth-alert.bad,.auth-error,[data-error-notice]';
   const items=[...(root instanceof Element&&root.matches(selector)?[root]:[]),...root.querySelectorAll(selector)];
   for(const item of items){
     if(item.closest("template,.dr-notice-stack")||item.dataset.noticeEnhanced||!item.textContent.trim())continue;
     if(show(item.textContent.trim(),"inline:"+item.textContent.trim())){item.dataset.noticeEnhanced="1";item.removeAttribute("role");}
   }
   const forms=[...(root instanceof HTMLFormElement?[root]:[]),...root.querySelectorAll("form")];
   for(const form of forms){
     if(form.noValidate||form.target||managed.has(form))continue;
     managed.add(form);form.noValidate=true;
   }
 }
 // Validate at submission only, not during the auth form's live checks.
 // Native constraints and the no-JavaScript fallback remain intact.
 let fieldErrorId=0;
 function inlineFieldError(field,message){let error=field._drError;if(!error){error=document.createElement("small");error.id="dr-field-error-"+(++fieldErrorId);error.className="dr-field-error";error.setAttribute("role","alert");(field.closest("label,.auth-field")||field).after(error);field._drError=error;field.addEventListener("input",()=>{if(field.validity.valid){error.hidden=true;field.removeAttribute("aria-invalid");field.setAttribute("aria-describedby",(field.getAttribute("aria-describedby")||"").split(/\s+/).filter(x=>x&&x!==error.id).join(" "));}});}error.hidden=false;error.textContent=message;field.setAttribute("aria-invalid","true");field.setAttribute("aria-describedby",[...new Set((field.getAttribute("aria-describedby")||"").split(/\s+/).filter(Boolean).concat(error.id))].join(" "));}
 const managed=new WeakSet();
 document.addEventListener("submit",e=>{
   const form=e.target;if(!(form instanceof HTMLFormElement)||!managed.has(form)||e.submitter?.formNoValidate||form.checkValidity())return;
   e.preventDefault();e.stopImmediatePropagation();
   const field=Array.from(form.elements).find(el=>el.willValidate&&!el.validity.valid);
   const v=field?.validity;
   const label=field?.getAttribute("aria-label")||Array.from(field?.labels?.[0]?.childNodes||[]).filter(n=>n.nodeType===Node.TEXT_NODE).map(n=>n.textContent).join(" ").trim();
   const message=v?.valueMissing?tr("این فیلد الزامی است.","This field is required."):v?.typeMismatch?tr("قالب اطلاعات واردشده معتبر نیست.","The entered format is invalid."):v?.rangeUnderflow||v?.rangeOverflow?tr("مقدار واردشده خارج از محدوده مجاز است.","The value is outside the permitted range."):v?.tooShort||v?.tooLong?tr("طول مقدار واردشده معتبر نیست.","The entered length is invalid."):tr("مقدار واردشده را بررسی کنید.","Check the entered value.");
   active.get("validation")?.remove();active.delete("validation");
   show((label?label+": ":"")+message,"validation");
   if(field){inlineFieldError(field,message);field.focus();}
 },true);
 enhance(document);
 new MutationObserver(records=>{for(const r of records)for(const n of r.addedNodes)if(n instanceof Element&&!n.closest(".dr-notice-stack"))enhance(n);}).observe(document.body,{childList:true,subtree:true});
 // Enhance only known redirect-on-success forms; native navigation is preserved
 // for enrollment codes, Telegram link generation and auth pages.
 document.addEventListener("submit",async e=>{
   const form=e.target;if(e.defaultPrevented||!(form instanceof HTMLFormElement)||form.method.toLowerCase()!=="post"||form.target||!document.body.classList.contains("panel-ui"))return;
   const url=new URL(form.action,location.href);
   if(url.origin!==location.origin||!/^\/(?:my-stream(?:\/.*)?|destinations(?:\/\d+\/(?:edit|enable|disable|delete))?|servers\/preference|admin\/nodes\/\d+\/[a-z_]+|admin\/traffic|admin\/subscriptions|admin\/telegram|admin\/prices|platform-chat\/(?:add|\d+\/(?:remove|rotate))|telegram\/unlink|logout|card\/order|card\/\d+\/cancel|admin\/card\/\d+\/(?:approve|reject))$/.test(url.pathname))return;
   if(form.dataset.noticeBusy==="1"){e.preventDefault();return;}
   const submitter=e.submitter;
   let data;
   try{data=new FormData(form,submitter)}catch{return;}
   e.preventDefault();form.dataset.noticeBusy="1";form.setAttribute("aria-busy","true");
   const controls=Array.from(form.querySelectorAll('button:not([type]),button[type="submit"],input[type="submit"]')).filter(c=>!c.disabled);
   for(const c of controls)c.disabled=true;
   form.querySelector(".dr-form-conflict")?.remove();
   try{
     const response=await fetch(url.href,{method:"POST",body:data,headers:{Accept:"application/json"},cache:"no-store"});
     if(response.redirected){location.assign(response.url);return;}
     if(!response.ok){
       const result=await response.json().catch(()=>({}));
       show(result.message||tr("درخواست انجام نشد. صفحه را تازه‌سازی کنید.","Request failed. Refresh the page.")+" ("+response.status+")",result.error||"request:"+response.status,result.action);
       if(result.error==="traffic_package_conflict"){const detail=document.createElement("p");detail.className="dr-field-error dr-form-conflict";detail.setAttribute("role","alert");detail.textContent=result.message||tr("رکورد تغییر کرده است. پیش از تلاش مجدد صفحه را تازه‌سازی کنید.","This record has changed. Refresh before retrying.");form.append(detail);}
       if(result.error==="platform_chat_invalid"){const field=form.elements.namedItem("url");if(field){inlineFieldError(field,result.message||tr("لینک را بررسی کنید.","Check the URL."));field.focus();}}
       if(result.error==="aparat_server"||result.error==="aparat_key"){const field=form.elements.namedItem(result.error==="aparat_server"?"server":"key");if(field){inlineFieldError(field,result.message||tr("مقدار را بررسی کنید.","Check the value."));field.focus();}}
       return;
     }
     location.assign(location.href);
   }catch{show(tr("پاسخ سرور دریافت نشد. پیش از تلاش دوباره وضعیت عملیات را بررسی کنید.","No server response. Check whether the operation completed before retrying."),"network");}
   finally{delete form.dataset.noticeBusy;form.removeAttribute("aria-busy");for(const c of controls)c.disabled=false;}
 });
})();
