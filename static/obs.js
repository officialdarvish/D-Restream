"use strict";
const out=document.getElementById("obs-count"),state=document.getElementById("obs-state");
const labels={live:"LIVE",offline:"Offline",waiting:"Waiting",unconfigured:"API required",auth_error:"Check API",rate_limit:"Rate limited",busy:"Loading",unavailable:"Unavailable"};
async function refresh(){
 let next=60000;
 try{
  const r=await fetch(document.body.dataset.statusUrl,{cache:"no-store",signal:AbortSignal.timeout(16000)});
  if(r.status===404){out.textContent="—";state.textContent="Link revoked";return;}
  if(!r.ok)throw Error();
  const d=await r.json();out.textContent=Number.isSafeInteger(d.viewers)&&d.viewers>=0?new Intl.NumberFormat("en-US").format(d.viewers):"—";
  state.textContent=labels[d.state]||"Unavailable";if(d.state==="busy")next=10000;
 }catch{out.textContent="—";state.textContent="Unavailable";}
 setTimeout(refresh,next);
}refresh();