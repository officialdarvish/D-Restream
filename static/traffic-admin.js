"use strict";
(() => {
  for(const form of document.querySelectorAll("[data-package-editor]")){
    const boxes=[...form.querySelectorAll('input[name="nodes"]')],count=form.querySelector("[data-selected-count]");
    const actions=form.querySelector("[data-select-actions]");
    const update=()=>{count.textContent=String(boxes.filter(b=>b.checked).length);};
    if(actions){actions.hidden=false;actions.addEventListener("click",event=>{const b=event.target.closest("[data-select]");if(!b)return;for(const box of boxes)box.checked=b.dataset.select==="all";update();});}
    for(const box of boxes)box.addEventListener("change",update);
    update();
  }
})();