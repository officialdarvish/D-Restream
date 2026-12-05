"use strict";
(() => {
 const fa=document.documentElement.lang==="fa",tr=(a,b)=>fa?a:b;
 let stack;
 const active=new Map();
 function show(message,key="error",action=null){
   if(!message||active.has(key))return;
   if(!stack){stack=document.createElement("div");stack.className="dr-notice-stack";stack.setAttribute("aria-label",tr("اعلان‌ها","Notifications"));document.body.append(stack);}
   if(active.size>=4){const first=active.keys().next().value;active.get(first).remove();active.delete(first);}
   const box=document.createElement("div");box.className="dr-notice dr-notice-error";box.setAttribute("role","alert");
   const icon=document.createElement("span");icon.className="dr-notice-icon";icon.setAttribute("aria-hidden","true");icon.textContent="!";
   const text=document.createElement("div");text.className="dr-notice-text";
   const title=document.createElement("strong");title.textContent=tr("خطا در انجام عملیات","Unable to complete operation");
   const p=document.createElement("p");p.textContent=message;text.append(title,p);
   if(typeof action==="string"&&/^\/(?:servers|my-stream|my-destinations|subscriptions|transactions|login)?$/.test(action)){
     const a=document.createElement("a");a.className="dr-notice-action";a.href=action;a.textContent=tr("رفتن به بخش مربوطه","Open relevant page");text.append(a);
   }
   const close=document.createElement("button");close.type="button";close.className="dr-notice-close";close.textContent="×";close.setAttribute("aria-label",tr("بستن اعلان","Dismiss notification"));
   close.addEventListener("click",()=>{box.remove();active.delete(key)});
   box.append(icon,text,close);stack.append(box);active.set(key,box);
 }
 window.DRestreamNotice=show;
 // Preserve existing inline alerts and add a single toast for each failure.
 for(const item of document.querySelectorAll(".notice.bad,.notice.error,.auth-alert-error,.auth-alert.error,.auth-alert.bad,.auth-error")){
   if(item.closest("template")||!item.textContent.trim())continue;
   show(item.textContent.trim(),"inline:"+item.textContent.trim());
 }
 // Only redirect-on-success operations are enhanced. Direct HTML/token/receipt
 // responses keep native navigation. Server errors still have a localized page.
 document.addEventListener("submit",async e=>{
   const form=e.target;if(e.defaultPrevented||!(form instanceof HTMLFormElement)||form.method.toLowerCase()!=="post"||form.target||!document.body.classList.contains("panel-ui"))return;
   const url=new URL(form.action,location.href);
   if(url.origin!==location.origin||!/^\/(?:my-stream(?:\/.*)?|servers\/preference|card\/order|card\/\d+\/cancel|admin\/card\/\d+\/(?:approve|reject))$/.test(url.pathname))return;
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
       return;
     }
     location.assign(location.href);
   }catch{show(tr("پاسخ سرور دریافت نشد. پیش از تلاش دوباره وضعیت عملیات را بررسی کنید.","No server response. Check whether the operation completed before retrying."),"network");}
   finally{delete form.dataset.noticeBusy;if(submitter)submitter.disabled=false;}
 });
})();
