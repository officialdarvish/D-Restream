"use strict";
(() => {
  const fa=document.documentElement.lang==="fa";
  const tr=(a,b)=>fa?a:b;
  for(const form of document.querySelectorAll("[data-package-editor]")){
    const boxes=[...form.querySelectorAll('input[name="nodes"]')],count=form.querySelector("[data-selected-count]");
    const actions=form.querySelector("[data-select-actions]"),sale=form.elements.namedItem("enabled");
    const update=()=>{count.textContent=String(boxes.filter(b=>b.checked).length);};
    if(actions){actions.hidden=false;actions.addEventListener("click",event=>{const b=event.target.closest("[data-select]");if(!b)return;for(const box of boxes)box.checked=b.dataset.select==="all";update();});}
    for(const box of boxes)box.addEventListener("change",update);
    form.addEventListener("reset",()=>queueMicrotask(update));
    form.addEventListener("submit",event=>{
      if(!sale.checked||boxes.some(b=>b.checked))return;
      event.preventDefault();
      event.stopImmediatePropagation();
      window.DRestreamNotice?.(tr("برای فروش فعال حداقل یک سرور انتخاب کنید.","Select at least one server to enable sales."),"traffic_package_invalid");
      (boxes[0]||sale).focus();
    },true);
    update();
  }
  for(const card of document.querySelectorAll(".tm-card")){
    const details=card.querySelector(".tm-edit"),trigger=card.querySelector("[data-edit-trigger]"),cancel=details.querySelector("[data-cancel-edit]");
    const summary=details.querySelector("summary"),form=details.querySelector("form");
    trigger.hidden=false;cancel.hidden=false;summary.hidden=true;
    const sync=()=>trigger.setAttribute("aria-expanded",String(details.open));
    details.addEventListener("toggle",sync);
    trigger.addEventListener("click",()=>{details.open=!details.open;sync();if(details.open)form.elements.namedItem("gb").focus({preventScroll:true});});
    cancel.addEventListener("click",()=>{form.reset();details.open=false;sync();trigger.focus({preventScroll:true});});
    sync();
  }
})();