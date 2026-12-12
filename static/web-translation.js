'use strict';
(async()=>{
 const lang=document.documentElement.lang;if(!['en','pt','de','fr'].includes(lang))return;
 const skip='script,style,code,pre,textarea,input,select,option,[contenteditable],#ng-community-track,#ng-status-shards,#ng-status-services,#command-grid,.account,.v14-personal,#ngc-wallet-template,.ngc-promo,.ng-news-item,.ng-audit-item,.cc-list,.sidebar-guild,.ngmap-title,.guild-identity';
 try{
  const r=await fetch(`/static/web-languages/${lang}.json`);if(!r.ok)return;const words=await r.json();
  const apply=()=>{for(const root of document.querySelectorAll('main,footer.ng-footer-modern,header.nav')){
   const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);let n;
   while(n=walker.nextNode()){if(n.parentElement?.closest(skip))continue;const raw=n.nodeValue,key=raw.trim().replace(/\s+/g,' ');if(Object.hasOwn(words,key)&&typeof words[key]==='string'&&words[key]!==key)n.nodeValue=raw.replace(raw.trim(),words[key]);}
   for(const el of root.querySelectorAll('[placeholder],[aria-label],[title]')){if(el.closest(skip)&&!el.matches('input[type=search]'))continue;for(const attr of ['placeholder','aria-label','title']){const v=el.getAttribute(attr);if(v&&Object.hasOwn(words,v)&&typeof words[v]==='string')el.setAttribute(attr,words[v]);}}
  }};apply();
  // Remote service only receives predefined catalog strings. Never send private data.
  const known=new Set(await fetch('/api/static-translation/catalog').then(r=>r.ok?r.json():[]).catch(()=>[]));
  const pending=new Set();const collect=()=>{for(const root of document.querySelectorAll('main,footer.ng-footer-modern,header.nav')){const w=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);let n;while(n=w.nextNode()){if(n.parentElement?.closest(skip))continue;const key=n.nodeValue.trim().replace(/\s+/g,' ');if(known.has(key)&&!Object.hasOwn(words,key))pending.add(key);}}};
  let runs=0;async function translate(){collect();if(!pending.size||runs>=12)return;runs++;const phrases=[...pending].slice(0,24);try{const res=await fetch('/api/static-translation',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({lang,mode:localStorage.getItem('nexus-web-translation-mode')==='soft'?'soft':'normal',phrases})});if(res.ok){const out=await res.json();for(const [key,value] of Object.entries(out)){if(typeof value==='string'&&value!==key){words[key]=value;pending.delete(key);}}apply();}}catch{}if(pending.size)setTimeout(translate,2200);}
  translate();let timer;new MutationObserver(()=>{clearTimeout(timer);timer=setTimeout(apply,120);}).observe(document.body,{childList:true,subtree:true});
 }catch{/* offline fallback */}
})();
