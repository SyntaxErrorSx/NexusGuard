(()=>{'use strict';
const dock=document.getElementById('ng-site-music');if(!dock)return;
const frame=dock.querySelector('#ngsm-frame'),expand=dock.querySelector('#ngsm-expand'),collapse=dock.querySelector('#ngsm-collapse'),playBtn=dock.querySelector('#ngsm-play'),muteBtn=dock.querySelector('#ngsm-toggle'),nextBtn=dock.querySelector('#ngsm-next'),track=dock.querySelector('#ngsm-track');
if(!frame||!expand||!collapse||!playBtn||!muteBtn||!nextBtn||!track)return;
const path=location.pathname,hiddenHere=path==='/dashboard'||path.startsWith('/dashboard/')||path.startsWith('/server/');
const STORE_MUTE='ng-site-music-muted',STORE_MIN='ng-peach-minimized';
let tracks=[],index=0,muted=localStorage.getItem(STORE_MUTE)==='1',minimized=localStorage.getItem(STORE_MIN)!=='0',playing=false,playerFrame=null,activeTrack=null;
function parseYouTube(raw){
  if(typeof raw!=='string')return null;
  let value=raw.trim().replace(/&amp;/gi,'&');
  if(!value)return null;
  try{
    const u=new URL(value);
    if(u.protocol!=='https:')return null;
    const host=u.hostname.toLowerCase().replace(/^www\./,'');
    if(!['youtube.com','m.youtube.com','music.youtube.com','youtu.be','youtube-nocookie.com'].includes(host))return null;
    let video='',list=u.searchParams.get('list')||'';
    if(host==='youtu.be')video=u.pathname.split('/').filter(Boolean)[0]||'';
    else if(u.pathname==='/watch')video=u.searchParams.get('v')||'';
    else {const m=u.pathname.match(/^\/(?:embed|shorts|live)\/([^/?]+)/);if(m)video=m[1];}
    if(video&&!/^[A-Za-z0-9_-]{11}$/.test(video))video='';
    if(list&&!/^[A-Za-z0-9_-]{10,80}$/.test(list))list='';
    if(!video&&!list)return null;
    return {video,list,radio:u.searchParams.get('start_radio')==='1'};
  }catch{return null;}
}
function update(){
  dock.hidden=hiddenHere||!tracks.length;
  dock.classList.toggle('is-minimized',minimized);
  dock.classList.toggle('is-expanded',!minimized);
  expand.setAttribute('aria-expanded',String(!minimized));
  muteBtn.setAttribute('aria-pressed',String(muted));
  muteBtn.textContent=muted?'◌':'◖';
  muteBtn.title=muted?'Activar sonido':'Silenciar';
  playBtn.textContent=playing?'Pausar':'Reproducir';
  nextBtn.disabled=tracks.length<2;
  const current=tracks[index];
  track.textContent=current?`Pista ${index+1} de ${tracks.length}`:'Música de la comunidad';
  dock.dataset.state=playing?'playing':'idle';
}
function stop(){
  if(playerFrame){playerFrame.src='about:blank';playerFrame.remove();playerFrame=null;}
  frame.replaceChildren();playing=false;activeTrack=null;
}
function startFromGesture(){
  if(!tracks.length)return;
  const item=tracks[index];if(!item)return;
  stop();
  // The iframe is created directly from the user's click so the browser can grant autoplay permission.
  const iframe=document.createElement('iframe');
  iframe.title='Peach music player';iframe.width='200';iframe.height='200';
  iframe.allow='autoplay; encrypted-media; picture-in-picture';
  iframe.referrerPolicy='strict-origin-when-cross-origin';
  iframe.setAttribute('allowfullscreen','');
  const params=new URLSearchParams({autoplay:'1',playsinline:'1',controls:'0',disablekb:'1',rel:'0',iv_load_policy:'3'});
  if(item.list)params.set('list',item.list);
  if(item.radio)params.set('start_radio','1');
  const target=item.video?`https://www.youtube.com/embed/${encodeURIComponent(item.video)}`:`https://www.youtube.com/embed/videoseries`;
  iframe.src=`${target}?${params.toString()}`;
  frame.replaceChildren(iframe);playerFrame=iframe;activeTrack=index;playing=true;update();
}
expand.addEventListener('click',()=>{minimized=false;localStorage.setItem(STORE_MIN,'0');update();});
collapse.addEventListener('click',()=>{minimized=true;localStorage.setItem(STORE_MIN,'1');update();});
playBtn.addEventListener('click',()=>{
  if(playing){stop();update();return;}
  if(muted){muted=false;localStorage.setItem(STORE_MUTE,'0');}
  startFromGesture();
});
muteBtn.addEventListener('click',()=>{
  muted=!muted;localStorage.setItem(STORE_MUTE,muted?'1':'0');
  if(muted)stop();
  update();
});
nextBtn.addEventListener('click',()=>{
  if(!tracks.length)return;
  index=(index+1)%tracks.length;
  if(playing&&!muted)startFromGesture();else update();
});
async function loadTracks(){
  try{
    const response=await fetch('/api/site-music',{credentials:'same-origin',cache:'no-store',headers:{'Accept':'application/json'}});
    if(!response.ok)throw new Error(`HTTP ${response.status}`);
    const data=await response.json();
    tracks=(Array.isArray(data.music_urls)?data.music_urls:[]).map(parseYouTube).filter(Boolean);
    if(index>=tracks.length)index=0;
    update();
  }catch(error){
    console.warn('[Peach] No se pudo cargar la lista de música:',error);
    dock.hidden=true;
  }
}
window.addEventListener('storage',event=>{
  if(event.key===STORE_MUTE){muted=event.newValue==='1';if(muted)stop();update();}
  if(event.key===STORE_MIN){minimized=event.newValue!=='0';update();}
});
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible'&&!hiddenHere)loadTracks();});
loadTracks();
})();