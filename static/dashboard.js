"use strict";
const faUI=document.documentElement.lang==="fa"; const local=(fa,en)=>faUI?fa:en;
const video = document.getElementById("preview");
const state = document.getElementById("preview-state");
let player = null, current = null, retryAfter = 0, loader=null, epoch=0, lastPreview=null;
const studio=document.getElementById("dr-studio"),disclosure=document.getElementById("dr-preview-details");
function reorder(){if(!studio||studio.contains(document.activeElement))return;studio.dataset.layout=studio.dataset.input;const ids=studio.dataset.input==="online"?["dr-studio-preview","dr-studio-outputs","dr-studio-connect"]:["dr-studio-connect","dr-studio-preview","dr-studio-outputs"];if(studio.firstElementChild.id!==ids[0]){const wasPlaying=video&&!video.paused;const fields=ids.map(id=>document.getElementById(id));if(fields.every(Boolean)){const preview=video.closest("section");if(ids[0]==="dr-studio-preview"){studio.append(fields[1],fields[2]);}else{studio.insertBefore(fields[0],preview);studio.append(fields[2]);}if(wasPlaying&&video.paused)video.play().catch(()=>{});}}}
studio?.addEventListener("focusout",()=>setTimeout(reorder,0));
function loadHls(){if(window.Hls)return Promise.resolve();if(!loader)loader=new Promise((resolve,reject)=>{const script=document.createElement("script");script.src="/static/hls.min.js?v=1.7.4";script.onload=resolve;script.onerror=()=>{loader=null;script.remove();reject(Error("HLS load"))};document.head.append(script)});return loader}
disclosure?.addEventListener("toggle",()=>{if(disclosure.open&&lastPreview)attach(lastPreview);else if(!disclosure.open&&current)reset()});
function reset() {
  epoch++;if (player) { player.destroy(); player = null; }
  video.pause(); video.removeAttribute("src"); video.load(); current = null;
}
async function attach(url) {
  if (current === url || Date.now() < retryAfter) return;
  reset();
  if (!url) return;
  current = url;const ticket=epoch;
  if(!video.canPlayType("application/vnd.apple.mpegurl")&&!window.Hls){try{await loadHls()}catch{if(ticket===epoch){current=null;retryAfter=Date.now()+3000;state.textContent=local("بارگیری پیش‌نمایش ناموفق بود","Preview load failed")}return}if(ticket!==epoch||current!==url||!disclosure?.open)return;}
  if (video.canPlayType("application/vnd.apple.mpegurl")) {video.src=url;video.play().catch(()=>{});}
  else if (window.Hls && Hls.isSupported()) {
    player = new Hls({enableWorker:false, liveSyncDurationCount:3, maxBufferLength:12});
    player.on(Hls.Events.ERROR, (_, data) => {
      if (data.fatal) { window.DRestreamIncident?.("preview_error",local("ارتباط پیش‌نمایش قطع شد.","Preview connection failed."));reset(); retryAfter = Date.now()+3000; state.textContent=local("اتصال مجدد پیش‌نمایش…","Reconnecting preview…"); }
    });
    player.loadSource(url); player.attachMedia(video);
    player.on(Hls.Events.MANIFEST_PARSED, () => video.play().catch(()=>{}));
  } else {
    current=null;retryAfter=Date.now()+5000;if(state) state.textContent=local("مرورگر از HLS پشتیبانی نمی‌کند.","HLS is not supported by this browser.");window.DRestreamIncident?.("preview_error",local("مرورگر از HLS پشتیبانی نمی‌کند.","HLS is not supported by this browser."));
  }
}
if(video)video.addEventListener("playing",()=>window.DRestreamRecovered?.("preview_error"));
if(video) video.addEventListener("error", () => { if(current){window.DRestreamIncident?.("preview_error",local("ارتباط پیش‌نمایش قطع شد.","Preview connection failed."));reset(); retryAfter=Date.now()+3000; } });
const number = n => Number.isFinite(n) ? String(n) : "—";
let hadData=false;
async function tick(signal) {
  try {
    const s=await window.DRestreamPoll.json("/api/status",6000,signal);hadData=true;window.DRestreamRecovered?.("stream_status");
    const live=document.getElementById("live-state");
    if(live){const input=s.online===true?"online":s.online===false?"offline":"unknown";live.querySelector(".dr-status-label").textContent=input==="online"?local("OBS متصل است","OBS connected"):input==="offline"?local("OBS قطع است","OBS disconnected"):local("وضعیت نامشخص","Status unknown");live.dataset.state=input;if(studio){const previous=studio.dataset.input;studio.dataset.input=input;if(disclosure&&input==="online"&&previous!=="online")disclosure.open=true;if(disclosure&&input==="offline"&&previous==="online"&&!disclosure.contains(document.activeElement))disclosure.open=false;reorder();}}

    if(document.getElementById("fps")) document.getElementById("fps").textContent=number(s.fps)+" FPS";
    if(document.getElementById("kbps")) document.getElementById("kbps").textContent=number(s.kbps)+" kbps";
    for (const [id,d] of Object.entries(s.destinations)) {
      const status=document.querySelector('[data-status="'+id+'"]');
      const metrics=document.querySelector('[data-metrics="'+id+'"]');
      if(status) {
        const labels={"tls":["خطای گواهی یا TLS","TLS/certificate error"],"closed":["قطع ارتباط مسیر پخش؛ شبکه و ورودی را بررسی کنید","Media connection closed; check network and input"],"dns":["خطای DNS","DNS resolution error"],"timeout":["پایان مهلت اتصال","Connection timeout"],"authentication":["رد احراز هویت مقصد","Destination rejected authentication"],"codec":["کدک ناسازگار","Unsupported media codec"],"connection":["خطای شبکه","Network connection error"],"input":["خطای ورودی","Input stream error"],"unknown":["توقف FFmpeg","FFmpeg exited"],"stalled":["عدم پیشرفت ارسال","No media progress"],"start":["خطای اجرای FFmpeg","FFmpeg could not start"],"policy":["مقصد نامعتبر","Destination validation failed"]};
        const label=faUI?d.status:({"خاموش":"Disabled","انتظار ورودی":"Waiting for input","در انتظار اتصال":"Waiting to connect","ارسال فعال":"Sending","در حال اتصال":"Connecting","در حال تلاش مجدد":"Retrying"}[d.status]||d.status);
        const reason=Object.hasOwn(labels,d.error)?local(...labels[d.error]):"";
        if(reason){window.DRestreamIncident?.("admin_relay:"+id+":"+d.error,reason);}else if(status.dataset.lastError){window.DRestreamRecovered?.("admin_relay:"+id+":"+status.dataset.lastError);}
        if(status.dataset.lastError&&status.dataset.lastError!==d.error)window.DRestreamRecovered?.("admin_relay:"+id+":"+status.dataset.lastError);
        status.dataset.lastError=reason?d.error:"";
        const profile=d.profile==="copy"?local("بدون تبدیل","Stream copy"):"";
        status.textContent=(d.status==="ارسال فعال"?"● ":reason?"! ":"○ ")+(reason?label+" · "+reason:label)+(profile?" · "+profile:"");status.title=local("آخرین دریافت: ","Last refresh: ")+new Intl.DateTimeFormat(faUI?"fa-IR-u-nu-latn":"en-GB",{timeStyle:"short",timeZone:"Asia/Tehran"}).format(new Date());
      }
      if(metrics) metrics.textContent=number(d.fps)+" FPS / "+number(d.kbps)+" kbps";
    }
    if(state) state.textContent=s.preview?(Date.now()<retryAfter?local("اتصال مجدد پیش‌نمایش…","Reconnecting preview…"):local("پیش‌نمایش آماده است","Preview ready")):s.online?local("در حال آماده‌سازی تصویر…","Preparing preview…"):local("در انتظار ورودی OBS","Waiting for OBS input");
    if(video){lastPreview=s.preview||null;if(!lastPreview||!disclosure?.open){if(current)reset()}else attach(lastPreview);}
  } catch(error) {
    if(document.hidden)throw error;const message=window.DRestreamPoll.message(error,hadData);
    window.DRestreamIncident?.("stream_status",message);
    if(state)state.textContent=message;
    const live=document.getElementById("live-state");if(live){live.querySelector(".dr-status-label").textContent=message;live.dataset.state="error";const studio=document.getElementById("dr-studio");if(studio){studio.dataset.input="error";reorder()}}
    document.querySelectorAll("[data-status]").forEach(el=>{el.textContent=message;});
    throw error;
  }
}
window.DRestreamPoll.loop(tick,5000);

