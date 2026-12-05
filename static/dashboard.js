"use strict";
const faUI=document.documentElement.lang==="fa"; const local=(fa,en)=>faUI?fa:en;
const video = document.getElementById("preview");
const state = document.getElementById("preview-state");
let player = null, current = null, retryAfter = 0;
function reset() {
  if (player) { player.destroy(); player = null; }
  video.pause(); video.removeAttribute("src"); video.load(); current = null;
}
function attach(url) {
  if (current === url || Date.now() < retryAfter) return;
  reset();
  if (!url) return;
  current = url;
  if (window.Hls && Hls.isSupported()) {
    player = new Hls({enableWorker:false, liveSyncDurationCount:3, maxBufferLength:12});
    player.on(Hls.Events.ERROR, (_, data) => {
      if (data.fatal) { window.DRestreamIncident?.("preview_error",local("ارتباط پیش‌نمایش قطع شد.","Preview connection failed."));reset(); retryAfter = Date.now()+3000; state.textContent=local("اتصال مجدد پیش‌نمایش…","Reconnecting preview…"); }
    });
    player.loadSource(url); player.attachMedia(video);
    player.on(Hls.Events.MANIFEST_PARSED, () => video.play().catch(()=>{}));
  } else if (video.canPlayType("application/vnd.apple.mpegurl")) {
    video.src=url; video.play().catch(()=>{});
  } else {
    if(state) state.textContent=local("مرورگر از HLS پشتیبانی نمی‌کند.","HLS is not supported by this browser.");window.DRestreamIncident?.("preview_error",local("مرورگر از HLS پشتیبانی نمی‌کند.","HLS is not supported by this browser."));
  }
}
if(video)video.addEventListener("playing",()=>window.DRestreamRecovered?.("preview_error"));
if(video) video.addEventListener("error", () => { if(current){window.DRestreamIncident?.("preview_error",local("ارتباط پیش‌نمایش قطع شد.","Preview connection failed."));reset(); retryAfter=Date.now()+3000; } });
const number = n => Number.isFinite(n) ? String(n) : "—";
async function tick() {
  try {
    const response = await fetch("/api/status", {cache:"no-store", signal:AbortSignal.timeout(6000)});
    if (!response.ok) throw Error("status");
    const s = await response.json();window.DRestreamRecovered?.("stream_status");
    const live=document.getElementById("live-state");
    if(live) live.textContent=s.online===true?local("آنلاین","Online"):s.online===false?local("آفلاین","Offline"):local("نامشخص","Unknown");
    if(live) live.className=s.online===true?"good":"bad";
    if(document.getElementById("fps")) document.getElementById("fps").textContent=number(s.fps)+" FPS";
    if(document.getElementById("kbps")) document.getElementById("kbps").textContent=number(s.kbps)+" kbps";
    for (const [id,d] of Object.entries(s.destinations)) {
      const status=document.querySelector('[data-status="'+id+'"]');
      const metrics=document.querySelector('[data-metrics="'+id+'"]');
      if(status) {
        const labels={"tls":["خطای گواهی یا TLS","TLS/certificate error"],"closed":["قطع ارتباط با مقصد؛ آدرس و کلید استریم را بررسی کنید","Connection closed; verify destination URL and stream key"],"dns":["خطای DNS","DNS resolution error"],"timeout":["پایان مهلت اتصال","Connection timeout"],"authentication":["رد احراز هویت مقصد","Destination rejected authentication"],"codec":["کدک ناسازگار","Unsupported media codec"],"connection":["خطای شبکه","Network connection error"],"input":["خطای ورودی","Input stream error"],"unknown":["توقف FFmpeg","FFmpeg exited"],"stalled":["عدم پیشرفت ارسال","No media progress"],"start":["خطای اجرای FFmpeg","FFmpeg could not start"],"policy":["مقصد نامعتبر","Destination validation failed"]};
        const label=faUI?d.status:({"خاموش":"Disabled","انتظار ورودی":"Waiting for input","در انتظار اتصال":"Waiting to connect","ارسال فعال":"Sending","در حال اتصال":"Connecting","در حال تلاش مجدد":"Retrying"}[d.status]||d.status);
        const reason=Object.hasOwn(labels,d.error)?local(...labels[d.error]):"";
        if(reason){window.DRestreamIncident?.("admin_relay:"+id+":"+d.error,reason);}else if(status.dataset.lastError){window.DRestreamRecovered?.("admin_relay:"+id+":"+status.dataset.lastError);}
        if(status.dataset.lastError&&status.dataset.lastError!==d.error)window.DRestreamRecovered?.("admin_relay:"+id+":"+status.dataset.lastError);
        status.dataset.lastError=reason?d.error:"";
        const profile=d.profile==="copy"?local("بدون تبدیل","Stream copy"):"";
        status.textContent=(reason?label+" · "+reason:label)+(profile?" · "+profile:"");
      }
      if(metrics) metrics.textContent=number(d.fps)+" FPS / "+number(d.kbps)+" kbps";
    }
    if(state) state.textContent=s.preview?(Date.now()<retryAfter?local("اتصال مجدد پیش‌نمایش…","Reconnecting preview…"):local("پیش‌نمایش آماده است","Preview ready")):s.online?local("در حال آماده‌سازی تصویر…","Preparing preview…"):local("در انتظار ورودی OBS","Waiting for OBS input");
    if(video){ if(!s.preview) { if(current) reset(); } else attach(s.preview); }
  } catch {
    window.DRestreamIncident?.("stream_status",local("دریافت وضعیت پخش ناموفق بود. اتصال را بررسی کنید.","Could not refresh stream status. Check your connection."));
    if(state) state.textContent=local("ارتباط با پنل قطع شده؛ تلاش مجدد…","Connection lost; retrying…");
    if(document.getElementById("fps")) document.getElementById("fps").textContent="— FPS";
    if(document.getElementById("kbps")) document.getElementById("kbps").textContent="— kbps";
    if(document.getElementById("live-state")) document.getElementById("live-state").textContent=local("نامشخص","Unknown");
    document.querySelectorAll("[data-metrics]").forEach(el=>el.textContent="— FPS / — kbps");
  } finally { setTimeout(tick, 5000); }
}
tick();

