"use strict";
const root=document.getElementById("nodes"),fa=document.documentElement.lang==="fa",admin=root.dataset.admin==="1",owner=root.dataset.owner==="1";
const tr=(a,b)=>fa?a:b;
function el(tag,txt,cls){const x=document.createElement(tag);if(txt!==undefined)x.textContent=txt;if(cls)x.className=cls;return x;}
function form(action,label,extraName,extraValue,disabled=false){const f=el("form");f.method="post";f.action=action;const csrf=el("input");csrf.type="hidden";csrf.name="csrf";csrf.value=root.dataset.csrf;f.append(csrf);const b=el("button",label);if(extraName){b.name=extraName;b.value=extraValue;}b.disabled=disabled;f.append(b);return f;}
const number=new Intl.NumberFormat(fa?"fa-IR-u-nu-latn":"en-US",{maximumFractionDigits:1});
const clock=new Intl.DateTimeFormat(fa?"fa-IR-u-ca-persian-nu-latn":"en-GB-u-ca-gregory",{dateStyle:"short",timeStyle:"medium"});
const num=(n,suffix="")=>Number.isFinite(n)?number.format(n)+suffix:"—";
const kb=n=>Number.isFinite(n)?num(n*1000," kbps"):"—";
const cards=new Map();let timer,busy=false,connectionFailed=false;
const renameDialog=document.getElementById("node-rename-dialog"),renameForm=document.getElementById("node-rename-form"),renameName=document.getElementById("node-rename-name");
function openRename(n){
 if(!renameDialog||!renameForm||!renameName)return;
 renameForm.action="/admin/nodes/"+n.id+"/rename";renameName.value=n.name;
 renameDialog.showModal();renameName.focus();renameName.select();
}
document.getElementById("node-rename-cancel")?.addEventListener("click",()=>renameDialog.close());
function nodeState(n){return n.maintenance?"maintenance":!n.online?"offline":!n.relay_ready?"pending":n.full?"full":n.meter_version<1||n.upgrade_required?"upgrade":n.load===null?"measuring":"ready";}
function status(n){const labels={maintenance:["تعمیرات","Maintenance"],offline:["آفلاین","Offline"],pending:["آماده نیست","Not ready"],full:["ظرفیت تکمیل است","Capacity full"],upgrade:["نیازمند به‌روزرسانی","Update required"],measuring:["در انتظار اندازه‌گیری","Awaiting measurement"],ready:["آماده","Ready"]};return tr(...labels[nodeState(n)]);}
function serverIcon(){const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("fill","none");svg.setAttribute("stroke","currentColor");svg.setAttribute("stroke-width","1.7");svg.setAttribute("stroke-linecap","round");svg.setAttribute("aria-hidden","true");for(const y of [3,13]){const r=document.createElementNS(ns,"rect");for(const [k,v] of Object.entries({x:3,y,width:18,height:8,rx:2}))r.setAttribute(k,String(v));svg.append(r);}const p=document.createElementNS(ns,"path");p.setAttribute("d","M7 7h.01M7 17h.01M12 7h5M12 17h5");svg.append(p);return svg;}
function renderCard(n,data){
 const card=el("article",undefined,"node-compact");card.dataset.load=n.load===null?"unknown":n.load>=80?"high":n.load>=50?"medium":"low";
 if(data.preferred===n.id)card.classList.add("selected");
 const heading=el("div",undefined,"node-top"),identity=el("div",undefined,"node-identity"),symbol=el("span",undefined,"node-symbol"),names=el("div");
 const name=el("h3",n.name);name.dir="auto";
 names.append(name);if(n.traffic_mode==="iran")names.append(el("small",tr("ایران · حجمی","Iran · metered")));
 symbol.append(serverIcon());identity.append(symbol,names);const state=el("span",status(n),"node-state");state.dataset.state=nodeState(n);heading.append(identity,state);card.append(heading);
 const meter=el("div",undefined,"node-meter"),caption=el("div",undefined,"node-meter-caption");caption.append(el("span",tr("فشار پخش","Broadcast load")),el("b",num(n.load===null?null:Math.max(0,Math.min(100,n.load)),"%")));const progress=el("progress");progress.max=100;if(n.load!==null)progress.value=Math.max(0,Math.min(100,n.load));progress.setAttribute("aria-label",tr("فشار پخش","Broadcast load"));meter.append(caption,progress);const ticks=el("div",undefined,"node-meter-ticks");ticks.append(el("small","0%"),el("small","80%"),el("small","100%"));meter.append(ticks);card.append(meter);
 const details=el("div",undefined,"node-micro");for(const [k,v] of [[tr("خروجی","Out"),kb(n.tx)],[tr("پهنای باند آزاد","Free bandwidth"),kb(n.free_mbps)],[tr("کاربر","Users"),num(n.active_users)]]){const x=el("span",k);x.append(el("b",v));details.append(x);}card.append(details);
 if(admin){const raw=el("details",undefined,"node-host-metrics");raw.append(el("summary",tr("مصرف واقعی کل سرور · CPU / RAM","Actual host utilization · CPU / RAM")));for(const [label,value] of [["CPU",n.cpu],["RAM",n.ram]]){const row=el("div",undefined,"node-host-row"),p=el("progress");p.max=100;if(Number.isFinite(value))p.value=value;p.setAttribute("aria-label",label);row.append(el("span",label),p,el("b",num(value,"%")));raw.append(row);}if(!n.calibrated&&n.online)raw.append(el("small",tr("مبنای صفر پس از توقف پخش ثبت می‌شود.","Idle baseline will be captured after streaming stops.")));card.append(raw); }
 const actions=el("div",undefined,"node-actions");
 if(admin){if(renameDialog){const rename=el("button",tr("تغییر نام","Rename"),"secondary node-rename-button");rename.type="button";rename.addEventListener("click",()=>openRename(n));actions.append(rename);}actions.append(form("/admin/nodes/"+n.id+"/"+(n.maintenance?"enable":"maintenance"),n.maintenance?tr("فعال‌سازی","Enable"):tr("تعمیرات","Maintenance")));if(owner)actions.append(form("/admin/nodes/"+n.id+"/"+(n.traffic_mode==="iran"?"foreign":"iran"),n.traffic_mode==="iran"?tr("تبدیل به خارج","Set foreign"):tr("تبدیل به ایران","Set Iran")));if(!n.is_master)actions.append(form("/admin/nodes/"+n.id+"/delete",tr("حذف","Remove")));}
 else if(n.quota_exhausted){const a=el("a",tr("شارژ حجم","Buy traffic"),"node-select");a.href="/traffic";actions.append(a);}
 else if(n.assigned_elsewhere){const a=el("a",tr("مدیریت سرور فعلی","Manage assigned server"),"node-select");a.href="/my-stream";actions.append(a);}
 else if(n.traffic_mode==="iran"&&n.traffic_blocked&&n.meter_version>=1){const a=el("a",tr("خرید حجم","Buy traffic"),"node-select");a.href="/traffic";actions.append(a);}
 else actions.append(form("/my-stream/allocate",tr("انتخاب سرور","Select server"),"node",String(n.id),!n.selectable||!data.can_allocate));
 card.append(actions);return card;
}
function update(data){
 document.getElementById("online-count").textContent=number.format(data.nodes.filter(n=>n.online).length)+" / "+number.format(data.nodes.length);
 document.getElementById("available-count").textContent=number.format(data.nodes.filter(n=>n.selectable).length);
 document.getElementById("total-tx").textContent=num(data.summary.tx," kbps");document.getElementById("total-free").textContent=num(data.summary.free," kbps");
 document.getElementById("node-time").textContent=tr("آخرین دریافت: ","Updated: ")+clock.format(new Date());
 const auto=document.getElementById("auto-node");if(auto)auto.disabled=data.recommended===null||!data.can_allocate;
 const wanted=new Set(data.nodes.map(n=>n.id));for(const [id,entry] of cards)if(!wanted.has(id)){entry.element.remove();cards.delete(id);}
 const empty=root.querySelector(".node-empty");if(empty)empty.remove();
 if(!data.nodes.length){root.append(el("p",tr("هنوز نودی ثبت نشده است.","No nodes enrolled yet."),"node-empty"));return;}
 const sorted=[...data.nodes].sort((a,b)=>(b.selectable-a.selectable)||((a.load??Infinity)-(b.load??Infinity))||a.id-b.id);
 sorted.forEach((n,i)=>{const signature=JSON.stringify([n.id,n.name,n.is_master,n.traffic_mode,n.online,n.relay_ready,n.maintenance,n.full,n.quota_exhausted,n.assigned_elsewhere,n.upgrade_required,n.traffic_blocked,n.meter_version,n.selectable,num(n.load),kb(n.tx),kb(n.free_mbps),n.active_users,n.calibrated,n.cpu,n.ram,data.preferred===n.id,data.can_allocate]);let entry=cards.get(n.id);if(!entry||entry.signature!==signature){const element=renderCard(n,data);if(entry){const open=entry.element.querySelector('.node-host-metrics[open]');if(open){const next=element.querySelector('.node-host-metrics');if(next)next.open=true;}entry.element.replaceWith(element);}entry={signature,element};cards.set(n.id,entry);}if(root.children[i]!==entry.element)root.insertBefore(entry.element,root.children[i]||null);});
}
async function poll(){if(busy||document.hidden)return;busy=true;try{const r=await fetch("/api/nodes",{cache:"no-store",signal:AbortSignal.timeout(6000)});if(r.status===401){location.href="/login?notice=session_expired";return;}if(!r.ok)throw Error();update(await r.json());connectionFailed=false;window.DRestreamRecovered?.("nodes_connection");}catch{if(!connectionFailed){connectionFailed=true;window.DRestreamIncident?.("nodes_connection",tr("ارتباط با سرور برقرار نیست؛ وضعیت نمایش‌داده‌شده ممکن است قدیمی باشد.","Server connection unavailable; displayed status may be stale."));}document.getElementById("node-time").textContent=tr("ارتباط قطع شده؛ داده‌ها قدیمی‌اند","Connection lost; data is stale");for(const x of root.querySelectorAll("button"))x.disabled=true;const auto=document.getElementById("auto-node");if(auto)auto.disabled=true;for(const entry of cards.values())entry.signature="";}finally{busy=false;clearTimeout(timer);if(!document.hidden)timer=setTimeout(poll,10000);}}
document.addEventListener("visibilitychange",()=>{clearTimeout(timer);if(!document.hidden)poll();});poll();
