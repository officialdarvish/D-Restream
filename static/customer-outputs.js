"use strict";
(() => {
  const fa=document.documentElement.lang==="fa", tr=(a,b)=>fa?a:b;
  const labels={subscription_required:["پخش غیرفعال؛ اشتراک لازم است","Playback unavailable; subscription required"],capacity_exceeded:["خارج از ظرفیت اشتراک","Outside subscription capacity"],disabled:["غیرفعال","Disabled"],waiting:["منتظر OBS","Waiting for OBS"],unknown:["در انتظار گزارش سرور","Waiting for node report"],connecting:["در حال اتصال","Connecting"],sending:["ارسال فعال","Sending"],retrying:["در حال تلاش مجدد","Retrying"]};
  const errors={tls:["خطای TLS","TLS error"],closed:["قطع ارتباط مسیر پخش؛ شبکه و ورودی را بررسی کنید","Media connection closed; check network and input"],dns:["خطای DNS","DNS error"],timeout:["پایان مهلت اتصال","Connection timeout"],authentication:["رد احراز هویت مقصد","Authentication rejected"],codec:["کدک ناسازگار","Codec incompatible"],connection:["خطای شبکه","Network error"],input:["خطای ورودی","Input error"],unknown:["توقف پردازش FFmpeg؛ علت در گزارش سرور","FFmpeg exited; see server diagnostics"],stalled:["عدم پیشرفت ارسال","No media progress"],start:["خطای اجرای FFmpeg","FFmpeg could not start"],policy:["آدرس غیرمجاز","Destination not allowed"]};
  const fields=[...document.querySelectorAll("[data-customer-output]")];
  const text=entry=>tr(entry[0],entry[1]);
  const lastErrors=new Map();
  if(!fields.length)return;
  let hadData=false;
  async function refresh(signal){
    try{
      const payload=await window.DRestreamPoll.json("/api/my-stream/outputs",6000,signal);hadData=true;window.DRestreamRecovered?.("stream_status");
      if(payload.quota)window.DRestreamQuota?.(payload.quota);
      const data=payload.destinations;
      for(const field of fields){
        const d=data[field.dataset.customerOutput];if(!d)continue;
        const parts=[(d.state==="sending"?"● ":d.state==="retrying"?"! ":"○ ")+text(labels[d.state]||labels.unknown)];
        if(Object.hasOwn(errors,d.error)){
          parts.push(text(errors[d.error]));
          if(lastErrors.get(field.dataset.customerOutput)!==d.error){
            if(lastErrors.has(field.dataset.customerOutput))window.DRestreamRecovered?.("relay:"+field.dataset.customerOutput+":"+lastErrors.get(field.dataset.customerOutput));
            lastErrors.set(field.dataset.customerOutput,d.error);
            window.DRestreamIncident?.("relay:"+field.dataset.customerOutput+":"+d.error,(field.dataset.platform?field.dataset.platform+": ":"")+text(errors[d.error]));
          }
        }else {if(lastErrors.has(field.dataset.customerOutput))window.DRestreamRecovered?.("relay:"+field.dataset.customerOutput+":"+lastErrors.get(field.dataset.customerOutput));lastErrors.delete(field.dataset.customerOutput);}
        if(d.state==="sending"&&d.profile==="copy")parts.push(tr("بدون تبدیل","Stream copy"));
        if(d.state==="sending"&&["kick-720","kick-480"].includes(d.profile))parts.push(tr("نود قدیمی؛ نیازمند به‌روزرسانی","Legacy encoding node; update required"));
        field.textContent=parts.join(" · ");
        for(const [value,unit] of [[d.fps,"FPS"],[d.kbps,"kbps"]])if(d.state==="sending"&&Number.isFinite(value)){
          field.append(" · ");const metric=document.createElement("bdi");metric.dir="ltr";metric.textContent=value+" "+unit;field.append(metric);
        }
        field.className="state-chip "+(d.state==="sending"?"is-success":"is-muted");field.title=tr("آخرین دریافت: ","Last refresh: ")+new Intl.DateTimeFormat(fa?"fa-IR-u-nu-latn":"en-GB",{timeStyle:"short",timeZone:"Asia/Tehran"}).format(new Date());
      }
    }catch(error){if(document.hidden)throw error;const message=window.DRestreamPoll.message(error,hadData);window.DRestreamIncident?.("stream_status",message);for(const field of fields){field.textContent=message;field.className="state-chip is-muted"}throw error}
  }
  window.DRestreamPoll.loop(refresh,5000);
})();
