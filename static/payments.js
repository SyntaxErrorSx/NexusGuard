(()=>{'use strict';
const q=(s,r=document)=>r.querySelector(s),csrf=q('meta[name="csrf-token"]')?.content;
const el=(t,v,cls)=>{const n=document.createElement(t);if(v!=null)n.textContent=v;if(cls)n.className=cls;return n;};
const btn=(t,fn)=>{const b=el('button',t,'btn small');b.type='button';b.addEventListener('click',fn);return b;};
const link=(t,u)=>{const a=el('a',t,'btn small');a.href=u;a.rel='noopener noreferrer';if(u.startsWith('https://'))a.target='_blank';return a;};
const money=c=>`${(c/100).toFixed(2)} US$`;
async function api(p,endpoint='/api/payments'){const r=await fetch(endpoint,p?{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(p)}:{credentials:'same-origin'});let d;try{d=await r.json()}catch{throw Error('No se pudo consultar. Recarga la página.');}if(!r.ok)throw Error(d.error||'No se pudo completar');return d;}window.ngPayments=api;
const out=q('#ngp-status');const note=t=>{const local=q('#ngp-chat-status'),thread=q('#ngp-thread');if(local&&thread&&!thread.hidden){local.textContent=t;if(out)out.textContent='';}else{if(local)local.textContent='';if(out)out.textContent=t;}};
// Stable hover geometry + continuous motion, without inline styles (strict CSP).
const productMotion=matchMedia('(prefers-reduced-motion: reduce)');
if(typeof Element.prototype.animate==='function'){
  for(const card of document.querySelectorAll('.ngc-product:not(form)')){
    // The grid item stays still while its visual child tilts. Pointer events on
    // links/buttons remain native, even when the card moves at the edges.
    const surface=document.createElement('div');
    surface.className='ngc-tilt-surface';
    card.before(surface);surface.append(card);
    card.classList.add('ngc-tilt-card');
    let animation=null,frame=0,last=0,inside=false;
    let x=0,y=0,lift=0,tx=0,ty=0,tl=0;
    const clamp=(v,min,max)=>Math.max(min,Math.min(max,v));
    const transform=()=>`perspective(850px) rotateX(${x.toFixed(3)}deg) rotateY(${y.toFixed(3)}deg) translateY(${lift.toFixed(3)}px)`;
    function stop(){
      if(frame)cancelAnimationFrame(frame);
      frame=0;last=0;inside=false;x=y=lift=tx=ty=tl=0;
      if(animation){animation.cancel();animation=null;}
    }
    function tick(now){
      frame=0;
      if(productMotion.matches||document.hidden){stop();return;}
      const dt=last?clamp(now-last,1,50):16.7;last=now;
      const a=1-Math.exp(-dt/70);
      x+=(tx-x)*a;y+=(ty-y)*a;lift+=(tl-lift)*a;
      const settled=Math.abs(tx-x)<.015&&Math.abs(ty-y)<.015&&Math.abs(tl-lift)<.015;
      if(settled){x=tx;y=ty;lift=tl;}
      if(settled&&!inside){stop();return;}
      const value=transform(),keys=[{transform:value},{transform:value}];
      if(!animation){animation=card.animate(keys,{duration:1,fill:'both'});animation.pause();animation.currentTime=0;}
      else animation.effect.setKeyframes(keys);
      if(!settled)frame=requestAnimationFrame(tick);else last=0;
    }
    function schedule(){if(!frame)frame=requestAnimationFrame(tick);}
    function move(e){
      if(productMotion.matches||e.pointerType==='touch')return;
      const r=surface.getBoundingClientRect();
      if(!r.width||!r.height)return;
      inside=true;
      tx=-clamp((e.clientY-r.top)/r.height-.5,-.5,.5)*5;
      ty=clamp((e.clientX-r.left)/r.width-.5,-.5,.5)*5;
      tl=-3;schedule();
    }
    function leave(){inside=false;tx=ty=tl=0;schedule();}
    surface.addEventListener('pointerenter',move);
    surface.addEventListener('pointermove',move,{passive:true});
    surface.addEventListener('pointerleave',leave);
    surface.addEventListener('pointercancel',leave);
    productMotion.addEventListener('change',()=>{if(productMotion.matches)stop();});
    window.addEventListener('blur',stop);
    document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();});
  }
}
const checkout=q('#ngp-checkout');if(checkout){const f=q('#ngp-order'),months=q('[name=months]',f);const total=()=>q('#ngp-total').textContent=money(Number(checkout.dataset.price)*Number(months?.value||1));months?.addEventListener('change',total);total();const guild=q('#ngp-guild');if(guild)api(null,'/api/commerce').then(d=>{for(const g of d.guilds)guild.add(new Option(g.name,g.id));}).catch(e=>note(e.message));f.addEventListener('submit',async e=>{e.preventDefault();const b=q('button[type=submit]',f),d=new FormData(f),route=String(d.get('route')||'');if(!route)return;b.disabled=true;try{const r=await api({action:'order',key:checkout.dataset.product,gift:checkout.dataset.gift==='1',months:Number(d.get('months')||1),guilds:d.get('guild')?[d.get('guild')]:[],route:route.startsWith('web:')?'web':route,payment_method:route.split(':')[1]||''});if(route==='stripe'){try{const c=await api({action:'checkout',id:r.id},'/api/commerce');location.assign(c.url);}catch(e){note(e.message+' · Continúa el pago desde tu cartera.');}return;}if(route==='discord'){try{const t=await api({action:'ticket',id:r.id});location.assign(t.url);return;}catch(e){location.assign('/pagos-soporte?pedido='+encodeURIComponent(r.id));return;}}location.assign('/pagos-soporte?pedido='+encodeURIComponent(r.id));}catch(e){note(e.message);}finally{b.disabled=false;}});}
const admin=q('#ngp-admin');if(admin){const f=q('#ngp-settings'),host=q('#ngp-methods');function add(m={}){if(host.children.length>=8)return;const card=el('div',null,'ngc-line ngc-form');const field=(name,title,value)=>{const l=el('label',title),i=el('input');i.name=name;i.value=value||'';l.append(i);card.append(l);return i;};const id=field('id','Identificador (ej. paypal)',m.id);id.required=true;id.pattern=String.raw`[a-z0-9_\-]{1,32}`;field('name','Nombre visible',m.name).required=true;field('details','Instrucciones / cuenta de destino',m.details).required=true;field('url','Enlace HTTPS (opcional)',m.url).type='url';const l=el('label','Disponible'),i=el('input');i.type='checkbox';i.name='enabled';i.checked=m.enabled!==false;l.prepend(i);card.append(l,btn('Quitar método',()=>card.remove()));host.append(card);}api({action:'settings'}).then(d=>{for(const k of ['guild','category','staff_role'])f.elements[k].value=d[k]||'';for(const m of d.methods)add(m);}).catch(e=>note(e.message));q('#ngp-add').addEventListener('click',()=>add());f.addEventListener('submit',async e=>{e.preventDefault();try{const d=new FormData(f),methods=[...host.children].map(c=>Object.fromEntries(['id','name','details','url','enabled'].map(k=>[k,k==='enabled'?q(`[name=${k}]`,c).checked:q(`[name=${k}]`,c).value])));await api({action:'save_settings',guild:d.get('guild'),category:d.get('category'),staff_role:d.get('staff_role'),methods});note('Métodos de pago guardados.');}catch(e){note(e.message);}});}
const support=q('#ngp-support');if(support){
  const f=q('#ngp-message'),chat=q('#ngp-chat'),detail=q('#ngp-detail'),review=q('#ngp-review'),list=q('#ngp-list'),workspace=q('#ngp-workspace'),modal=q('#ngp-confirm'),imageModal=q('#ngp-image-dialog');
  const statusName=s=>({pending:'Pendiente',paid:'Pagado',completed:'Completado',fulfilled:'Completado',cancelled:'Rechazado / cancelado'}[s]||s);
  let id=new URLSearchParams(location.search).get('pedido'),staff=false,owner=false,viewer='',busy=false,loading=false,queued=false,revision='',rows=[],filter='all',current=null,epoch=0,nonce=null,listKey='',renderedKey='';
  const localDate=t=>t?new Date(t*1000).toLocaleString('es',{dateStyle:'short',timeStyle:'short'}):'';
  const connection=(t,state)=>{const x=q('#ngp-connection');x.textContent=t;x.dataset.state=state;};
  function confirmAction(title,text,ok='Confirmar',danger=false){return new Promise(resolve=>{q('#ngp-confirm-title').textContent=title;q('#ngp-confirm-text').textContent=text;const b=q('#ngp-confirm-ok');b.textContent=ok;b.classList.toggle('ngp-danger-solid',danger);modal.returnValue='cancel';modal.addEventListener('close',()=>resolve(modal.returnValue==='ok'),{once:true});modal.showModal();});}
  function nearBottom(){return chat.scrollHeight-chat.scrollTop-chat.clientHeight<100;}
  function bottom(){chat.scrollTop=chat.scrollHeight;q('#ngp-new').hidden=true;}
  chat.addEventListener('scroll',()=>{if(nearBottom())q('#ngp-new').hidden=true;});q('#ngp-new').addEventListener('click',bottom);
  const draft=()=>!!(f.elements.text.value.trim()||f.elements.link.value.trim()||f.elements.image.files.length);
  const updateFile=()=>{q('#ngp-file-name').textContent=f.elements.image.files[0]?.name||'';q('#ngp-file-remove').hidden=!f.elements.image.files.length;};
  function resetForm(){f.reset();updateFile();nonce=null;q('#ngp-link-row').hidden=true;q('#ngp-link-toggle').setAttribute('aria-expanded','false');}
  function showEmpty(){q('#ngp-empty').hidden=false;q('#ngp-thread').hidden=true;workspace.classList.remove('ngp-has-thread');current=null;revision='';renderedKey='';chat.replaceChildren();}
  async function select(next){if(busy||next===id)return;if(draft()&&!(await confirmAction('Descartar borrador','El mensaje que estás escribiendo todavía no se ha enviado.','Descartar',true)))return;resetForm();id=next;epoch++;revision='';renderedKey='';current=null;showEmpty();if(id){workspace.classList.add('ngp-has-thread');q('#ngp-empty').querySelector('p').textContent='Cargando conversación…';}else q('#ngp-empty').querySelector('p').textContent='Selecciona una solicitud para conversar con el equipo.';history.replaceState(null,'',id?'/pagos-soporte?pedido='+encodeURIComponent(id):'/pagos-soporte');renderList(true);load();}
  const context=q('#ngp-context');let contextOrder=null,contextAnchor=null;
  function closeContext(focus=false){context.hidden=true;contextOrder=null;if(focus)contextAnchor?.focus();contextAnchor=null;}
  function openContext(o,x,y,anchor){if(!owner||busy)return;contextOrder=o;contextAnchor=anchor;context.hidden=false;q('#ngp-context-archive').hidden=!!o.inbox_archived;q('#ngp-context-restore').hidden=!o.inbox_archived;const bounds=context.getBoundingClientRect();context.style.left=Math.max(8,Math.min(x,innerWidth-bounds.width-8))+'px';context.style.top=Math.max(8,Math.min(y,innerHeight-bounds.height-8))+'px';q(o.inbox_archived?'#ngp-context-restore':'#ngp-context-archive').focus();}
  function menuAt(o,anchor){const r=anchor.getBoundingClientRect();openContext(o,r.right-220,r.bottom+4,anchor);}
  document.addEventListener('pointerdown',e=>{if(!context.hidden&&!context.contains(e.target))closeContext();});
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!context.hidden){e.preventDefault();closeContext(true);}});
  window.addEventListener('resize',()=>closeContext());window.addEventListener('scroll',()=>closeContext(),true);
  async function chatAction(op,o){if(!o||!owner||busy)return;closeContext();const title=op==='archive_chat'?'Archivar conversación':op==='restore_chat'?'Restaurar conversación':'Eliminar conversación completa';const text=op==='archive_chat'?'Se retirará de la bandeja activa del equipo de pagos sin borrar mensajes. Puedes recuperarla en Archivados. Si el comprador escribe, regresará a la bandeja.':op==='restore_chat'?'La conversación volverá a la bandeja activa.':'Se eliminarán mensajes, enlaces y capturas de ambas partes y el chat desaparecerá de la bandeja. El pedido, el saldo y los productos se conservan.'+(o.status==='pending'?' El pedido sigue pendiente y podrás revisarlo en Commerce Control.':'');if(await confirmAction(title,text,op==='delete_chat'?'Eliminar chat':op==='restore_chat'?'Restaurar':'Archivar',op==='delete_chat'))await run({action:op,id:o.id,confirmed:true});}
  for(const [selector,op] of [['#ngp-context-archive','archive_chat'],['#ngp-context-restore','restore_chat'],['#ngp-context-delete','delete_chat']])q(selector).addEventListener('click',()=>chatAction(op,contextOrder));
  q('#ngp-thread-menu').addEventListener('click',e=>{if(current)menuAt({id:current.id,status:current.status,inbox_archived:!!current.case?.inbox_archived},e.currentTarget);});
  function renderList(force=false){const term=q('#ngp-search').value.trim().toLowerCase(),key=JSON.stringify([rows,id,filter,term,owner]);if(!force&&key===listKey)return;listKey=key;closeContext();list.replaceChildren();const filtered=rows.filter(o=>(filter==='archived'?o.inbox_archived:!o.inbox_archived&&(filter==='all'||(filter==='pending'?o.status==='pending':o.status!=='pending')))&&[o.product,o.id,o.buyer].some(v=>String(v).toLowerCase().includes(term)));q('#ngp-count').textContent=String(rows.filter(o=>!o.inbox_archived).length);for(const o of filtered){const wrap=el('div',null,'ngp-order-wrap'),b=el('button',null,'ngp-order-row');b.type='button';b.classList.toggle('ngp-selected',o.id===id);b.setAttribute('aria-current',o.id===id?'true':'false');const symbol=el('span','✦','ngp-order-icon'),body=el('span',null,'ngp-order-body'),top=el('span',null,'ngp-order-top');top.append(el('strong',o.product),el('small',money(o.amount)));const meta=el('span',null,'ngp-order-meta'),pill=el('span',statusName(o.status),'ngp-pill');pill.dataset.status=o.status;meta.append(pill,el('small',o.message_count+' mensajes'));body.append(top,meta,el('small',(staff?'Comprador '+o.buyer+' · ':'')+localDate(o.updated),'ngp-order-date'));b.append(symbol,body);b.addEventListener('click',()=>select(o.id));wrap.append(b);if(owner){const more=el('button','⋯','ngp-order-more');more.type='button';more.setAttribute('aria-label','Opciones de '+o.product);more.setAttribute('aria-haspopup','true');more.addEventListener('click',()=>menuAt(o,more));wrap.addEventListener('contextmenu',e=>{e.preventDefault();openContext(o,e.clientX,e.clientY,more);});wrap.append(more);}list.append(wrap);}if(!filtered.length)list.append(el('p',filter==='archived'?'No hay conversaciones archivadas.':rows.length?'No hay coincidencias.':'Todavía no hay solicitudes.','ngp-list-empty'));}
  function renderDetail(r){
    const old=current,first=!old||old.id!==r.id,atBottom=first||nearBottom();current=r;revision=r.revision||'';
    q('#ngp-empty').hidden=true;q('#ngp-thread').hidden=false;workspace.classList.add('ngp-has-thread');
    const c=r.case||{},archived=!!c.archived;
    detail.replaceChildren();const top=el('div',null,'ngp-detail-top'),pill=el('span',statusName(r.status),'ngp-pill');pill.dataset.status=r.status;top.append(el('h2',r.product),pill);detail.append(top,el('p',money(r.amount)+' · '+(staff?'Comprador '+r.buyer:'Pedido #'+r.id.slice(0,10))));
    q('#ngp-owner-actions').hidden=!owner||archived||r.method!=='manual';
    const info=q('#ngp-method-detail');info.replaceChildren(el('small','ID: '+r.id));for(const m of c.methods||[]){const box=el('div',null,'ngp-method-card');box.append(el('strong',m.name),el('p',m.details));if(m.url)box.append(link('Abrir método ↗',m.url));info.append(box);}if(r.status==='pending'&&!archived){info.append(el('p','Después de pagar, envía el comprobante en esta conversación.'));if(c.route==='discord')info.append(c.ticket?link('Abrir ticket privado ↗',c.ticket):btn('Crear ticket en Discord',()=>run({action:'ticket',id:r.id})),link('Unirse a soporte ↗','https://discord.gg/XmuCeFAKdy'));}
    const key=JSON.stringify([r.id,revision,owner,viewer]);if(key!==renderedKey){renderedKey=key;const scroll=chat.scrollTop;chat.replaceChildren();const messages=c.messages||[];if(!messages.length)chat.append(el('div',archived?'Conversación eliminada. Los datos del pedido se conservan.':'Aún no hay mensajes. Escribe para iniciar la conversación.','ngp-chat-empty'));
      for(const [index,m] of messages.entries()){const mine=String(m.actor)===viewer,box=el('article',null,'ngp-message '+(mine?'ngp-mine':'ngp-theirs')),head=el('div',null,'ngp-msg-head');head.append(el('strong',mine?'Tú':m.staff?'Equipo de pagos':'Comprador'),el('time',localDate(m.at)));if(owner&&!archived){const del=btn('✕',async()=>{if(await confirmAction('Eliminar mensaje','Se eliminará este mensaje y su comprobante del chat de ambas partes.','Eliminar',true))run({action:'delete_message',id:r.id,index,revision:r.revision,confirmed:true});});del.classList.add('ngp-msg-delete');del.setAttribute('aria-label','Eliminar mensaje');head.append(del);}box.append(head);if(m.text)box.append(el('p',m.text));if(m.link)box.append(link('Ver enlace del comprobante ↗',m.link));if(m.image){const open=el('button',null,'ngp-thumb');open.type='button';open.setAttribute('aria-label','Ampliar comprobante');const img=el('img');img.src='data:image/jpeg;base64,'+m.image;img.alt='Comprobante privado';open.append(img,el('span','Ampliar imagen ↗'));open.addEventListener('click',()=>{q('#ngp-image-preview').src=img.src;imageModal.showModal();});box.append(open);}chat.append(box);}
      if(atBottom)requestAnimationFrame(bottom);else{chat.scrollTop=scroll;q('#ngp-new').hidden=false;}}
    if(first&&matchMedia('(max-width: 680px)').matches)requestAnimationFrame(()=>workspace.scrollIntoView({block:'start',behavior:'instant'}));
    f.hidden=!r.can_message;q('#ngp-closed').hidden=!!r.can_message;q('#ngp-closed').textContent=archived?'Esta conversación fue eliminada por el propietario. El registro de compra se conserva.':'Este pedido está cerrado. Puedes consultar su historial.';
    review.replaceChildren();if(r.can_review){const approve=btn('✓ Confirmar pago',async()=>{if(await confirmAction('Confirmar pago real','Comprueba el ingreso en tu cuenta. Al confirmar, se entregará el producto al comprador.','Confirmar y entregar'))run({action:'approve',id:r.id,verified:true});});approve.classList.add('ngp-approve');const reject=btn('Rechazar pedido',async()=>{if(await confirmAction('Rechazar pedido','El pedido quedará cerrado sin entregar el producto.','Rechazar',true))run({action:'reject',id:r.id});});reject.classList.add('ngp-danger');review.append(approve,reject);}
  }
  async function load(force=false){if(loading||busy){queued=true;return;}loading=true;const selected=id,version=epoch;try{const d=await api({action:'inbox',id:selected,revision:force?'':revision});if(version!==epoch)return;staff=!!d.staff;owner=!!d.owner;viewer=String(d.viewer||'');rows=d.orders||[];q('#ngp-role').textContent=owner?'Administración · todas las solicitudes':staff?'Equipo de pagos':'Tus solicitudes privadas';q('#ngp-clear-all').hidden=!owner;q('#ngp-archived-filter').hidden=!staff;if(!staff&&filter==='archived')filter='all';renderList();if(selected){if(!d.detail){showEmpty();q('#ngp-empty').querySelector('p').textContent='El pedido ya no está disponible.';}else if(!d.detail.unchanged)renderDetail(d.detail);else if(current&&(current.can_review!==d.detail.can_review||current.can_message!==d.detail.can_message)){renderDetail({...current,...d.detail});}}connection('Conectado · actualización automática','online');}catch(e){connection('Sin conexión · reintentando','offline');note(e.message);}finally{loading=false;if(queued&&!busy){queued=false;load();}}}
  async function run(p){if(busy)return null;busy=true;epoch++;const submit=q('button[type=submit]',f);submit.disabled=true;try{const r=await api(p);note(r.dm===false?'Guardado. No se pudo entregar la notificación de Discord.':p.action==='clear_all_chats'?`${r.removed} mensajes eliminados de ${r.affected} conversaciones.`:'Cambios guardados.');if(p.action==='ticket'&&r.url){location.assign(r.url);return r;}if(['archive_chat','delete_chat','restore_chat'].includes(p.action)&&id===p.id){resetForm();id=null;history.replaceState(null,'','/pagos-soporte');showEmpty();}revision='';return r;}catch(e){note(e.message);return null;}finally{busy=false;submit.disabled=false;queued=false;load(true);}}
  q('#ngp-search').addEventListener('input',()=>renderList(true));for(const b of support.querySelectorAll('[data-filter]'))b.addEventListener('click',()=>{filter=b.dataset.filter;for(const a of support.querySelectorAll('[data-filter]')){a.classList.toggle('active',a===b);a.setAttribute('aria-pressed',String(a===b));}renderList(true);});
  q('#ngp-refresh').addEventListener('click',()=>load(true));q('#ngp-back').addEventListener('click',()=>select(null));
  q('#ngp-clear').addEventListener('click',async()=>{if(id&&await confirmAction('Vaciar conversación','Se borrarán todos los mensajes, enlaces y capturas para ambas partes, incluso si el pedido sigue pendiente. Los datos del pedido y los beneficios se conservan.','Vaciar chat',true))run({action:'clear_chat',id,confirmed:true});});
  q('#ngp-clear-all').addEventListener('click',async()=>{if(await confirmAction('Vaciar todos los chats','Se borrarán los mensajes y comprobantes de todas las conversaciones de pagos manuales, incluidas las pendientes. Esta acción no se puede deshacer desde el panel. No cancela pedidos ni retira productos.','Vaciar todos',true))run({action:'clear_all_chats',confirmed:true});});
  q('#ngp-link-toggle').addEventListener('click',()=>{const row=q('#ngp-link-row');row.hidden=!row.hidden;q('#ngp-link-toggle').setAttribute('aria-expanded',String(!row.hidden));if(!row.hidden)f.elements.link.focus();});f.elements.image.addEventListener('change',updateFile);q('#ngp-file-remove').addEventListener('click',()=>{f.elements.image.value='';updateFile();});f.addEventListener('input',()=>{nonce=null;});imageModal.addEventListener('close',()=>q('#ngp-image-preview').removeAttribute('src'));
  f.addEventListener('submit',async e=>{e.preventDefault();if(busy||!id||!current?.can_message)return;const selected=id,d=new FormData(f),file=d.get('image');if(!draft()){note('Escribe un mensaje o adjunta un comprobante.');return;}let image='';const fields=[...f.querySelectorAll('input,textarea,button')];for(const field of fields)field.disabled=true;try{if(file?.size){if(file.size>1000000){note('Máximo 1 MB. Puedes enviar un enlace HTTPS.');return;}const bytes=new Uint8Array(await file.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));image=btoa(binary);}if(selected!==id)return;nonce=nonce||globalThis.crypto?.randomUUID?.()||('msg_'+Date.now()+'_'+Math.random().toString(36).slice(2));const r=await run({action:'message',id:selected,text:d.get('text'),link:d.get('link'),image,nonce});if(r&&selected===id){resetForm();requestAnimationFrame(bottom);}}catch(e){note(e.message||'No se pudo leer el archivo.');}finally{for(const field of fields)field.disabled=false;}});
  load();setInterval(()=>{if(!document.hidden&&!busy)load();},6000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)load();});
}
})();
