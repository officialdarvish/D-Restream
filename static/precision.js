"use strict";
(() => {
 const clock=document.getElementById("workspace-clock");
 if(!clock)return;
 const fa=document.documentElement.lang==="fa";
 const format=new Intl.DateTimeFormat(fa?"fa-IR-u-ca-persian":"en-GB",{dateStyle:"medium",timeStyle:"short",timeZone:"Asia/Tehran"});
 function update(){const now=new Date();clock.textContent=format.format(now);clock.dateTime=now.toISOString();}
 update();setInterval(update,30000);
})();
