"use strict";
(() => {
  const fa=document.documentElement.lang==="fa",tr=(a,b)=>fa?a:b;
  const host=document.querySelector("[data-edit-host]");
  let active=null;
  for(const form of document.querySelectorAll("[data-package-editor]")){
    const boxes=[...form.querySelectorAll('input[name="nodes"]')],count=form.querySelector("[data-selected-count]");
    const actions=form.querySelector("[data-select-actions]"),sale=form.elements.namedItem("enabled"),picker=form.querySelector("[data-node-picker]"),chips=form.querySelector("[data-selected-chips]");
    const update=()=>{
      const selected=boxes.filter(b=>b.checked);count.textContent=String(selected.length);chips.replaceChildren();
      for(const b of selected.slice(0,2)){const chip=document.createElement("span");chip.dir="auto";chip.textContent=b.closest("label").querySelector("strong").textContent;chips.append(chip);}
      if(selected.length>2){const chip=document.createElement("span");chip.dir="ltr";chip.textContent="+"+(selected.length-2);chips.append(chip);}
      if(!selected.length){const empty=document.createElement("small");empty.textContent=tr("انتخاب سرورها","Select servers");chips.append(empty);}
    };
    if(actions){actions.hidden=false;actions.addEventListener("click",event=>{const b=event.target.closest("[data-select]");if(!b)return;for(const box of boxes)box.checked=b.dataset.select==="all";update();});}
    for(const box of boxes)box.addEventListener("change",update);
    form.addEventListener("reset",()=>queueMicrotask(update));
    form.addEventListener("submit",event=>{
      if(!sale.checked||boxes.some(b=>b.checked))return;
      event.preventDefault();event.stopImmediatePropagation();
      window.DRestreamNotice?.(tr("برای فروش فعال حداقل یک سرور انتخاب کنید.","Select at least one server to enable sales."),"traffic_package_invalid");
      if(boxes.length)picker.open=true;(boxes[0]||sale).focus();
    },true);
    document.addEventListener("click",event=>{if(picker.open&&!form.contains(event.target))picker.open=false;});
    picker.addEventListener("keydown",event=>{if(event.key==="Escape"){picker.open=false;picker.querySelector("summary").focus();event.stopPropagation();}});
    update();
  }
  function closeEditor(){
    if(!active)return;
    const {card,details,trigger,form}=active;
    form.reset();details.querySelector("[data-node-picker]").open=false;details.open=false;card.append(details);
    trigger.setAttribute("aria-expanded","false");host.hidden=true;active=null;trigger.focus({preventScroll:true});
  }
  for(const card of document.querySelectorAll(".tm-card")){
    const details=card.querySelector(".tm-edit"),trigger=card.querySelector("[data-edit-trigger]"),cancel=details.querySelector("[data-cancel-edit]");
    const summary=details.querySelector("summary"),form=details.querySelector("form");
    trigger.hidden=false;cancel.hidden=false;summary.hidden=true;
    trigger.addEventListener("click",()=>{
      if(active?.card===card){closeEditor();return;}
      if(active){if(!window.confirm(tr("تغییرات ذخیره‌نشده بسته قبلی کنار گذاشته شود؟","Discard unsaved changes in the previous editor?")))return;closeEditor();}
      active={card,details,trigger,form};host.hidden=false;host.append(details);details.open=true;trigger.setAttribute("aria-expanded","true");
      host.scrollIntoView({block:"nearest"});form.elements.namedItem("gb").focus({preventScroll:true});
    });
    cancel.addEventListener("click",closeEditor);
  }
})();