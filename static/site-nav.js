"use strict";
(() => {
  const menu=document.querySelector(".site-mobile-nav");
  if(!menu)return;
  const toggle=menu.querySelector("summary");
  menu.addEventListener("keydown",event=>{
    if(event.key==="Escape"&&menu.open){event.preventDefault();menu.open=false;toggle.focus();}
  });
  const wide=matchMedia("(min-width:1025px)");
  wide.addEventListener("change",()=>{if(wide.matches)menu.open=false;});
})();