const presets = {
 youtube: ["rtmps://a.rtmps.youtube.com:443/live2", local("کلید YouTube Studio → Go Live را وارد کنید. آدرس قابل تغییر است.","Enter the key from YouTube Studio → Go Live. The URL can be edited.")],
 twitch: ["rtmp://live-fra.twitch.tv/app", local("کلید Creator Dashboard → Settings → Stream؛ سرور فرانکفورت پیشنهادی و قابل تغییر است.","Enter the key from Creator Dashboard → Settings → Stream; the Frankfurt server can be changed.")],
 kick: ["", local("آدرس و کلید Kick را وارد کنید؛ تصویر و صدا بدون تبدیل ارسال می‌شوند. تنظیمات OBS باید با Kick سازگار باشند.","Enter your Kick URL and key. Video and audio are copied without re-encoding; OBS must meet Kick requirements.")],
 aparat: ["", local("آدرس سرور و کلید پخش را از داشبورد پخش زنده آپارات وارد کنید.","Enter the server URL and stream key from Aparat.")],
 telelive: ["", local("در صورت ارائه RTMP/RTMPS در داشبورد تله‌لایو، آدرس و کلید رسمی را وارد کنید.","If TeleLive provides RTMP/RTMPS, enter its official URL and key.")],
 facebook: ["", local("Server URL و Stream Key را از Facebook Live Producer کپی کنید.","Copy the server URL and key from Facebook Live Producer.")],
 custom: ["", local("آدرس و کلید را از داشبورد رسمی مقصد وارد کنید.","Use the URL and key from the official destination dashboard.")]
};
let previousPreset=presets[document.getElementById("platform")?.value]?.[0]||"";
document.getElementById("platform")?.addEventListener("change", e => {
 const p=presets[e.target.value] || presets.custom;
 const field=document.getElementById("destination-server"),help=document.getElementById("platform-help");
 const manual=field.value.trim()!==""&&field.value!==previousPreset;if(!manual)field.value=p[0];
 help.textContent=p[1]+(manual?" · "+local("آدرس دستی حفظ شد؛ سازگاری آن را بررسی کنید.","Manual URL retained; verify compatibility."):"");previousPreset=p[0];
});
