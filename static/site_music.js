(()=>{'use strict';
const dock=document.getElementById('ng-site-music');if(!dock)return;
const frame=dock.querySelector('#ngsm-frame'),expand=dock.querySelector('#ngsm-expand'),collapse=dock.querySelector('#ngsm-collapse'),playBtn=dock.querySelector('#ngsm-play'),muteBtn=dock.querySelector('#ngsm-toggle'),nextBtn=dock.querySelector('#ngsm-next'),trackLabel=dock.querySelector('#ngsm-track'),hint=dock.querySelector('#ngsm-hint');
if(!frame||!expand||!collapse||!playBtn||!muteBtn||!nextBtn||!trackLabel)return;
const hiddenHere=/^\/(?:dashboard(?:\/|$)|server\/)/.test(location.pathname);
const MUTE_KEY='ng-site-music-muted',MIN_KEY='ng-peach-minimized';
let tracks=[],index=0,muted=localStorage.getItem(MUTE_KEY)==='1',minimized=localStorage.getItem(MIN_KEY)!=='0',player=null,apiReady=false,apiLoading=false,playing=false;
function parseYouTube(raw){
 if(typeof raw!=='string')return null;
 const value=raw.trim().replace(/&amp;/gi,'&');if(!value)return null;
 try{
  const u=new URL(value);if(u.protocol!=='https:')return null;
  const host=u.hostname.toLowerCase().replace(/^www\./,'');
  if(!['youtube.com','m.youtube.com','music.youtube.com','youtu.be','youtube-nocookie.com'].includes(host))return null;
  let video='',list=u.searchParams.get('list')||'';
  if(host==='youtu.be')video=u.pathname.split('/').filter(Boolean)[0]||'';
  else if(u.pathname==='/watch')video=u.searchParams.get('v')||'';
  else {const match=u.pathname.match(/^\/(?:embed|shorts|live)\/([^/?]+)/);if(match)video=match[1];}
  if(video&&!/^[\w-]{11}$/.test(video))video='';
  if(list&&!/^[\w-]{10,80}$/.test(list))list='';
  if(!video&&!list)return null;
  return {video,list};
 }catch{return null;}
}
function render(){
 dock.hidden=hiddenHere||!tracks.length;
 dock.classList.toggle('is-minimized',minimized);dock.classList.toggle('is-expanded',!minimized);
 expand.setAttribute('aria-expanded',String(!minimized));
 muteBtn.setAttribute('aria-pressed',String(muted));muteBtn.textContent=muted?'◌':'◖';
 muteBtn.title=muted?'Activar sonido':'Silenciar';
 playBtn.textContent=playing?'Pausar':'Reproducir';
 nextBtn.disabled=tracks.length<2;
 trackLabel.textContent=tracks.length?`Pista ${index+1} de ${tracks.length}`:'Sin canciones configuradas';
 if(hint)hint.textContent=playing?'Reproduciendo mediante YouTube':(tracks.length?'Pulsa reproducir para iniciar YouTube.':'Owner Studio: agrega enlaces de YouTube.');
 dock.dataset.state=playing?'playing':'idle';
}
function onPlayerState(event){
 if(!window.YT)return;
 if(event.data===YT.PlayerState.PLAYING){playing=true;render();}
 else if(event.data===YT.PlayerState.PAUSED||event.data===YT.PlayerState.ENDED){playing=false;render();}
}
function onPlayerError(event){
 playing=false;
 if(hint)hint.textContent=event.data===101||event.data===150?'Este vídeo no permite reproducción incrustada en otras webs.':'YouTube no pudo reproducir este enlace (error '+event.data+').';
 render();
}
function createPlayer(){
 if(player||!apiReady)return;
 player=new YT.Player('ngsm-youtube-player',{
  width:'200',height:'200',
  playerVars:{autoplay:0,controls:1,playsinline:1,rel:0,enablejsapi:1,origin:location.origin,iv_load_policy:3},
  events:{onReady:()=>{if(hint)hint.textContent='YouTube listo.';},onStateChange:onPlayerState,onError:onPlayerError}
 });
}
function loadApi(){
 if(window.YT&&window.YT.Player){apiReady=true;createPlayer();return;}
 if(apiLoading)return;apiLoading=true;
 window.onYouTubeIframeAPIReady=()=>{apiReady=true;createPlayer();};
 const script=document.createElement('script');script.src='https://www.youtube.com/iframe_api';script.async=true;
 script.onerror=()=>{apiLoading=false;if(hint)hint.textContent='El navegador bloqueó la API de YouTube. Revisa la política CSP (script-src) o bloqueadores.';};
 document.head.appendChild(script);
}
function playCurrent(){
 if(!tracks.length)return;
 const item=tracks[index];
 if(!player||!apiReady){loadApi();if(hint)hint.textContent='Cargando reproductor de YouTube…';return;}
 try{
  if(item.list){
   player.loadPlaylist({list:item.list,listType:'playlist',index:0});
  }else if(item.video)player.loadVideoById(item.video);
  else {if(hint)hint.textContent='El enlace no contiene un vídeo reproducible.';return;}
  player.unMute();player.setVolume(75);player.playVideo();muted=false;localStorage.setItem(MUTE_KEY,'0');playing=true;render();
 }catch(error){console.error('[Peach] YouTube playback error',error);if(hint)hint.textContent='No se pudo iniciar YouTube. Vuelve a pulsar Reproducir.';}
}
expand.addEventListener('click',()=>{minimized=false;localStorage.setItem(MIN_KEY,'0');render();});
collapse.addEventListener('click',()=>{minimized=true;localStorage.setItem(MIN_KEY,'1');render();});
playBtn.addEventListener('click',()=>{
 if(playing){try{player?.pauseVideo();}catch{}playing=false;render();return;}
 if(muted){muted=false;localStorage.setItem(MUTE_KEY,'0');}
 if(!apiReady){loadApi();if(hint)hint.textContent='Cargando YouTube… vuelve a pulsar Reproducir en un momento.';return;}
 playCurrent();
});
muteBtn.addEventListener('click',()=>{
 muted=!muted;localStorage.setItem(MUTE_KEY,muted?'1':'0');
 try{if(player){if(muted)player.mute();else player.unMute();}}catch{}
 render();
});
nextBtn.addEventListener('click',()=>{
 if(tracks.length<2)return;
 index=(index+1)%tracks.length;
 if(playing)playCurrent();else render();
});
async function loadTracks(){
 try{
  const response=await fetch('/api/site-music',{credentials:'same-origin',cache:'no-store',headers:{Accept:'application/json'}});
  if(!response.ok)throw new Error('HTTP '+response.status);
  const data=await response.json();
  const raw=Array.isArray(data.music_urls)?data.music_urls:[];
  tracks=raw.map(parseYouTube).filter(Boolean);
  index=0;render();
  if(tracks.length)loadApi();
  else if(hint)hint.textContent='No hay enlaces válidos. Configúralos en Owner Studio.';
 }catch(error){console.error('[Peach] No se pudo cargar /api/site-music:',error);dock.hidden=true;}
}
window.addEventListener('storage',e=>{
 if(e.key===MUTE_KEY){muted=e.newValue==='1';try{if(player){if(muted)player.mute();else player.unMute();}}catch{}render();}
 if(e.key===MIN_KEY){minimized=e.newValue!=='0';render();}
});
loadTracks();
})();