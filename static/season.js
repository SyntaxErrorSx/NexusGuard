(()=>{'use strict';
const canvas=document.querySelector('#ng-season-rain');if(!canvas)return;
const dashboard=!!document.querySelector('.ng-dashboard-shell');
const type=canvas.dataset.effect;if(!['snow','pumpkins'].includes(type))return;
const ctx=canvas.getContext('2d');if(!ctx)return;
const reduce=matchMedia('(prefers-reduced-motion: reduce)');let w=0,h=0,particles=[],raf=0,last=0;
const rng=(a,b)=>a+Math.random()*(b-a);
function particle(initial){const size=type==='snow'?rng(1.6,5):rng(5,10);return{x:rng(0,w),y:initial?rng(0,h):rng(-65,-15),size,speed:type==='snow'?rng(17,42):rng(21,46),phase:rng(0,Math.PI*2),rotation:rng(-.35,.35),alpha:rng(.26,.72)};}
function resize(){w=innerWidth;h=innerHeight;const dpr=Math.min(devicePixelRatio||1,1.5);canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);ctx.setTransform(dpr,0,0,dpr,0,0);const count=type==='snow'?Math.min(70,Math.max(12,Math.floor(w*h/21000))):Math.min(30,Math.max(7,Math.floor(w*h/43000)));particles=Array.from({length:dashboard?Math.min(count, type==='snow'?35:15):count},()=>particle(true));}
function snow(p){ctx.strokeStyle='#e9f5fa';ctx.lineWidth=.7;ctx.lineCap='round';if(p.size<2.5){ctx.fillStyle='#f5fcff';ctx.beginPath();ctx.arc(0,0,p.size*.55,0,Math.PI*2);ctx.fill();return;}for(let i=0;i<3;i++){ctx.save();ctx.rotate(i*Math.PI/3);ctx.beginPath();ctx.moveTo(-p.size,0);ctx.lineTo(p.size,0);for(const d of [-1,1]){ctx.moveTo(d*p.size*.45,-p.size*.3);ctx.lineTo(d*p.size*.75,0);ctx.lineTo(d*p.size*.45,p.size*.3);}ctx.stroke();ctx.restore();}}
function pumpkin(p){const s=p.size;ctx.fillStyle='#71846b';ctx.fillRect(-s*.1,-s*.9,s*.25,s*.45);for(const [x,col] of [[-.48,'#b96e42'],[.48,'#b96e42'],[0,'#de995e']]){ctx.fillStyle=col;ctx.beginPath();ctx.ellipse(s*x,0,s*.65,s*.66,0,0,Math.PI*2);ctx.fill();}ctx.fillStyle='#272a26';for(const d of [-1,1]){ctx.beginPath();ctx.moveTo(d*s*.38,-s*.35);ctx.lineTo(d*s*.15,s*.03);ctx.lineTo(d*s*.56,s*.03);ctx.fill();}ctx.beginPath();ctx.moveTo(-s*.4,s*.2);ctx.lineTo(0,s*.38);ctx.lineTo(s*.4,s*.2);ctx.lineTo(s*.2,s*.48);ctx.lineTo(-s*.2,s*.48);ctx.fill();}
function stop(){if(raf)cancelAnimationFrame(raf);raf=0;last=0;ctx.clearRect(0,0,w,h);}
function draw(t){raf=0;if(document.hidden||reduce.matches){stop();return;}if(last&&t-last<30){raf=requestAnimationFrame(draw);return;}const dt=last?Math.min((t-last)/1000,.08):0;last=t;ctx.clearRect(0,0,w,h);for(let i=0;i<particles.length;i++){let p=particles[i];p.y+=p.speed*dt;p.x+=Math.sin(t*.0007+p.phase)*9*dt;if(p.y>h+30)p=particles[i]=particle(false);if(p.x<-20)p.x=w+15;if(p.x>w+20)p.x=-15;ctx.save();ctx.translate(p.x,p.y);ctx.rotate(p.rotation+Math.sin(t*.0005+p.phase)*.3);ctx.globalAlpha=p.alpha;if(type==='snow')snow(p);else pumpkin(p);ctx.restore();}raf=requestAnimationFrame(draw);}
function sync(){if(document.hidden||reduce.matches)stop();else if(!raf){last=0;raf=requestAnimationFrame(draw);}}
resize();addEventListener('resize',resize,{passive:true});document.addEventListener('visibilitychange',sync);if(reduce.addEventListener)reduce.addEventListener('change',sync);else reduce.addListener(sync);sync();
})();
