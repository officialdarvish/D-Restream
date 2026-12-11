"use strict";
(() => {
 const root=document.getElementById("overview-live");if(!root)return;
 const admin=root.dataset.admin==="1",fa=document.documentElement.lang==="fa",tr=(a,b)=>fa?a:b;
 const labels={open_order:["سفارش باز","Open order"],no_server:["سرور انتخاب نشده","No server selected"],offline:["OBS قطع است","OBS disconnected"],unavailable:["وضعیت ورودی نامشخص","Input status unknown"],subscription_required:["پخش غیرفعال؛ اشتراک لازم است","Playback unavailable; subscription required"],capacity_exceeded:["خارج از ظرفیت اشتراک","Outside subscription capacity"],sending:["ارسال فعال","Sending"],connecting:["در حال اتصال","Connecting"],retrying:["تلاش مجدد","Retrying"],waiting:["منتظر OBS","Waiting for OBS"],disabled:["غیرفعال","Disabled"],unknown:["وضعیت نامشخص","Status unknown"],online:["ورودی OBS فعال","OBS input active"],idle:["بدون خروجی در حال ارسال","No sending outputs"]};
 const adminStates={"ارسال فعال":"sending","در حال اتصال":"connecting","در انتظار اتصال":"connecting","در حال تلاش مجدد":"retrying","انتظار ورودی":"waiting","خاموش":"disabled"};
 const video=document.getElementById("overview-preview"),empty=document.getElementById("overview-preview-empty");
 let player=null,current=null,busy=false,timer=null,loader=null,epoch=0,lastPreview=null,lastInput=null;
 const disclosure=document.getElementById("overview-preview-details");
 disclosure?.addEventListener("toggle",()=>{if(disclosure.open&&lastPreview)attach(lastPreview);else if(!disclosure.open&&current)reset()});
 function loadHls(){
   if(window.Hls)return Promise.resolve();
   if(!loader)loader=new Promise((resolve,reject)=>{const script=document.createElement("script");script.src="/static/hls.min.js?v=1.7.4";script.onload=resolve;script.onerror=()=>{script.remove();loader=null;reject(Error("HLS load"));};document.head.append(script);});
   return loader;
 }
 const format=new Intl.NumberFormat(fa?"fa-IR-u-nu-latn":"en-US",{maximumFractionDigits:1});
 const clock=new Intl.DateTimeFormat(fa?"fa-IR-u-nu-latn":"en-GB",{timeStyle:"short",timeZone:"Asia/Tehran"});
 const num=n=>Number.isFinite(n)?format.format(n):"—";
 function state(el,value){if(!Object.hasOwn(labels,value))value="unknown";el.dataset.state=value;const text=(el.classList.contains("dr-status")?"":value==="sending"||value==="online"?"● ":value==="retrying"?"! ":"○ ")+tr(...labels[value]);if(el.querySelector("span").textContent!==text)el.querySelector("span").textContent=text;}
 function reset(){if(!video)return;epoch++;if(player){player.destroy();player=null;}video.pause();video.removeAttribute("src");video.load();current=null;empty.hidden=false;}
 if(video){video.addEventListener("playing",()=>{empty.hidden=true;window.DRestreamRecovered?.("preview_error")});video.addEventListener("loadeddata",()=>{empty.hidden=true});video.addEventListener("error",()=>{if(current){window.DRestreamIncident?.("preview_error",tr("ارتباط پیش‌نمایش قطع شد.","Preview connection failed."));reset();}});}
 async function attach(url){
   if(!video||current===url)return;
   reset();if(!url)return;
   current=url;const ticket=epoch;
   if(!window.Hls&&!video.canPlayType("application/vnd.apple.mpegurl")){
     try{await loadHls()}catch{if(current===url&&ticket===epoch){current=null;empty.querySelector("span").textContent=tr("بارگذاری پلیر ناموفق؛ تلاش مجدد","Player load failed; retrying");window.DRestreamIncident?.("preview_error",tr("بارگذاری پیش‌نمایش ناموفق بود.","Could not load preview."));}return;}
     if(current!==url||ticket!==epoch||document.hidden||!disclosure?.open)return;
   }
   if(video.canPlayType("application/vnd.apple.mpegurl")){video.src=url;video.play().catch(()=>{});}
   else if(window.Hls&&Hls.isSupported()){
     player=new Hls({enableWorker:false,liveSyncDurationCount:3,maxBufferLength:12});
     player.on(Hls.Events.ERROR,(_,data)=>{if(data.fatal){window.DRestreamIncident?.("preview_error",tr("ارتباط پیش‌نمایش قطع شد.","Preview connection failed."));reset()}});
     player.loadSource(url);player.attachMedia(video);
     player.on(Hls.Events.MANIFEST_PARSED,()=>video.play().catch(()=>{}));
   }else{current=null;empty.querySelector("span").textContent=tr("مرورگر از HLS پشتیبانی نمی‌کند","Browser does not support HLS");window.DRestreamIncident?.("preview_error",tr("مرورگر از HLS پشتیبانی نمی‌کند.","Browser does not support HLS."));}
 }
 const relayErrors=new Map();
 const relayLabels={tls:["خطای TLS","TLS error"],closed:["ارتباط مسیر پخش قطع شد؛ شبکه و ورودی را بررسی کنید.","Media connection closed; check network and input."],dns:["خطای DNS","DNS error"],timeout:["مهلت اتصال پایان یافت.","Connection timed out."],authentication:["احراز هویت مقصد ناموفق بود.","Destination authentication failed."],codec:["کدک ناسازگار","Unsupported codec"],connection:["خطای شبکه","Network error"],input:["خطای ورودی","Input error"],unknown:["پردازش ارسال متوقف شد.","Streaming process stopped."],stalled:["ارسال داده متوقف شد.","Media transmission stalled."],start:["راه‌اندازی ارسال ناموفق بود.","Could not start transmission."],policy:["مقصد نامعتبر است.","Destination not allowed."]};
 let pendingOrder=Number(root.dataset.pendingOrder)||null;
 function renderAction(input){
   const next=document.getElementById("dr-next-action");if(!next)return;
   const choice=pendingOrder?["/card/"+pendingOrder,"مشاهده سفارش باز","View open order"]:
      input==="subscription_required"?["/subscriptions","خرید اشتراک","Buy subscription"]:
      input==="no_server"?["/servers","انتخاب سرور","Choose server"]:
      input==="offline"?["/guide/","راهنمای اتصال OBS","OBS connection guide"]:
      input==="online"?["/my-stream","مدیریت پخش","Manage stream"]:
      ["/my-stream","بررسی اتصال OBS","Check OBS connection"];
   next.href=choice[0];next.textContent=tr(choice[1],choice[2]);
 }
 function render(data){
   const destinations=data.destinations||{};
   for(const [id,code] of relayErrors){if(destinations[id]?.error!==code){window.DRestreamRecovered?.("overview_relay:"+id+":"+code);relayErrors.delete(id);}}
   for(const [id,d] of Object.entries(destinations)){if(Object.hasOwn(relayLabels,d.error)){relayErrors.set(id,d.error);window.DRestreamIncident?.("overview_relay:"+id+":"+d.error,tr(...relayLabels[d.error]));}}
   if(!admin&&data.quota)window.DRestreamQuota?.(data.quota);
   const list=Object.values(data.destinations||{}).map(d=>({...d,state:admin?(adminStates[d.status]||"unknown"):d.state}));
   const sending=list.filter(d=>d.state==="sending");
   const input=data.input_state||"unknown";
   if(!admin&&data.overview){
     pendingOrder=Number.isSafeInteger(data.overview.pending_order)&&data.overview.pending_order>0?data.overview.pending_order:null;
     root.dataset.openOrder=pendingOrder?"1":"0";
     for(const [id,value] of [["overview-limit",data.overview.outputs_limit],["overview-saved",data.overview.outputs_saved]]){
       const target=document.getElementById(id);if(target)target.textContent=num(value);
     }
   }
   const expected=[...document.querySelectorAll("[data-signal-output]")].map(e=>e.dataset.signalOutput);
   const hasUnknown=list.some(d=>!d.state||d.state==="unknown")||(!admin&&!data.overview&&expected.some(id=>!Object.hasOwn(destinations,id)));
   const uncertain=hasUnknown||(admin?data.online==null:["unknown","unavailable","no_server"].includes(input));
   const overall=admin?(data.online===true?"online":data.online===false?"waiting":"unknown"):(list.some(d=>d.state==="subscription_required")?"subscription_required":sending.length?"sending":list.some(d=>d.state==="retrying")?"retrying":list.some(d=>d.state==="connecting")?"connecting":hasUnknown?"unknown":list.some(d=>d.state==="waiting")?"waiting":"idle");
   state(document.getElementById("overview-state"),admin?(data.online===true?"online":data.online===false?"offline":"unknown"):(pendingOrder?"open_order":input));
   const signal=document.getElementById("dr-input-signal");if(signal){const input=admin?(data.online===true?"online":data.online===false?"offline":"unknown"):(data.input_state||"unknown");signal.textContent=({online:tr("سیگنال دریافت می‌شود","Signal received"),offline:tr("بدون سیگنال","No signal"),unavailable:tr("در دسترس نیست","Unavailable"),unknown:tr("نامشخص","Unknown"),subscription_required:tr("در دسترس نیست","Unavailable"),no_server:tr("سرور انتخاب نشده","No server selected")})[input]||tr("نامشخص","Unknown");}
   const desc=document.getElementById("dr-input-description");if(desc&&data.input_state)desc.textContent=({online:tr("وضعیت ارسال مقصدها را جداگانه بررسی کنید.","Check each destination status independently."),offline:tr("سیگنال OBS دریافت نمی‌شود؛ راهنمای اتصال را بررسی کنید.","No OBS signal; check the connection guide."),no_server:tr("هنوز سروری برای پخش اختصاص داده نشده است.","No streaming server has been assigned yet."),subscription_required:tr("برای شروع، اشتراک فعال لازم است.","An active subscription is required to start."),unknown:tr("وضعیت ورودی نامشخص است.","Input status is unknown.")})[data.input_state]||tr("گزارش ورودی در دسترس نیست.","Input status unavailable.");
   if(!admin){root.dataset.inputState=input;renderAction(input);}
   const map=document.getElementById("signal-route-map");if(map){map.dataset.input=data.input_state||"unknown";for(const target of map.querySelectorAll("[data-signal-output]")){const d=destinations[target.dataset.signalOutput];state(target.querySelector(".dr-status"),d?.state||"unknown");}}
   const quota=document.getElementById("signal-quota");if(quota&&data.quota){quota.textContent=data.quota.total>0&&Number.isFinite(data.quota.remaining)?num(data.quota.remaining/1e9)+" GB":"—";quota.dir="ltr";const total=document.getElementById("signal-quota-total");if(total)total.textContent=data.quota.total>0&&Number.isFinite(data.quota.total)?num(data.quota.total/1e9):"—";}
   document.getElementById("overview-count").textContent=uncertain?(sending.length?num(sending.length)+"+":"—"):num(sending.length);
   const bitrate=!uncertain&&sending.every(d=>Number.isFinite(d.kbps))?sending.reduce((n,d)=>n+d.kbps,0):null;
   document.getElementById("overview-bitrate").textContent=Number.isFinite(bitrate)?num(bitrate)+" kbps":"—";
   for(const card of document.querySelectorAll("[data-overview-output]")){
     const d=(data.destinations||{})[card.dataset.overviewOutput];
     const s=d?(admin?(adminStates[d.status]||"unknown"):d.state):"unknown";
     const status=card.querySelector(".precision-output-state");state(status,s);if(d&&Object.hasOwn(relayLabels,d.error))status.querySelector("span").textContent+=" · "+tr(...relayLabels[d.error]);
     card.querySelector(".precision-output-metrics").textContent=(d?num(d.fps):"—")+" FPS · "+(d?num(d.kbps):"—")+" kbps";
   }
   document.getElementById("overview-updated").textContent=tr("آخرین دریافت: ","Updated: ")+clock.format(new Date());
   if(admin&&!document.hidden){lastPreview=data.preview||null;const input=data.online===true?"online":data.online===false?"offline":"unknown";const caption=document.getElementById("overview-preview-summary");if(caption)caption.textContent=tr(...labels[input]);if(disclosure&&input==="online"&&lastPreview&&lastInput!=="online")disclosure.open=true;if(disclosure&&input==="offline"&&lastInput==="online"&&!disclosure.contains(document.activeElement))disclosure.open=false;lastInput=input;if(disclosure?.open&&lastPreview)attach(lastPreview);else if(current)reset();}
 }
 let hadData=false;
 async function refresh(signal){
   try{render(await window.DRestreamPoll.json(admin?"/api/status":"/api/my-stream/outputs",6000,signal));hadData=true;window.DRestreamRecovered?.("stream_status");}
   catch(error){if(document.hidden)throw error;const message=window.DRestreamPoll.message(error,hadData);window.DRestreamIncident?.("stream_status",message);document.getElementById("overview-updated").textContent=message;const signal=document.getElementById("dr-input-signal");if(signal)signal.textContent=tr("گزارش در دسترس نیست","Status unavailable");document.getElementById("overview-count").textContent="—";document.getElementById("overview-bitrate").textContent="—";if(!admin){const desc=document.getElementById("dr-input-description");if(desc)desc.textContent=tr("گزارش ورودی در دسترس نیست.","Input status unavailable.");renderAction(root.dataset.inputState==="subscription_required"||root.dataset.inputState==="no_server"?root.dataset.inputState:"unknown");}const map=document.getElementById("signal-route-map");if(map)map.dataset.input="unknown";for(const el of document.querySelectorAll(".precision-output-state,#overview-state,.signal-target .dr-status")){el.dataset.state=error.kind==="forbidden"?"forbidden":"stale";el.querySelector("span").textContent=message;}throw error;}
 }
 document.addEventListener("visibilitychange",()=>{if(document.hidden&&current)reset()});
 window.DRestreamPoll.loop(refresh,5000);
})();
