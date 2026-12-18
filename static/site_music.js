(()=>{'use strict';
const dock=document.getElementById('ng-site-music');if(!dock)return;
const frame=dock.querySelector('#ngsm-frame'),expand=dock.querySelector('#ngsm-expand'),collapse=dock.querySelector('#ngsm-collapse'),playBtn=dock.querySelector('#ngsm-play'),muteBtn=dock.querySelector('#ngsm-toggle'),nextBtn=dock.querySelector('#ngsm-next'),track=dock.querySelector('#ngsm-track');
const path=location.pathname,hiddenHere=path==='/dashboard'||path.startsWith('/dashboard/')||path.startsWith('/server/');
let ids=[],index=0,muted=localStorage.getItem('ng-site-music-muted')==='1',minimized=localStorage.getItem('ng-peach-minimized')!=='0',playing=false;
const videoId=value=>{try{const u=new URL(value);const host=u.hostname.toLowerCase();if(host==='youtu.be'||host==='www.youtu.be')return u.pathname.split('/').filter(Boolean)[0]||'';if(u.pathname==='/watch')return u.searchParams.get('v')||'';const m=u.pathname.match(/^\/(?:embed|shorts)\/([^/?]+)/);return m?.[1]||'';}catch{return '';}};
function update(){dock.hidden=hiddenHere||!ids.length;dock.classList.toggle('is-minimized',minimized);dock.classList.toggle('is-expanded',!minimized);expand.setAttribute('aria-expanded',String(!minimized));muteBtn.setAttribute('aria-pressed',String(muted));muteBtn.textContent=muted?'◌':'◖';muteBtn.title=muted?'Activar sonido':'Silenciar';playBtn.textContent=playing?'Pausar':'Reproducir';track.textContent=`Pista ${index+1} de ${ids.length}`;}
function stop(){frame.replaceChildren();playing=false;}
function start(){if(!ids.length||muted)return;const id=ids[index%ids.length];frame.replaceChildren();const iframe=document.createElement('iframe');iframe.title='Peach audio player';iframe.width='200';iframe.height='200';iframe.allow='autoplay; encrypted-media';iframe.referrerPolicy='strict-origin-when-cross-origin';iframe.src=`https://www.youtube-nocookie.com/embed/${encodeURIComponent(id)}?autoplay=1&controls=0&disablekb=1&playsinline=1&rel=0`;frame.append(iframe);playing=true;update();}
expand.addEventListener('click',()=>{minimized=false;localStorage.setItem('ng-peach-minimized','0');update();});collapse.addEventListener('click',()=>{minimized=true;localStorage.setItem('ng-peach-minimized','1');update();});
playBtn.addEventListener('click',()=>{if(playing){stop();update();}else{if(muted){muted=false;localStorage.setItem('ng-site-music-muted','0');}start();}});
muteBtn.addEventListener('click',()=>{muted=!muted;localStorage.setItem('ng-site-music-muted',muted?'1':'0');if(muted)stop();else if(playing===false)start();update();});
nextBtn.addEventListener('click',()=>{if(!ids.length)return;index=(index+1)%ids.length;if(!muted)start();else update();});
fetch('/api/site-music',{credentials:'same-origin',cache:'no-store'}).then(r=>r.ok?r.json():Promise.reject()).then(d=>{ids=(d.music_urls||[]).map(videoId).filter(Boolean);if(!ids.length)return;update();}).catch(()=>{dock.hidden=true;});
window.addEventListener('storage',e=>{if(e.key==='ng-site-music-muted'){muted=e.newValue==='1';if(muted)stop();update();}});
})();
