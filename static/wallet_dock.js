(()=>{'use strict';
const dock=document.getElementById('ng-wallet-dock');if(!dock)return;
const bits=document.getElementById('ng-dock-bits'),credits=document.getElementById('ng-dock-credits'),status=document.getElementById('ng-dock-status');let busy=false;
const format=new Intl.NumberFormat(document.documentElement.lang||'es-CO');
async function refresh(){if(busy||document.hidden)return;busy=true;try{const response=await fetch('/api/commerce/wallet',{credentials:'same-origin',cache:'no-store'});if(!response.ok)throw Error('wallet');const data=await response.json();if(!Number.isSafeInteger(data.bits)||data.bits<0||!Number.isSafeInteger(data.credits)||data.credits<0)throw Error('wallet');bits.textContent=format.format(data.bits);credits.textContent=format.format(data.credits);dock.dataset.walletState='ready';if(status.textContent!=='Saldo actualizado')status.textContent='Saldo actualizado';}catch{dock.dataset.walletState='unavailable';bits.textContent=credits.textContent='—';status.textContent='Saldo no disponible. Reintentando.';}finally{busy=false;}}
document.getElementById('ng-dock-account').addEventListener('click',()=>document.getElementById('v14-personal-open')?.click());
window.addEventListener('pageshow',refresh);document.addEventListener('visibilitychange',refresh);document.addEventListener('ng-wallet-refresh',refresh);setInterval(refresh,20000);refresh();
})();
