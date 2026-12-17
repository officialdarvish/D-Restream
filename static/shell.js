"use strict";
(()=>{const menu=document.getElementById("menu"),side=document.querySelector(".sidebar"),main=document.querySelector("main"),backdrop=document.querySelector(".mobile-sidebar-backdrop"),close=side?.querySelector(".mobile-sidebar-close"),mobile=matchMedia("(max-width:750px)"),desktop=matchMedia("(min-width:1001px)"),skip=document.querySelector(".skip-main"),toggle=document.querySelector("#desktop-sidebar-toggle"),layout=document.querySelector(".layout"),fa=document.documentElement.lang==="fa",tr=(a,b)=>fa?a:b;
let open=false,collapsed=false;try{collapsed=localStorage.getItem("dr-sidebar-collapsed")==="1"}catch{}
const focusables=()=>[...side.querySelectorAll('a[href],button:not([disabled]),input:not([type=hidden]):not([disabled]),[tabindex="0"]')].filter(e=>e.getClientRects().length);
function set(next,restore=true){
 if(!side||!main||!menu)return;
 const was=open,focusedInside=side.contains(document.activeElement);
 open=next&&mobile.matches;
 side.classList.toggle("open",open);menu.setAttribute("aria-expanded",String(open));
 document.documentElement.classList.toggle("sg-drawer-open",open);document.body.classList.toggle("sg-drawer-open",open);
 main.inert=open;if(skip)skip.inert=open;if(backdrop)backdrop.hidden=!open;side.inert=mobile.matches&&!open;
 if(open){side.setAttribute("role","dialog");side.setAttribute("aria-modal","true");side.setAttribute("aria-label",tr("منوی اصلی","Main menu"));close?.focus({preventScroll:true});}
 else{side.removeAttribute("role");side.removeAttribute("aria-modal");side.removeAttribute("aria-label");
   if(restore&&was){if(mobile.matches)menu.focus({preventScroll:true});else if(focusedInside)(side.querySelector('a[aria-current=page]')||side.querySelector('a[href]')||main).focus({preventScroll:true});}
 }
}
function apply(){const effective=desktop.matches&&collapsed;layout?.classList.toggle("sidebar-collapsed",effective);if(toggle){const label=effective?tr("باز کردن منو","Expand sidebar"):tr("جمع کردن منو","Collapse sidebar");toggle.setAttribute("aria-expanded",String(!effective));toggle.setAttribute("aria-label",label);toggle.title=label;toggle.textContent=effective?(fa?"‹":"›"):(fa?"›":"‹");}}
menu?.addEventListener("click",()=>set(!open));close?.addEventListener("click",()=>set(false));backdrop?.addEventListener("click",()=>set(false));side?.addEventListener("click",e=>{if(open&&e.target.closest("a[href]"))set(false,false)});
document.addEventListener("keydown",e=>{if(!open)return;if(e.key==="Escape"){e.preventDefault();set(false)}else if(e.key==="Tab"){const list=focusables(),first=list[0],last=list.at(-1);if(e.shiftKey&&(document.activeElement===first||!side.contains(document.activeElement))){e.preventDefault();last?.focus()}else if(!e.shiftKey&&(document.activeElement===last||!side.contains(document.activeElement))){e.preventDefault();first?.focus()}}});
mobile.addEventListener("change",()=>{const was=open;set(false,was);apply()});desktop.addEventListener("change",apply);window.addEventListener("pageshow",()=>{set(false,false);apply()});
toggle?.addEventListener("click",()=>{collapsed=!collapsed;apply();try{localStorage.setItem("dr-sidebar-collapsed",collapsed?"1":"0")}catch{}});
skip?.addEventListener("click",()=>main?.focus());set(false,false);apply();
})();
document.querySelectorAll("main form input:not([type=hidden]):not([type=checkbox]):not([readonly]),main form select,main form textarea").forEach(i=>{const check=()=>{const val=i.value.trim();i.classList.toggle("field-valid",!!val&&i.checkValidity());i.classList.toggle("field-invalid",!!val&&!i.checkValidity());};i.addEventListener("input",check);i.addEventListener("change",check);i.addEventListener("blur",check);});

;(()=>{const fa=document.documentElement.lang==="fa";for(const b of document.querySelectorAll("[data-cancel-destination]"))b.addEventListener("click",()=>{const form=b.form,details=b.closest("details");if(!form||!details)return;const fields=[...form.querySelectorAll("input:not([type=hidden]),select")];const dirty=fields.some(x=>x.tagName==="SELECT"?x.selectedOptions[0]&&!x.selectedOptions[0].defaultSelected:!!x.value);if(dirty&&!window.confirm(fa?"تغییرات ذخیره‌نشده کنار گذاشته شود؟":"Discard unsaved changes?"))return;form.reset();for(const field of fields){field.classList.remove("field-valid","field-invalid");field.removeAttribute("aria-invalid");field.dispatchEvent(new Event("change",{bubbles:true}));}details.open=false;details.querySelector("summary")?.focus();})})();
