'use strict';
(()=>{
 const root=document.documentElement,version=root.dataset.oceanTerms;
 if(version){try{if(localStorage.getItem('nexusguard.ocean.terms.'+version)!=='accepted')root.classList.add('ocean-entry-pending');}catch{root.classList.add('ocean-entry-pending');}}
 function init(){
 root.classList.remove('ocean-entry-pending');
 const dialog=document.getElementById('ocean-entry');
 if(!dialog||typeof dialog.showModal!=='function')return;
 const key='nexusguard.ocean.terms.'+dialog.dataset.termsVersion;
 const accepted=()=>{try{return localStorage.getItem(key)==='accepted';}catch{return false;}};
 if(accepted())return;
 const scroll=document.getElementById('ocean-entry-scroll'),accept=document.getElementById('ocean-entry-accept'),down=document.getElementById('ocean-entry-down'),hint=document.getElementById('ocean-entry-hint');
 const progress=document.getElementById('ocean-entry-progress');
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 let ready=false,closing=false;
 function check(){if(closing)return;const max=Math.max(0,scroll.scrollHeight-scroll.clientHeight);if(progress)progress.value=max?Math.min(100,Math.max(0,scroll.scrollTop/max*100)):100; if(max-scroll.scrollTop<=3){ready=true;accept.disabled=false;hint.textContent=hint.dataset.ready;dialog.classList.add('ocean-ready');}}
 function advance(){scroll.scrollBy({top:Math.max(100,scroll.clientHeight*.8),behavior:reduced.matches?'instant':'smooth'});}
 function finish(){if(!ready||closing)return;closing=true;try{localStorage.setItem(key,'accepted');}catch{}dialog.classList.add('ocean-exit');const done=()=>{dialog.close();document.documentElement.classList.remove('ocean-entry-open');document.querySelector('.site')?.classList.add('ocean-reveal');};if(reduced.matches)done();else setTimeout(done,650);}
 scroll.addEventListener('scroll',check,{passive:true});down.addEventListener('click',advance);accept.addEventListener('click',finish);
 dialog.addEventListener('cancel',e=>e.preventDefault());
 dialog.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.repeat&&!e.target.closest('a')&&(ready||e.target!==down)){e.preventDefault();finish();}else if(e.target!==scroll&&!e.target.closest('a')&&['ArrowDown','PageDown','End','ArrowUp','PageUp','Home'].includes(e.key)){e.preventDefault();const step=scroll.clientHeight*.8;scroll.scrollBy({top:e.key==='End'?scroll.scrollHeight:e.key==='Home'?-scroll.scrollHeight:['ArrowUp','PageUp'].includes(e.key)?-step:step,behavior:reduced.matches?'instant':'smooth'});}});
 try{dialog.showModal();document.documentElement.classList.add('ocean-entry-open');scroll.focus({preventScroll:true});requestAnimationFrame(check);window.addEventListener('resize',check,{passive:true});}catch{document.documentElement.classList.remove('ocean-entry-open');}
}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})();
// Build a table of contents from the existing legal headings, without changing their text.
(()=>{function initLegal(){const page=document.querySelector('.legal-v12'),copy=page?.querySelector('.ocean-legal-copy');if(!copy)return;const headings=[...copy.querySelectorAll(':scope > h2')];if(!headings.length)return;const nav=document.createElement('nav');nav.className='ocean-legal-toc card';nav.setAttribute('aria-label',document.documentElement.lang==='es'?'Tabla de contenido':'Contents');const title=document.createElement('strong');title.textContent=nav.getAttribute('aria-label');nav.append(title);headings.forEach((h,i)=>{h.id='legal-section-'+(i+1);const a=document.createElement('a');a.href='#'+h.id;a.textContent=h.textContent;nav.append(a);});copy.before(nav);}if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',initLegal,{once:true});else initLegal();})();
