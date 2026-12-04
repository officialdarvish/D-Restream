"use strict";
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
      if (data.fatal) { reset(); retryAfter = Date.now()+3000; state.textContent="اتصال مجدد پیش‌نمایش…"; }
    });
    player.loadSource(url); player.attachMedia(video);
    player.on(Hls.Events.MANIFEST_PARSED, () => video.play().catch(()=>{}));
  } else if (video.canPlayType("application/vnd.apple.mpegurl")) {
    video.src=url; video.play().catch(()=>{});
  } else {
    state.textContent="مرورگر از HLS پشتیبانی نمی‌کند.";
  }
}
video.addEventListener("error", () => { if(current){ reset(); retryAfter=Date.now()+3000; } });
const number = n => Number.isFinite(n) ? String(n) : "—";
async function tick() {
  try {
    const response = await fetch("/api/status", {cache:"no-store", signal:AbortSignal.timeout(6000)});
    if (!response.ok) throw Error("status");
    const s = await response.json();
    const live=document.getElementById("live-state");
    live.textContent=s.online===true?"آنلاین":s.online===false?"آفلاین":"نامشخص";
    live.className=s.online===true?"good":"bad";
    document.getElementById("fps").textContent=number(s.fps)+" FPS";
    document.getElementById("kbps").textContent=number(s.kbps)+" kbps";
    document.getElementById("suggestion").textContent=s.suggestion||"—";
    for (const [id,d] of Object.entries(s.destinations)) {
      const status=document.querySelector('[data-status="'+id+'"]');
      const metrics=document.querySelector('[data-metrics="'+id+'"]');
      if(status) status.textContent=d.status;
      if(metrics) metrics.textContent=number(d.fps)+" FPS / "+number(d.kbps)+" kbps";
    }
    state.textContent=s.preview?(Date.now()<retryAfter?"اتصال مجدد پیش‌نمایش…":"پیش‌نمایش آماده است"):s.online?"در حال آماده‌سازی تصویر…":"در انتظار ورودی OBS";
    if(!s.preview) { if(current) reset(); } else attach(s.preview);
  } catch {
    state.textContent="ارتباط با پنل قطع شده؛ تلاش مجدد…";
    document.getElementById("fps").textContent="— FPS";
    document.getElementById("kbps").textContent="— kbps";
    document.getElementById("live-state").textContent="نامشخص";
    document.querySelectorAll("[data-metrics]").forEach(el=>el.textContent="— FPS / — kbps");
  } finally { setTimeout(tick, 2000); }
}
tick();

const presets = {
 youtube: ["rtmps://a.rtmps.youtube.com:443/live2", "کلید YouTube Studio → Go Live را وارد کنید. آدرس قابل تغییر است."],
 twitch: ["rtmp://live-fra.twitch.tv/app", "کلید Creator Dashboard → Settings → Stream؛ سرور فرانکفورت پیشنهادی و قابل تغییر است."],
 kick: ["", "Stream URL و Stream Key را از Channel → Stream URL and Key در Kick کپی کنید."],
 aparat: ["", "آدرس سرور و کلید پخش را از داشبورد پخش زنده آپارات وارد کنید."],
 telelive: ["", "در صورت ارائه RTMP/RTMPS در داشبورد تله‌لایو، آدرس و کلید رسمی را وارد کنید."],
 facebook: ["", "Server URL و Stream Key را از Facebook Live Producer کپی کنید."],
 custom: ["", "آدرس و کلید را از داشبورد رسمی مقصد وارد کنید."]
};
document.getElementById("platform").addEventListener("change", e => {
 const p=presets[e.target.value] || presets.custom;
 document.getElementById("destination-server").value=p[0];
 document.getElementById("platform-help").textContent=p[1];
});
document.querySelectorAll("[data-copy]").forEach(button => button.addEventListener("click", async () => {
 const field=document.getElementById(button.dataset.copy);
 const status=document.getElementById("copy-state");
 try { await navigator.clipboard.writeText(field.value); status.textContent="کپی شد."; }
 catch { status.textContent="کپی خودکار ممکن نیست؛ مقدار را دستی کپی کنید."; }
}));
document.getElementById("toggle-key").addEventListener("click", e => {
 const key=document.getElementById("ingest-key");
 key.type=key.type==="password"?"text":"password";
 e.target.textContent=key.type==="password"?"نمایش کلید":"مخفی کردن کلید";
});
