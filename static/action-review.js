(()=>{"use strict";
const dialog=document.querySelector("#action-review");if(!dialog)return;
const cancel=document.querySelector("#action-review-cancel"),confirm=document.querySelector("#action-review-confirm"),message=document.querySelector("#action-review-message");
let pending=null;const approved=new WeakSet();
function restore(){const item=pending;pending=null;if(item?.submitter?.isConnected)item.submitter.focus();}
cancel.addEventListener("click",()=>dialog.close());
dialog.addEventListener("close",restore);
dialog.addEventListener("keydown",e=>{if(e.key==="Enter"&&document.activeElement!==confirm){e.preventDefault();dialog.close();}});
confirm.addEventListener("click",()=>{const item=pending;if(!item)return;pending=null;dialog.close();if(!item.form.isConnected||!item.form.checkValidity())return;approved.add(item.form);try{item.form.requestSubmit(item.submitter||undefined)}finally{approved.delete(item.form)}});
document.addEventListener("submit",e=>{const form=e.target;if(!(form instanceof HTMLFormElement)||!form.dataset.review||e.defaultPrevented||!form.checkValidity()||approved.has(form))return;
e.preventDefault();e.stopImmediatePropagation();if(form.dataset.noticeBusy==="1"||pending)return;
let detail=form.dataset.review;if(form.hasAttribute("data-review-bulk")){const scope=form.elements.scope;const days=form.elements.days;const fallback=form.elements.fallback;detail+="\n"+scope.selectedOptions[0].textContent+" · "+days.value+" "+(document.documentElement.lang==="fa"?"روز":"days")+" · "+fallback.selectedOptions[0].textContent;}
pending={form,submitter:e.submitter};message.textContent=detail;dialog.showModal();cancel.focus();
},true);
document.addEventListener("input",e=>{if(pending&&e.target.form===pending.form)dialog.close()});
})();