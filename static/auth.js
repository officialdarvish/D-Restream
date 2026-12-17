"use strict";
const fa=document.documentElement.lang==="fa", tr=(a,b)=>fa?a:b;
function bindAuth(card){
const life=new AbortController();
const form=card.querySelector(".auth-form"), register=form.dataset.mode==="register";
const username=document.getElementById("username"), status=document.getElementById("username-status"), mark=document.getElementById("username-mark");
const pass=document.getElementById("password"), confirm=document.getElementById("confirm");
function state(input,valid){if(input===username&&status){status.dataset.state=valid===true?"valid":valid===false?"invalid":"neutral";}input.classList.toggle("field-valid",valid===true);input.classList.toggle("field-invalid",valid===false);if(valid===false)input.setAttribute("aria-invalid","true");else input.removeAttribute("aria-invalid");}
function check(input){if(!register){state(input,null);return;}if(!input.value){state(input,null);return;}let ok=input.checkValidity()&&input.value.trim().length>0;if(input.type==="email")ok=ok&&/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(input.value);if(input===confirm)ok=ok&&input.value===pass.value;state(input,ok);}
document.querySelectorAll("[data-reveal]").forEach(b=>b.addEventListener("click",()=>{const input=document.getElementById(b.dataset.reveal),show=input.type==="password";input.type=show?"text":"password";b.setAttribute("aria-pressed",String(show));b.setAttribute("aria-label",b.dataset.reveal==="confirm"?(show?tr("مخفی کردن تکرار رمز","Hide password confirmation"):tr("نمایش تکرار رمز","Show password confirmation")):(show?tr("مخفی کردن رمز عبور","Hide password"):tr("نمایش رمز عبور","Show password")));}));
let timer, controller, seq=0;
const validUsername=v=>/^[A-Za-z][A-Za-z0-9_]{2,23}$/.test(v)&&! /^(admin|darvish|user_[0-9]+)$/i.test(v);
function usernameCheck(){clearTimeout(timer);controller?.abort();const id=++seq,value=username.value.trim();mark.textContent="";
 if(!value){state(username,null);status.textContent=tr("3 تا 24 نویسه؛ شروع با حرف انگلیسی.","3–24 characters; start with an English letter.");return;}
 if(!validUsername(value)||value!==username.value){state(username,false);mark.textContent="×";status.textContent=tr("نام کاربری نامعتبر یا رزروشده است.","Invalid or reserved username.");return;}
 state(username,null);status.dataset.state="pending";status.textContent=tr("در حال بررسی…","Checking…");
 timer=setTimeout(async()=>{const ctrl=new AbortController();controller=ctrl;const timeout=setTimeout(()=>ctrl.abort(),4500);try{const body=new URLSearchParams({username:value,csrf:form.elements.csrf.value});const response=await fetch("/api/auth/check-username",{method:"POST",body,cache:"no-store",signal:ctrl.signal});if(!response.ok)throw Error();const data=await response.json();if(id!==seq)return;window.DRestreamRecovered?.("username_check");const ok=data.valid===true&&data.available===true;state(username,ok);mark.textContent=ok?"✓":"×";status.textContent=ok?tr("نام کاربری آزاد است.","Username available."):tr("نام کاربری در دسترس نیست.","Username unavailable.");}catch{if(id===seq){state(username,null);status.textContent=tr("بررسی موقتاً ممکن نیست؛ هنگام ثبت‌نام دوباره بررسی می‌شود.","Check unavailable; registration will verify again.");window.DRestreamIncident?.("username_check",status.textContent);}}finally{clearTimeout(timeout);}},400);
}
if(register){username.addEventListener("input",usernameCheck);if(username.value)usernameCheck();}
for(const input of form.querySelectorAll("input:not([type=hidden]):not([type=checkbox]),select")){if((register&&input===username)||input.closest("#birth-fields"))continue;const validate=()=>{check(input);if(input===pass&&confirm&&confirm.value)check(confirm);};input.addEventListener("input",validate);input.addEventListener("change",validate);input.addEventListener("blur",validate);}
// Advisory local-only strength feedback; the server's 12-character rule is unchanged.
const strength=document.getElementById("password-strength"),strengthLabel=document.getElementById("password-strength-label"),confirmStatus=document.getElementById("confirm-status");
function updatePasswordUI(){
 if(!strength)return;
 const value=pass.value;
 let score=0;
 if(value){const variety=[/[a-z]/.test(value),/[A-Z]/.test(value),/[0-9]/.test(value),/[^A-Za-z0-9]/.test(value)].filter(Boolean).length;
  score=value.length<12?1:value.length>=20&&new Set(value).size>=8?4:value.length>=15&&new Set(value).size>=7?3:variety>=3&&new Set(value).size>=7?3:2;
  if(new Set(value).size<5||/^(.{1,4})\1+$/.test(value))score=1;
 }
 strength.dataset.score=String(score);
 strengthLabel.textContent=[tr("وارد نشده","Not entered"),tr("ضعیف","Weak"),tr("متوسط","Fair"),tr("خوب","Good"),tr("قوی‌تر","Stronger")][score];
 if(confirmStatus&&confirm){const same=confirm.value&&confirm.value===value;confirmStatus.dataset.state=confirm.value?(same&&confirm.checkValidity()?"valid":"invalid"):"neutral";confirmStatus.textContent=!confirm.value?"":same?(confirm.checkValidity()?tr("رمزها یکسان هستند.","Passwords match."):tr("حداقل 12 نویسه لازم است.","At least 12 characters required.")):tr("رمزها یکسان نیستند.","Passwords do not match.");}
}
if(register){[pass,confirm].forEach(i=>{i.addEventListener("input",updatePasswordUI);i.addEventListener("change",updatePasswordUI);});window.addEventListener("pageshow",updatePasswordUI,{signal:life.signal});updatePasswordUI();}
const dates=document.getElementById("birth-fields");
if(dates){
 const y=document.getElementById("birth-year"),m=document.getElementById("birth-month"),d=document.getElementById("birth-day");
 const fields=[y,m,d];
 function update(){
  const month=Number(m.value), leap=y.selectedOptions[0]?.dataset.leap==="1";
  let max=31;
  if(month&&y.value)max=dates.dataset.calendar==="jalali"?(month<=6?31:month<=11?30:leap?30:29):[31,leap?29:28,31,30,31,30,31,31,30,31,30,31][month-1];
  if(Number(d.value)>max)d.value="";
  for(const opt of d.options){if(opt.value){opt.disabled=Number(opt.value)>max;opt.hidden=opt.disabled;}}
  // Recalculate all three states on every change, including placeholder resets.
  fields.forEach(i=>state(i,i.value&&i.checkValidity()?true:null));
  if(!fields.every(i=>i.value))return;
  try{
   const parts=new Intl.DateTimeFormat(fa?"fa-IR-u-ca-persian-nu-latn":"en-GB-u-ca-gregory-nu-latn",{year:"numeric",month:"numeric",day:"numeric"}).formatToParts(new Date());
   const get=k=>Number(parts.find(p=>p.type===k).value);
   const chosen=Number(y.value)*10000+month*100+Number(d.value), today=get("year")*10000+get("month")*100+get("day");
   const ok=chosen<today&&Number(d.value)<=max&&fields.every(i=>i.checkValidity());
   fields.forEach(i=>state(i,ok));
  }catch{fields.forEach(check);}
 }
 fields.forEach(i=>{i.addEventListener("change",update);i.addEventListener("input",update);});
 window.addEventListener("pageshow",update,{signal:life.signal});update();
}
if(form.dataset.authFailed==="1"){state(username,false);state(pass,false);for(const field of [username,pass])field.setAttribute("aria-describedby",[field.getAttribute("aria-describedby"),"auth-error-detail"].filter(Boolean).join(" "));}
// Retire only feedback from the previous attempt. Fresh server responses render fresh alerts.
function clearAttempt(){
 for(const alert of card.querySelectorAll('[data-auth-attempt-error]')){
   if(alert.matches('.auth-alert-error'))window.DRestreamRecovered?.('inline:'+alert.textContent.trim());
   alert.remove();
 }
 for(const field of [form,username,pass,confirm].filter(Boolean)){
   const ids=(field.getAttribute('aria-describedby')||'').split(/\s+/).filter(id=>id&&id!=='auth-error-detail');
   if(ids.length)field.setAttribute('aria-describedby',ids.join(' '));else field.removeAttribute('aria-describedby');
 }
 if(form.dataset.authFailed==='1'){form.dataset.authFailed='0';state(username,null);state(pass,null);}
}
function onEdit(event){
 const field=event.target;
 if(!field.matches('input:not([type=hidden]),select'))return;
 if(register||field===username||field===pass)clearAttempt();
 if(register&&pass.value===confirm.value)window.DRestreamRecovered?.('auth_validation');
 if([...form.elements].every(el=>!el.willValidate||el.validity.valid))window.DRestreamRecovered?.('validation');
}
form.addEventListener('input',onEdit,{signal:life.signal});
form.addEventListener('change',onEdit,{signal:life.signal});
form.addEventListener("submit",e=>{if(register&&(!validUsername(username.value)||username.classList.contains("field-invalid")||pass.value!==confirm.value||dates?.querySelector(".field-invalid"))){e.preventDefault();if(pass.value!==confirm.value)state(confirm,false);form.querySelector(".field-invalid")?.focus();window.DRestreamNotice?.(pass.value!==confirm.value?tr("رمز عبور و تکرار آن یکسان نیستند.","Passwords do not match."):tr("اطلاعات ثبت‌نام را بررسی کنید.","Check your registration details."),"auth_validation");}});

return ()=>{clearAttempt();window.DRestreamRecovered?.("auth_validation");window.DRestreamRecovered?.("validation");window.DRestreamRecovered?.("username_check");life.abort();clearTimeout(timer);controller?.abort();++seq;};
}
let currentCard=document.querySelector(".auth-card");
let unbind=bindAuth(currentCard);
function switchMode(mode,href,push){
 if(!["login","register"].includes(mode)||currentCard.querySelector(".auth-form").dataset.mode===mode)return;
 const template=document.getElementById("auth-"+mode+"-template");
 if(!template)return;
 const fresh=template.content.firstElementChild.cloneNode(true);
 unbind();
 // The detached form may contain credentials; clear them before discarding.
 currentCard.querySelectorAll("input[type=password],input[name=password],input[name=confirm]").forEach(input=>{input.value="";});
 currentCard.replaceWith(fresh);currentCard=fresh;unbind=bindAuth(currentCard);
 if(push)history.pushState({authMode:mode},"",href);
 document.title="Service Gaming · "+tr(mode==="login"?"ورود":"ثبت‌نام",mode==="login"?"Sign in":"Register");
 const selected=currentCard.querySelector(".auth-tabs a.active");if(selected)selected.focus({preventScroll:true});
}
document.addEventListener("click",event=>{
 const anchor=event.target.closest(".auth-tabs a,.auth-alt a");
 if(!anchor||event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
 const url=new URL(anchor.href,location.href);
 if(url.origin!==location.origin||!["/login","/register"].includes(url.pathname)||url.searchParams.get("lang")!==document.documentElement.lang)return;
 event.preventDefault();switchMode(url.pathname.slice(1),url.href,true);
});
window.addEventListener("popstate",()=>{const mode=location.pathname.slice(1);if(mode==="login"||mode==="register")switchMode(mode,location.href,false);});