const presets = {
 youtube: ["rtmps://a.rtmps.youtube.com:443/live2", local("کلید YouTube Studio → Go Live را وارد کنید. آدرس قابل تغییر است.","Enter the key from YouTube Studio → Go Live. The URL can be edited.")],
 twitch: ["rtmp://live-fra.twitch.tv/app", local("کلید Creator Dashboard → Settings → Stream؛ سرور فرانکفورت پیشنهادی و قابل تغییر است.","Enter the key from Creator Dashboard → Settings → Stream; the Frankfurt server can be changed.")],
 kick: ["", local("آدرس و کلید Kick را وارد کنید؛ تصویر و صدا بدون تبدیل ارسال می‌شوند. تنظیمات OBS باید با Kick سازگار باشند.","Enter your Kick URL and key. Video and audio are copied without re-encoding; OBS must meet Kick requirements.")],
 aparat: ["", local("آدرس سرور و کلید پخش را از داشبورد پخش زنده آپارات وارد کنید.","Enter the server URL and stream key from Aparat.")],
 telelive: ["", local("در صورت ارائه RTMP/RTMPS در داشبورد تله‌لایو، آدرس و کلید رسمی را وارد کنید.","If TeleLive provides RTMP/RTMPS, enter its official URL and key.")],
 facebook: ["", local("Server URL و Stream Key را از Facebook Live Producer کپی کنید.","Copy the server URL and key from Facebook Live Producer.")],
 custom: ["", local("آدرس و کلید را از داشبورد رسمی مقصد وارد کنید.","Use the URL and key from the official destination dashboard.")]
};
document.getElementById("platform")?.addEventListener("change", e => {
 const p=presets[e.target.value] || presets.custom;
 document.getElementById("destination-server").value=p[0];
 document.getElementById("platform-help").textContent=p[1];
});
document.querySelectorAll("[data-copy]").forEach(button => button.addEventListener("click", async () => {
 const field=document.getElementById(button.dataset.copy);
 const status=document.getElementById("copy-state");
 try { await navigator.clipboard.writeText(field.value); status.textContent=local("کپی شد.","Copied."); }
 catch { status.textContent=local("کپی خودکار ممکن نیست؛ مقدار را دستی کپی کنید.","Copy manually.");window.DRestreamNotice?.(status.textContent,"clipboard"); }
}));
document.getElementById("toggle-key")?.addEventListener("click", e => {
 const key=document.getElementById("ingest-key");
 key.type=key.type==="password"?"text":"password";
 e.target.textContent=key.type==="password"?local("نمایش کلید","Show key"):local("پنهان‌کردن کلید","Hide key");
});
