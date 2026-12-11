"use strict";
(() => {
  const root=document.getElementById("media-usage");
  if(!root)return;
  const fa=document.documentElement.lang==="fa", tr=(a,b)=>fa?a:b;
  const by=id=>document.getElementById(id);
  const number=new Intl.NumberFormat(fa?"fa-IR-u-nu-latn":"en-US",{maximumFractionDigits:2});
  const shortDate=new Intl.DateTimeFormat(fa?"fa-IR-u-ca-persian-nu-latn":"en-GB",{month:"numeric",day:"numeric",timeZone:"UTC"});
  const fullDate=new Intl.DateTimeFormat(fa?"fa-IR-u-ca-persian-nu-latn":"en-GB",{year:"numeric",month:"short",day:"numeric",timeZone:"UTC"});
  const fmtDay=(value,full=false)=>(full?fullDate:shortDate).format(new Date(value+"T12:00:00Z"));
  const fmt=n=>{
    if(n===null||!Number.isFinite(n))return "—";
    if(n===0)return "0 GB";
    const units=[[1e12,"TB"],[1e9,"GB"],[1e6,"MB"],[1e3,"KB"],[1,"B"]];
    const [scale,unit]=units.find(x=>n>=x[0])||units[4];
    return number.format(n/scale)+" "+unit;
  };
  const sum=(a,b)=>a===null||b===null?null:a+b;
  const input=by("usage-day");
  let followToday=true, seq=0, lastFetch=0, hadData=false, controller=null, range=7;
  function text(id,value){by(id).textContent=value}
  function make(tag,cls,value){const el=document.createElement(tag);if(cls)el.className=cls;if(value!==undefined)el.textContent=value;return el}
  function render(d){
    input.max=d.today;input.min="1970-01-11";input.value=d.selected;
    text("usage-life-in",fmt(d.lifetime.ingress));text("usage-life-out",fmt(d.lifetime.egress));text("usage-life-total",fmt(sum(d.lifetime.ingress,d.lifetime.egress)));
    const day=d.days[d.days.length-1];
    text("usage-day-in",fmt(day.ingress));text("usage-day-out",fmt(day.egress));text("usage-day-total",fmt(sum(day.ingress,day.egress)));
    text("usage-selected",fmtDay(d.selected,true));
    text("usage-range",fmtDay(d.days[0].day,true)+" – "+fmtDay(d.selected,true));
    text("usage-coverage",tr("شروع ثبت روزانه: ","Daily recording since: ")+fmtDay(d.coverage,true));
    const measured=d.days.filter(x=>Number.isFinite(x.ingress));
    text("usage-range-in",measured.length?fmt(measured.reduce((n,x)=>n+x.ingress,0)):tr("داده موجود نیست","No data available"));
    const max=Math.max(1,...d.days.flatMap(x=>[x.ingress||0,x.egress||0]));
    const mag=10**Math.floor(Math.log10(max));
    const scale=Math.ceil(max/mag)*mag;
    const axis=by("usage-axis"),bars=by("usage-bars"),table=by("usage-table-body");
    axis.replaceChildren();bars.replaceChildren();table.replaceChildren();
    for(let i=4;i>=0;i--)axis.append(make("span","",fmt(scale*i/4)));
    const ns="http://www.w3.org/2000/svg";
    function svg(tag,attrs){const node=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))node.setAttribute(k,String(v));return node}
    const chart=svg("svg",{viewBox:"0 0 600 184",preserveAspectRatio:"none",class:"usage-line-chart","aria-hidden":"true"});
    const colors={ingress:"var(--dr-chart-in)",egress:"var(--dr-chart-out)"};
    // Separate contiguous segments: never connect across unrecorded dates.
    for(const key of ["egress","ingress"]){
      let segment=[];
      const draw=()=>{
        if(!segment.length)return;
        const path=segment.map((p,i)=>(i?"L":"M")+p.join(" ")).join(" ");
        if(segment.length>1){
          const area=path+" L"+segment[segment.length-1][0]+" 184 L"+segment[0][0]+" 184 Z";
          chart.append(svg("path",{d:area,fill:colors[key],opacity:".09"}));
          chart.append(svg("path",{d:path,fill:"none",stroke:colors[key],"stroke-width":"2.2","vector-effect":"non-scaling-stroke","stroke-linejoin":"round","stroke-linecap":"round"}));
        }
        for(const [x,y] of segment)chart.append(svg("circle",{cx:x,cy:y,r:3.2,fill:colors[key],stroke:"#17243a","stroke-width":"1","vector-effect":"non-scaling-stroke"}));
        segment=[];
      };
      d.days.forEach((day,i)=>{
        if(day[key]===null||!Number.isFinite(day[key])){draw();return;}
        segment.push([(i+.5)*600/d.days.length,184- Math.max(0,Math.min(1,day[key]/scale))*184]);
      });
      draw();
    }
    bars.append(chart);
    bars.style.gridTemplateColumns="repeat("+d.days.length+",minmax(0,1fr))";
    bars.dataset.range=String(d.days.length);
    for(const [index,x] of d.days.entries()){
      const group=make("div","usage-group"+(x.day===d.selected?" is-selected":""));
      const pair=make("div","usage-pair");
      const desc=fmtDay(x.day,true)+" · "+tr("ورودی: ","Ingress: ")+fmt(x.ingress)+" · "+tr("خروجی: ","Egress: ")+fmt(x.egress);
      group.title=desc;group.setAttribute("aria-label",desc);
      if(x.ingress===null&&x.egress===null)pair.append(make("span","usage-missing","—"));
      group.append(pair,make("small","",d.days.length<=7||index===0||index===d.days.length-1||index%7===0?fmtDay(x.day):""));bars.append(group);
      const row=make("tr");for(const value of [fmtDay(x.day,true),fmt(x.ingress),fmt(x.egress)])row.append(make("td","",value));table.append(row);
    }
    const stamp=new Intl.DateTimeFormat(fa?"fa-IR-u-nu-latn":"en-GB",{timeStyle:"short",timeZone:"Asia/Tehran"}).format(new Date(d.updated*1000));
    text("usage-status",tr("آخرین دریافت: ","Last refresh: ")+stamp);
    text("usage-sample",tr("آخرین روز ثبت داده: ","Last recorded day: ")+(d.last_recorded_day?fmtDay(d.last_recorded_day,true):tr("داده موجود نیست","No data available")));
  }
  async function refresh(){
    if(document.hidden)return;controller?.abort();controller=new AbortController();const token=++seq;lastFetch=Date.now();
    try{
      const url="/api/media-usage?range="+range+(!followToday&&input.value?"&day="+encodeURIComponent(input.value):"");
      const data=await window.DRestreamPoll.json(url,10000,controller.signal);if(token===seq){render(data);hadData=true;window.DRestreamRecovered?.("media_usage");}
    }catch(error){if(token===seq&&!document.hidden){const message=window.DRestreamPoll.message(error,hadData);text("usage-status",message);window.DRestreamIncident?.("media_usage",message);}}
  }
  document.querySelectorAll("[data-usage-range]").forEach(b=>b.addEventListener("click",()=>{range=Number(b.dataset.usageRange);for(const x of document.querySelectorAll("[data-usage-range]"))x.setAttribute("aria-pressed",String(x===b));refresh()}));
  input.addEventListener("change",()=>{followToday=!input.value||input.value===input.max;refresh()});
  by("usage-today").addEventListener("click",()=>{followToday=true;refresh()});
  document.addEventListener("visibilitychange",()=>{if(document.hidden){seq++;controller?.abort()}else if(Date.now()-lastFetch>=600000||!hadData)refresh()});
  setInterval(()=>{if(!document.hidden)refresh()},600000);refresh();
})();
