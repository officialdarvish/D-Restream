"use strict";
const b=document.getElementById("cluster-reveal"),k=document.getElementById("cluster-key"),msg=document.getElementById("cluster-copy-status"),fa=document.documentElement.lang==="fa";
if(b&&k)b.addEventListener("click",()=>{const show=k.type==="password";k.type=show?"text":"password";b.setAttribute("aria-pressed",String(show));b.textContent=show?(fa?"مخفی":"Hide"):(fa?"نمایش":"Show");});
for(const button of document.querySelectorAll("[data-copy]"))button.addEventListener("click",async()=>{
 const input=document.getElementById(button.dataset.copy);if(!input)return;
 try{await navigator.clipboard.writeText(input.value);if(msg)msg.textContent=fa?"کپی شد.":"Copied.";}
 catch{if(input.type==="password"){input.type="text";if(b){b.setAttribute("aria-pressed","true");b.textContent=fa?"مخفی":"Hide";}}input.focus();input.select();if(msg)msg.textContent=fa?"متن انتخاب شد؛ آن را دستی کپی کنید.":"Text selected; copy it manually.";window.DRestreamNotice?.(fa?"کپی خودکار ممکن نیست؛ متن را دستی کپی کنید.":"Automatic copy failed; copy the text manually.","clipboard");}
});
