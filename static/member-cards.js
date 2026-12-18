'use strict';
// Immediate sample + debounced authoritative PNG; only one in-flight render per card.
(() => {
  const guild=document.querySelector('#server-panel')?.dataset.guild;
  const csrf=document.querySelector('meta[name=csrf-token]')?.content;
  if(!guild||!csrf)return;
  // Warm the three small static samples once, before any card is opened.
  const samples=new Map(['glass','center','minimal'].map(style=>{
    const img=new Image();img.src='/static/member-cards/'+style+'.jpg';return [style,img];
  }));
  for(const pane of document.querySelectorAll('[data-member-card-preview]')){
    const kind=pane.dataset.memberCardPreview, form=pane.closest('form');
    const image=pane.querySelector('[data-preview-image]'), sample=pane.querySelector('[data-preview-sample]');
    const placeholder=pane.querySelector('[data-preview-placeholder]'),status=pane.querySelector('[data-preview-status]');
    const state=pane.querySelector('[data-preview-state]'),retry=pane.querySelector('[data-preview-retry]');
    const fields=[...form.querySelectorAll('[data-kind]')].filter(el=>el.id.startsWith(kind+'_card_')||el.id===kind+'_upload'||el.id===kind+'_image_url'||el.id===kind+'_gif_enabled');
    const template=fields.find(el=>el.id===kind+'_card_template');
    if(!template)continue;
    const dm=pane.querySelector('[data-dm-preview]');
    const field=suffix=>form.querySelector('#'+kind+'_'+suffix);
    let timer=0,running=false,last='',wanted='',lastStart=0,forceNext=false;
    const cached=new Map();
    function note(text,error=false){status.textContent=text;status.classList.toggle('error',error);}
    function payload(){return {kind,returning:state.value==='repeat',patch:Object.fromEntries(fields.map(el=>[el.id,el.type==='checkbox'?el.checked:el.value]))};}
    function renderDM(){
      if(!dm)return;
      const vars={user:'Miembro de ejemplo',mencion:'@Miembro de ejemplo',server:dm.dataset.server,miembros:dm.dataset.count};
      const format=(val,fallback)=>(val.trim()||fallback).replace(/\{(user|mencion|server|miembros)\}/g,(_,k)=>vars[k]);
      dm.querySelector('[data-dm-title]').textContent=format(field('title').value,'¡Bienvenido a {server}!');
      const body=dm.querySelector('[data-dm-body]');
      const value=format(field('message').value,'Hola {user}, nos alegra tenerte en **{server}**. Lee las reglas, conoce a la comunidad y disfruta tu estancia. ¡Gracias por unirte!');
      body.replaceChildren(...value.split(/(\*\*[^*]+\*\*)/g).map(part=>{if(part.startsWith('**')&&part.endsWith('**')){const bold=document.createElement('strong');bold.textContent=part.slice(2,-2);return bold;}return document.createTextNode(part);}));
      dm.querySelector('[data-dm-status]').textContent=field('enabled').checked?'Activada · mensaje privado':'Desactivada · no se enviará';
      const message=dm.querySelector('[data-dm-message]');message.classList.toggle('is-text',field('mode').value==='text');message.style.borderLeftColor=field('color').value;
    }
    function showOriginal(){
      image.hidden=true;image.removeAttribute('src');sample.hidden=true;placeholder.hidden=false;state.disabled=true;retry.disabled=true;
      if(!dm){placeholder.textContent='Original: se conserva el mensaje y el banner anteriores.';note('Selecciona Liquid Glass, Studio o Minimal para generar una tarjeta.');return;}
      const upload=field('upload').value,url=field('image_url').value;
      let src='';
      if(upload){const mime=upload.startsWith('R0lG')?'gif':upload.startsWith('iVBOR')?'png':'jpeg';src='data:image/'+mime+';base64,'+upload;}
      else if(url){try{const parsed=new URL(url);if(parsed.protocol==='https:'&&['cdn.discordapp.com','media.discordapp.net'].includes(parsed.hostname))src=url;}catch{}}
      else src='/static/showcase/welcome.gif';
      if(src){image.src=src;image.hidden=false;placeholder.hidden=true;note('Banner original · sin tarjeta PNG.');}
      else{placeholder.textContent='Banner por URL externa';note('La imagen externa se enviará a Discord; el dashboard solo previsualiza imágenes permitidas por su política de seguridad.');}
    }
    function schedule(force=false){
      renderDM();const signature=JSON.stringify(payload());
      if(force){last='';forceNext=true;}
      if(signature===wanted&&!force)return;
      wanted=signature;clearTimeout(timer);
      if(template.value==='original'&&!field('gif_enabled')?.checked){last='';showOriginal();return;}
      state.disabled=false;retry.disabled=false;
      if(image.getAttribute('src') && !image.src.startsWith('data:image/png;base64,')){image.hidden=true;image.removeAttribute('src');}
      if(signature===last&&!image.hidden&&!force)return;
      const hit=cached.get(signature);
      if(!force&&hit&&hit.expires>Date.now()){
        image.src=hit.src;image.hidden=false;sample.hidden=true;placeholder.hidden=true;last=signature;
        note('Vista actualizada · mismos textos, colores y plantilla que el bot.');return;
      }
      if(image.hidden){if(template.value==='original'){sample.hidden=true;placeholder.hidden=false;}else{sample.src=samples.get(template.value).src;sample.hidden=false;placeholder.hidden=true;}}
      note(field('gif_enabled')?.checked?'Generando vista animada…':'Actualizando PNG con tus cambios…');
      // First render starts immediately; subsequent edits remain debounced.
      timer=setTimeout(render,lastStart?Math.max(120,350-(Date.now()-lastStart)):0);
    }
    async function render(){
      if(running||(template.value==='original'&&!field('gif_enabled')?.checked))return;
      const signature=JSON.stringify(payload());
      if(signature===last&&!image.hidden&&!forceNext)return;
      forceNext=false;running=true;lastStart=Date.now();
      try{
        const response=await fetch('/api/member-card-preview/'+encodeURIComponent(guild),{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:signature,cache:'no-store'});
        const data=await response.json().catch(()=>({}));
        if(!response.ok||typeof data.image!=='string')throw new Error(data.error||'No se pudo generar la vista previa (HTTP '+response.status+').');
        const src='data:image/'+(data.mime==='gif'?'gif':'png')+';base64,'+data.image;
        // Bound the in-page cache; never persist personal previews to browser storage.
        cached.delete(signature);cached.set(signature,{src,expires:Date.now()+120000});
        while(cached.size>3)cached.delete(cached.keys().next().value);
        if(signature!==wanted)return;
        image.src=src;image.hidden=false;sample.hidden=true;placeholder.hidden=true;last=signature;note(data.mime==='gif'?'GIF animado · misma tarjeta que recibirá Discord.':'PNG actualizado · mismos textos, colores y plantilla que el bot.');
      }catch(error){if(signature===wanted)note(error.message+' · Puedes reintentar.',true);}
      finally{running=false;if((signature!==wanted||forceNext)&&(template.value!=='original'||field('gif_enabled')?.checked)){clearTimeout(timer);timer=setTimeout(render,Math.max(50,350-(Date.now()-lastStart)));}}
    }
    for(const el of fields){el.addEventListener('input',()=>schedule());el.addEventListener('change',()=>schedule());}
    if(dm)for(const el of ['title','message','mode','enabled','color'].map(field)){el.addEventListener('input',renderDM);el.addEventListener('change',renderDM);}
    state.addEventListener('change',()=>schedule());retry.addEventListener('click',()=>schedule(true));
    form.addEventListener('nexus-config-refresh',()=>schedule());
    // Start configured PNGs on dashboard initialization, not on scrolling.
    schedule();
  }
})();
