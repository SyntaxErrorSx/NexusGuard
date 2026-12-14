/* Native select remains the sole submitted value; no additional dependencies. */
(()=>{
  const form=document.querySelector('#achievements .config-form');
  if(!document.getElementById('server-panel'))return;
  const el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;};
  const normal=s=>s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase();
  const pickers=[];
  function enhance(select){
    if(select.classList.contains('ach-native'))return;
    const role=select.dataset.achPicker==='roles',sticker=select.dataset.achPicker==='stickers';const limit=sticker?3:select.id==='selfroles_ids'?25:select.name==='roles'?30:200;
    const isAllow=select.dataset.achPicker==='allow';
    const root=el('div','ach-picker');
    const head=el('div','ach-picker-head'), search=el('input','ach-search');
    search.type='search';search.placeholder=sticker?'Buscar sticker…':role?'Buscar un rol…':'Buscar un canal…';search.autocomplete='off';search.setAttribute('aria-label',isAllow?'Buscar canales permitidos':'Buscar canales excluidos');
    const clear=el('button','ach-clear','Limpiar');clear.type='button';head.append(search,clear);
    const summary=el('div','ach-picker-summary');summary.setAttribute('aria-live','polite');
    const chips=el('div','ach-chips'),list=el('div','ach-channel-list');list.setAttribute('role','group');list.setAttribute('aria-label',select.getAttribute('aria-label')||'Canales');
    const empty=el('p','ach-empty','No se encontraron canales.');empty.hidden=true;
    const rows=[...select.options].map(option=>{
      const label=el('label','ach-channel'), check=el('input');check.type='checkbox';check.checked=option.selected;
      const name=el('span','ach-channel-name',option.textContent);label.append(check,name);list.append(label);
      check.addEventListener('input',e=>e.stopPropagation());
      check.addEventListener('change',()=>{if(check.checked&&[...select.selectedOptions].length>=limit){check.checked=false;return;}option.selected=check.checked;changed();});
      return {option,check,label};
    });
    function filter(){const q=normal(search.value.trim());let hits=0;for(const r of rows){r.label.hidden=!normal(r.option.textContent).includes(q);if(!r.label.hidden)hits++;}empty.hidden=hits!==0;}
    function sync(){
      chips.replaceChildren();let n=0;
      for(const r of rows){r.check.checked=r.option.selected;r.label.classList.toggle('is-selected',r.option.selected);if(!r.option.selected)continue;n++;
        const chip=el('button','ach-chip',r.option.textContent+' ×');chip.type='button';chip.setAttribute('aria-label','Quitar '+r.option.textContent);chip.addEventListener('click',()=>{r.option.selected=false;changed();});chips.append(chip);}
      summary.textContent=n?`${n} ${sticker?'stickers':role?'roles':'canales'} seleccionados`:sticker?'Sin stickers seleccionados':role?'Sin roles seleccionados':isAllow?'Todos los canales públicos válidos de XP':'Sin canales excluidos';
      clear.disabled=!n;chips.hidden=!n;filter();
    }
    function changed(){sync();select.dispatchEvent(new Event('input',{bubbles:true}));select.dispatchEvent(new Event('change',{bubbles:true}));}
    clear.addEventListener('click',()=>{for(const r of rows)r.option.selected=false;changed();});
    search.addEventListener('input',e=>{e.stopPropagation();filter();});search.addEventListener('keydown',e=>{if(e.key==='Enter')e.preventDefault();});
    root.append(head,summary,chips,list,empty);if(select.parentElement.tagName==='LABEL')select.parentElement.after(root);else select.after(root);select.hidden=true;select.classList.add('ach-native');
    select.addEventListener('change',sync);if(select.id)pickers.push(sync);sync();
  }
  window.nexusEnhancePicker=enhance;
  for(const select of document.querySelectorAll('select[data-ach-picker]'))enhance(select);
  document.querySelector('#selfroles .config-form')?.addEventListener('nexus-config-refresh',()=>queueMicrotask(()=>pickers.forEach(fn=>fn())));
  form?.addEventListener('nexus-config-refresh',e=>{
    // app.js restores native options first; refresh controls after that handler.
    queueMicrotask(()=>{for(const sync of pickers)sync();const p=e.detail?.achievement_progress;if(!p)return;
      const panel=document.querySelector('[data-ach-progress]');if(!panel)return;
      panel.querySelector('[data-ach-state]').textContent=p.enabled&&p.levels?'Logros activos':'Activa Niveles y XP y los logros';
      for(const k of ['messages','replies','edits','reactions']){const n=Number(p.counts?.[k]||0);panel.querySelector(`[data-ach-count="${k}"]`).textContent=String(n);panel.querySelector(`[data-ach-bar="${k}"]`).value=n;}
      panel.querySelector('[data-ach-pending]').textContent=(p.pending?`Avisos pendientes: ${p.pending}`:'Sin avisos pendientes.')+(p.notification_ok?'':' · Revisa el canal de notificaciones.');
    });
  });
})();
