(()=>{'use strict';
 const root=document.getElementById('event-studio');if(!root)return;
 const $=id=>root.querySelector('#event-'+id),guild=document.getElementById('server-panel').dataset.guild;
 const endpoint='/api/event-studio/'+encodeURIComponent(guild),csrf=document.querySelector('meta[name=csrf-token]').content;
 const fields=$('fields'),path=$('path'),source=$('source'),emoji=$('emoji'),slot=$('slot'),field=$('field'),status=$('status');
 let data=null,placements=[],colorSet=false,busy=false,dirty=false;
 const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
 const opt=(v,label)=>{const n=el('option',label);n.value=v;return n;};
 const message=(text,error=false)=>{status.textContent=text;status.classList.toggle('error',error);};
 async function request(payload){const r=await fetch(endpoint,payload?{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(payload)}:{});let d;try{d=await r.json()}catch{throw Error('Respuesta no disponible · HTTP '+r.status)}if(!r.ok)throw Error(d.error||'No se pudo completar la solicitud.');return d;}
 function scope(){return data?.owner?'global':'local';}
 function payload(action,extra={}){return {action,scope:scope(),source:source.value||guild,...extra};}
 function lock(v){busy=v;fields.disabled=v||!data;$('enable').disabled=v;}
 function asset(id){return data?.emojis.find(e=>e.id===id);}
 function image(e){const i=el('img',undefined,'event-inline-emoji');i.src=e.url;i.alt=':'+e.name+':';i.title=e.name+(e.animated?' · animado':'');return i;}
 function markers(target,which,index=-1){for(const p of placements.filter(p=>p.slot===which&&(p.field===-1||p.field===index))){const e=asset(p.emoji);if(e){target.append(image(e),document.createTextNode(' '));}else target.append(document.createTextNode('◇ '));}}
 function part(target,text,key,index=-1){target.replaceChildren();markers(target,key+'_start',index);target.append(document.createTextNode(text+' '));markers(target,key+'_end',index);}
 function preview(){if(!data||!data.events[path.value])return;const event=data.events[path.value],heading=$('title').value.trim(),note=$('note').value.trim();part($('preview-title'),(heading?heading+' · ':'')+event.title,'title');part($('preview-body'),event.body+(note?'\n\n'+note:''),'description');$('message').style.borderLeftColor=colorSet?$('color').value:'#d4af60';const box=$('preview-fields');box.replaceChildren();
  // Illustrative fields, with additional numbered placeholders when requested.
  const example=event.fields||[['Usuario','Miembro de ejemplo'],['Resultado','Actividad registrada']];const count=Math.max(example.length,...placements.filter(p=>p.slot.startsWith('field_')&&p.field>=0).map(p=>p.field+1));
  for(let i=0;i<count;i++){const f=example[i]||['Campo '+(i+1),'Valor dinámico'];const row=el('div',undefined,'event-preview-field'),name=el('strong'),value=el('span');part(name,f[0],'field_name',i);part(value,f[1],'field_value',i);row.append(name,value);box.append(row);}
  const b=$('preview-banner');b.hidden=!event.banner;if(event.banner){const url='/studio/banner/'+encodeURIComponent(event.banner);if(b.getAttribute('src')!==url)b.src=url;}else b.removeAttribute('src');
  const list=$('placements');list.replaceChildren();placements.forEach((p,i)=>{const row=el('div',undefined,'event-position-row'),e=asset(p.emoji),label=el('span',(data.slots[p.slot]||p.slot)+(p.slot.startsWith('field_')?(p.field===-1?' · todos':' · #'+(p.field+1)):'')+(e?'':' · emoji no disponible'));if(e)row.append(image(e));const remove=el('button','Quitar','btn small');remove.type='button';remove.addEventListener('click',()=>{placements.splice(i,1);dirty=true;preview()});row.append(label,remove);list.append(row);});
 }
 function drawAssets(){const previous=emoji.value;emoji.replaceChildren(opt('','Selecciona un emoji'),...data.emojis.map(e=>opt(e.id,e.name+(e.animated?' · GIF':' · normal'))));if(asset(previous))emoji.value=previous;const grid=$('emoji-grid');grid.replaceChildren();for(const e of data.emojis){const b=el('button',undefined,'btn small');b.type='button';b.title=e.name+(e.animated?' · animado':'');b.setAttribute('aria-label',b.title);const i=image(e);i.loading='lazy';b.append(i);b.addEventListener('click',()=>{emoji.value=e.id;grid.querySelectorAll('button').forEach(x=>x.classList.toggle('active',x===b));});grid.append(b);}}
 function drawStyle(){const row=data.styles[path.value],s=(data.owner?row?.style:row)||{};$('title').value=s.title||'';$('note').value=s.note||'';$('color').value=s.color||'#d4af60';colorSet=!!s.color;placements=(s.placements||[]).map(x=>({...x}));dirty=false;preview();}
 function drawData(d,selected){data=d;$('policy').hidden=!d.owner;$('enable').checked=d.enabled;$('source-wrap').hidden=!d.owner;path.replaceChildren(...Object.entries(d.events).map(([k,e])=>opt(k,e.label)));if(selected&&d.events[selected])path.value=selected;source.replaceChildren(...d.sources.map(s=>opt(s.id,s.name)));source.value=d.source;slot.replaceChildren(...Object.entries(d.slots).map(([k,v])=>opt(k,v)));drawAssets();}
 async function loadEvent(){if(!data)return;const row=data.styles[path.value],wanted=data.owner?(row?.source||source.value||guild):guild;source.value=wanted;if(data.owner&&data.source!==wanted){const p=path.value;lock(true);try{drawData(await request(payload('get',{source:wanted})),p);}catch(e){message(e.message,true);}finally{lock(false);}}drawStyle();}
 path.addEventListener('change',loadEvent);
 source.addEventListener('change',async()=>{if(!data?.owner)return;const p=path.value,wanted=source.value;lock(true);try{const d=await request(payload('get',{source:wanted}));data=d;drawAssets();placements=placements.filter(x=>asset(x.emoji));dirty=true;preview();message('Origen actualizado. Guarda para aplicar el nuevo estilo.');}catch(e){source.value=data.source;message(e.message,true);}finally{lock(false);}});
 for(let i=0;i<25;i++)field.append(opt(String(i),'Campo '+(i+1)));slot.addEventListener('change',()=>{$('field-wrap').hidden=!slot.value.startsWith('field_')});
 $('add').addEventListener('click',()=>{if(!asset(emoji.value))return message('Selecciona un emoji.',true);if(placements.length>=12)return message('Máximo 12 posiciones.',true);placements.push({slot:slot.value,emoji:emoji.value,field:slot.value.startsWith('field_')?Number(field.value):-1});dirty=true;preview();});
 const liveInputs=[$('title'),$('note'),$('color')];
 for(const input of liveInputs){
  const update=()=>{if(input===$('color'))colorSet=true;dirty=true;preview();};
  input.addEventListener('input',update);
  input.addEventListener('change',update);
  input.addEventListener('keyup',update);
  input.addEventListener('paste',()=>setTimeout(update,0));
 }
 $('color-default').addEventListener('click',()=>{colorSet=false;dirty=true;preview();});
 async function save(reset=false){if(busy||!data)return;if(reset&&!confirm('¿Restaurar el estilo original o heredado de este aviso?'))return;const p=path.value;lock(true);try{const style=reset?{}:{title:$('title').value,note:$('note').value,color:colorSet?$('color').value:'',placements};drawData(await request(payload('save',{path:p,style})),p);drawStyle();message(reset?'Estilo restaurado.':'Estilo guardado. Se aplicará a los próximos avisos.');}catch(e){message(e.message,true);}finally{lock(false);}}
 $('form').addEventListener('submit',e=>{e.preventDefault();save();});$('reset').addEventListener('click',()=>save(true));
 $('enable').addEventListener('change',async()=>{if(!data?.owner||busy)return;const enabled=$('enable').checked;lock(true);try{const d=await request(payload('toggle',{enabled}));data.enabled=d.enabled;$('enable').checked=d.enabled;message(d.enabled?'Editor habilitado para servidores con plan compatible.':'Editor de servidores desactivado. Los estilos locales quedan guardados.');}catch(e){$('enable').checked=data.enabled;message(e.message,true);}finally{lock(false);}});
 $('upload').addEventListener('click',async()=>{if(busy||!data)return;const f=$('file').files[0],name=$('emoji-name').value.trim();if(!f||f.size>262144||!/^[-a-zA-Z0-9_]{2,32}$/.test(name)||name.includes('-'))return message('Selecciona PNG, JPG o GIF de hasta 256 KB y un nombre de 2–32 letras, números o guion bajo.',true);lock(true);try{const raw=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=reject;reader.readAsDataURL(f);});const result=await request(payload('upload',{name,data:raw}));data.emojis=data.emojis.filter(e=>e.id!==result.uploaded.id).concat(result.uploaded);drawAssets();emoji.value=result.uploaded.id;$('file').value='';$('emoji-name').value='';message('Emoji creado en Discord. Elige su posición y pulsa Guardar estilo.');}catch(e){message(e.message||'No se pudo subir el emoji.',true);}finally{lock(false);}});
 (async()=>{lock(true);try{drawData(await request());await loadEvent();message('Listo. Selecciona un aviso y personalízalo.');}catch(e){message(e.message,true);}finally{lock(false);}})();
})();
