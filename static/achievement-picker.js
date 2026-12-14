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
    search.type='search';search.placeholder=sticker?'Buscar sticker…':role?'Buscar un rol…':'Buscar un canal…';search.autocomplete='off';search.setAttribute('aria-label',sticker?'Buscar sticker':role?'Buscar rol':isAllow?'Buscar canales permitidos':'Buscar canales excluidos');
    const clear=el('button','ach-clear','Limpiar');clear.type='button';head.append(search,clear);
    const summary=el('div','ach-picker-summary');summary.setAttribute('aria-live','polite');
    const chips=el('div','ach-chips'),list=el('div','ach-channel-list');list.setAttribute('role','group');list.setAttribute('aria-label',select.getAttribute('aria-label')||'Canales');
    const empty=el('p','ach-empty',sticker?'No se encontraron stickers.':role?'No se encontraron roles.':'No se encontraron canales.');empty.hidden=true;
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
      summary.textContent=n?`${n} ${sticker?'stickers':role?'roles':'canales'} seleccionados`:sticker?'Sin stickers seleccionados':role?'Sin roles seleccionados':isAllow?'Todos los canales válidos de XP':'Sin canales excluidos';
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
  const roleSelect=document.getElementById('selfroles_ids'),styleInput=document.getElementById('selfroles_button_style');
  if(roleSelect&&styleInput){
    const design=el('div','ng-role-designer');styleInput.after(design);styleInput.hidden=true;styleInput.classList.add('ach-native');
    const parse=()=>new Map(styleInput.value.split('\n').filter(x=>x.includes('|')).map(x=>{const [id,label,emoji]=x.split('|');return [id.trim(),[label.trim(),(emoji||'').trim()]]}));
    let signature='';
    const redraw=()=>{
      const current=JSON.stringify([[...roleSelect.selectedOptions].map(o=>o.value),styleInput.value]);if(current===signature)return;signature=current;
      const entries=parse();design.replaceChildren();design.append(el('strong','','Diseña tus botones'),el('small','','Selecciona roles arriba. Puedes escribir un emoji normal o escoger uno del servidor. Guarda y vuelve a publicar.'));
      const preview=el('div','ng-role-preview');
      const updatePreview=()=>{preview.replaceChildren();for(const opt of roleSelect.selectedOptions){const [name,emoji]=entries.get(opt.value)||[opt.textContent,''];const chip=el('span','');const match=emoji.match(/^<(a?):[A-Za-z0-9_]+:(\d{15,22})>$/);if(match){const img=el('img');img.src=`https://cdn.discordapp.com/emojis/${match[2]}.${match[1]?'gif':'png'}?size=32`;img.alt='';chip.append(img);}else if(emoji)chip.append(document.createTextNode(emoji+' '));chip.append(document.createTextNode(name||opt.textContent));preview.append(chip);}};
      const write=()=>{styleInput.value=[...entries].filter(([id])=>[...roleSelect.selectedOptions].some(o=>o.value===id)).map(([id,[name,emoji]])=>`${id} | ${name} | ${emoji}`).join('\n');signature=JSON.stringify([[...roleSelect.selectedOptions].map(o=>o.value),styleInput.value]);styleInput.dispatchEvent(new Event('input',{bubbles:true}));updatePreview();};
      for(const opt of roleSelect.selectedOptions){const row=el('div','ng-role-editor'),name=el('input'),emoji=el('input');const values=entries.get(opt.value)||[opt.textContent,''];name.value=values[0];name.maxLength=80;name.placeholder='Nombre del botón';name.setAttribute('aria-label','Nombre de '+opt.textContent);emoji.value=values[1];emoji.maxLength=100;emoji.placeholder='Emoji Unicode o del servidor';emoji.setAttribute('aria-label','Emoji de '+opt.textContent);
        const change=()=>{const label=(name.value.trim()||opt.textContent).replaceAll('|',' '),symbol=emoji.value.trim().replaceAll('|',' ');if(label===opt.textContent&&!symbol)entries.delete(opt.value);else entries.set(opt.value,[label,symbol]);write();};name.addEventListener('input',change);emoji.addEventListener('input',change);row.append(el('strong','',opt.textContent),name,emoji);
        const source=document.getElementById('ng-selfrole-emojis');if(source?.options.length>1){const picker=source.cloneNode(true);picker.removeAttribute('id');picker.hidden=false;picker.setAttribute('aria-label','Emoji del servidor');picker.addEventListener('change',()=>{emoji.value=picker.value;change();});row.append(picker);}design.append(row);}
      if(!roleSelect.selectedOptions.length)design.append(el('small','','Selecciona primero los roles autorizados.'));design.append(el('small','','Vista previa de botones'),preview);updatePreview();
    };
    roleSelect.addEventListener('change',redraw);document.querySelector('#selfroles .config-form')?.addEventListener('nexus-config-refresh',()=>queueMicrotask(redraw));redraw();
  }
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
