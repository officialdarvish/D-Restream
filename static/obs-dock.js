"use strict";
(() => {
 const root=document.body,chatOnly=root.dataset.chatOnly==="1",fa=document.documentElement.lang==="fa",tr=(a,b)=>fa?a:b;
 const out=document.getElementById("dock-count"),state=document.getElementById("dock-state"),updated=document.getElementById("dock-updated");
 const chat=document.getElementById("dock-chat"),chatState=document.getElementById("dock-chat-state"),frame=document.getElementById("dock-frame");
 const labels={live:["زنده","LIVE"],offline:["آفلاین","Offline"],waiting:["منتظر شروع","Waiting"],unconfigured:["نیازمند API","API required"],auth_error:["اطلاعات API نامعتبر","Check API"],rate_limit:["محدودیت API","Rate limited"],busy:["در حال دریافت","Loading"],unavailable:["در دسترس نیست","Unavailable"],revoked:["لینک لغو شده","Link revoked"]};
 const fmt=new Intl.NumberFormat(fa?"fa-IR-u-nu-latn":"en-US"),clock=new Intl.DateTimeFormat(fa?"fa-IR-u-nu-latn":"en-GB",{timeStyle:"short"});
 let revoked=false,lastSignature="";
 function setState(value){if(!state)return;if(!Object.hasOwn(labels,value))value="unavailable";state.dataset.state=value;state.textContent=tr(...labels[value]);}
 function revoke(){revoked=true;window.DRestreamIncident?.("dock_revoked",tr("لینک اختصاصی لغو شده است. لینک جدیدی بسازید.","The private link was revoked. Create a new link."));if(out)out.textContent="—";setState("revoked");const message=tr("لینک جدید را از پنل بگیرید","Get a new link from the panel");if(updated)updated.textContent=message;if(frame)frame.remove();if(chat)chat.replaceChildren();if(chatState)chatState.textContent=message;}
 async function viewers(){
   if(revoked||chatOnly||!out||!state||!updated)return;
   let next=60000;
   try{const r=await fetch(root.dataset.statusUrl,{cache:"no-store",signal:AbortSignal.timeout(16000)});
      if([401,403,404].includes(r.status)){revoke();return;}if(!r.ok)throw Error();
      const d=await r.json();if(revoked)return;
      out.textContent=Number.isSafeInteger(d.viewers)&&d.viewers>=0?fmt.format(d.viewers):"—";
      setState(d.state);if(["auth_error","rate_limit","unavailable"].includes(d.state))window.DRestreamIncident?.("dock_status",tr(...labels[d.state]));else window.DRestreamRecovered?.("dock_status");updated.textContent=d.updated?tr("آخرین دریافت: ","Updated: ")+clock.format(new Date(d.updated*1000)):tr("در انتظار آمار","Waiting for counts");if(d.state==="busy")next=10000;
   }catch{if(!revoked){window.DRestreamIncident?.("dock_status",tr("دریافت آمار بینندگان ناموفق بود.","Could not refresh viewer counts."));out.textContent="—";setState("unavailable");updated.textContent=tr("ارتباط ناموفق","Connection unavailable");}}
   if(!revoked)setTimeout(viewers,next);
 }
 async function messages(){
   if(revoked||!chat)return;
   try{const r=await fetch(root.dataset.messagesUrl,{cache:"no-store",signal:AbortSignal.timeout(6000)});
     if([401,403,404].includes(r.status)){revoke();return;}if(!r.ok)throw Error();
     const data=await r.json();if(revoked)return;
     window.DRestreamRecovered?.("dock_chat");const list=Array.isArray(data.messages)?data.messages:[];
     const sig=JSON.stringify(list.map(m=>m.event_id));
     if(sig!==lastSignature){
       const nearBottom=chat.scrollHeight-chat.scrollTop-chat.clientHeight<60,previousTop=chat.scrollTop;
       const fragment=document.createDocumentFragment();
       for(const m of list){
         const row=document.createElement("article");row.className="dock-message";
         const name=document.createElement("strong");name.textContent=m.sender;name.dir="auto";
         const time=document.createElement("time");time.textContent=clock.format(new Date(m.received*1000));
         const body=document.createElement("p");body.textContent=m.content;body.dir="auto";
         row.append(name,time,body);fragment.append(row);
       }
       chat.replaceChildren(fragment);chat.scrollTop=nearBottom?chat.scrollHeight:previousTop;lastSignature=sig;
     }
     chatState.textContent=list.length?tr("دریافت پیام هر 3 ثانیه","Chat refreshes every 3 seconds"):tr("منتظر پیام جدید از Webhook؛ تنظیمات Kick را بررسی کنید.","Waiting for new webhook messages; check Kick settings.");
   }catch{if(!revoked){chatState.textContent=tr("دریافت پیام ناموفق؛ تلاش مجدد","Chat unavailable; retrying");window.DRestreamIncident?.("dock_chat",chatState.textContent);}}
   if(!revoked)setTimeout(messages,3000);
 }
 if(!chatOnly)viewers();messages();
})();