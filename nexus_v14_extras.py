"""Optional personal extras: manual gifts and Spotify catalog notifications."""
import asyncio, os, time, re, uuid, logging
from datetime import datetime,timezone
from nexus_storage import read_json, atomic_json
from nexus_v14 import personal,save_personal,text,identifier,notice,quota
LOG=logging.getLogger(__name__)
GIFTS='ng_v14_gifts.json'
def gifts():return read_json(GIFTS,{})
def gift_snapshot(bot,uid):
    rows=gifts();manager=bot.premium_manager(uid)
    mine=[r if r['buyer']==str(uid) else {k:v for k,v in r.items() if k not in ('channel','staff')} for r in rows.values() if r['buyer']==str(uid) or (r['recipient']==str(uid) and r['status']=='approved')]
    return {'my_gifts':mine,'gift_manager':manager,'pending_gifts':[r for r in rows.values() if r['status']=='pending'][-100:] if manager else []}
async def gift_action(bot,uid,p):
    import discord
    from nexus_premium import PLANS
    from nexus_v12 import SUPPORT
    op=p['action']
    if op=='gift_request':
        plan=p.get('plan');recipient=identifier(p.get('recipient'));gid=os.getenv('NEXUS_PREMIUM_REQUEST_GUILD_ID','');cid=os.getenv('NEXUS_PREMIUM_REQUEST_CATEGORY_ID','')
        if plan not in PLANS or recipient==uid:raise ValueError('Selecciona un plan y otro usuario de Discord.')
        from nexus_commerce import catalog
        item=catalog()[plan]
        if not item['enabled']:raise ValueError('Plan no disponible.')
        if not gid.isdigit():raise ValueError('Solicitudes no disponibles. Contacta con soporte.')
        g=bot.get_guild(int(gid));category=g.get_channel(int(cid)) if g and cid.isdigit() else None
        if not g or not g.me or not g.me.guild_permissions.manage_channels or (cid and not isinstance(category,discord.CategoryChannel)):raise ValueError('Servidor de soporte no disponible.')
        try:buyer=await g.fetch_member(uid);target=await bot.fetch_user(recipient)
        except discord.HTTPException:raise ValueError('Únete al servidor de soporte y comprueba el ID del destinatario.') from None
        if target.bot:raise ValueError('El regalo debe ser para una persona.')
        async with bot.v14_lock:
            data=gifts();pending=[r for r in data.values() if r['buyer']==str(uid) and r['status']=='pending']
            if len(pending)>=3:raise ValueError('Ya tienes tres solicitudes pendientes.')
            if any(r['recipient']==str(recipient) and r['plan']==plan for r in pending):raise ValueError('Ya existe una solicitud para este destinatario y plan.')
            id=uuid.uuid4().hex;row=dict(id=id,buyer=str(uid),recipient=str(recipient),plan=plan,status='pending',created=int(time.time()),channel='')
            c=await g.create_text_channel('regalo-'+id[:8],category=category,topic='Nexus Premium gift:'+id,overwrites={g.default_role:discord.PermissionOverwrite(view_channel=False),buyer:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True),g.me:discord.PermissionOverwrite(view_channel=True,send_messages=True,embed_links=True,attach_files=True)},reason='Nexus Premium gift request')
            row['channel']=c.jump_url;data=gifts();data[id]=row;atomic_json(GIFTS,data)
            try:await notice(c,'♛ Regalo Premium',f'Solicitud: `{id}`\nComprador: `{uid}`\nDestinatario: `{recipient}`\nPlan: **{item["name"]}** · ${item["price"]} USD / 30 días.\nSin cobro automático. El staff debe comprobar el pago antes de aprobar en el panel.','premium')
            except discord.HTTPException:pass
            return row
    if op in ('gift_approve','gift_cancel'):
        async with bot.v14_lock:
            data=gifts();row=data.get(p.get('id'))
            if not row or row['status']!='pending':raise ValueError('Solicitud no disponible.')
            if op=='gift_cancel':
                if row['buyer']!=str(uid) and not bot.premium_manager(uid):raise PermissionError()
                row['status']='cancelled';atomic_json(GIFTS,data);return row
            if not bot.premium_manager(uid) or p.get('payment_verified') is not True:raise PermissionError('Solo el staff autorizado puede confirmar un pago.')
            bot.premium.grant_gift(row['recipient'],row['plan'],30,uid,row['id'])
            row.update(status='approved',approved_at=int(time.time()),staff=str(uid));atomic_json(GIFTS,data)
        # Notify only after the entitlement was persisted.
        try:target=bot.get_user(int(row['recipient'])) or await bot.fetch_user(int(row['recipient']));await notice(target,'♛ Recibiste Nexus Premium',f'Tu regalo **{PLANS[row["plan"]]["name"]}** de 30 días está activo.','premium')
        except discord.HTTPException:pass
        return row
    raise ValueError('Acción inválida.')

def spotify_enabled():return bool(os.getenv('SPOTIFY_CLIENT_ID') and os.getenv('SPOTIFY_CLIENT_SECRET'))
def artist_id(v):
    if not isinstance(v,str):raise ValueError('ID de artista inválido.')
    m=re.fullmatch(r'(?:https://open\.spotify\.com/artist/)?([A-Za-z0-9]{22})(?:\?[^\s]*)?',v.strip())
    if not m:raise ValueError('Usa el ID o enlace HTTPS de un artista de Spotify.')
    return m[1]
def spotify_request(artist,token=None):
    import requests
    if not spotify_enabled():raise ValueError('Spotify no está configurado.')
    try:
        if not token:
            r=requests.post('https://accounts.spotify.com/api/token',auth=(os.environ['SPOTIFY_CLIENT_ID'],os.environ['SPOTIFY_CLIENT_SECRET']),data={'grant_type':'client_credentials'},timeout=8,allow_redirects=False);r.raise_for_status();token=r.json()['access_token']
        headers={'Authorization':'Bearer '+token};r=requests.get('https://api.spotify.com/v1/artists/'+artist,headers=headers,timeout=8,allow_redirects=False);r.raise_for_status();name=r.json()['name']
        r=requests.get('https://api.spotify.com/v1/artists/'+artist+'/albums',headers=headers,params={'include_groups':'album,single','market':'CO','limit':10},timeout=8,allow_redirects=False);r.raise_for_status();albums=r.json()['items']
        return {'name':str(name)[:120],'albums':[{'id':str(a['id']),'name':str(a['name'])[:250],'date':str(a.get('release_date','')),'url':'https://open.spotify.com/album/'+str(a['id'])} for a in albums if re.fullmatch(r'[A-Za-z0-9]{22}',str(a.get('id','')))]},token
    except (requests.RequestException,KeyError,TypeError,ValueError):raise ValueError('Spotify no confirmó el artista o el catálogo. Comprueba la aplicación y sus cuotas.') from None
async def artist_action(bot,uid,p):
    id=artist_id(p.get('artist'));row=personal(uid);items=row.setdefault('artists',[])
    if p['action']=='artist_remove':row['artists']=[x for x in items if x['id']!=id];save_personal(uid,row);return
    limit=(1,3,5,10,20)[bot.premium.snapshot(uid)['rank']]
    if len(items)>=limit or any(x['id']==id for x in items):raise ValueError('Cuota agotada o artista ya seguido.')
    result,_=await asyncio.to_thread(spotify_request,id);row=personal(uid);items=row.setdefault('artists',[])
    if len(items)>=limit or any(x['id']==id for x in items):raise ValueError('Cuota agotada o artista ya seguido.')
    items.append({'id':id,'name':result['name'],'seen':[a['id'] for a in result['albums']],'since':datetime.now(timezone.utc).date().isoformat()});save_personal(uid,row)
async def artist_sweep(bot):
    from nexus_v14 import PERSONAL
    import discord
    if not spotify_enabled():return
    now=time.time()
    if now-getattr(bot,'v14_artist_last',0)<21600:return
    bot.v14_artist_last=now;cache={};token=None
    for uid,row in read_json(PERSONAL,{}).items():
        limit=(1,3,5,10,20)[bot.premium.snapshot(uid)['rank']]
        for a in row.get('artists',[])[:limit]:
            try:
                if a['id'] not in cache:
                    if len(cache)>=50:return
                    result,token=await asyncio.to_thread(spotify_request,a['id'],token);cache[a['id']]=result
                fresh=personal(uid);item=next((x for x in fresh.get('artists',[]) if x['id']==a['id']),None)
                if not item:continue
                for album in cache[a['id']]['albums']:
                    if album['id'] in item['seen'] or len(album['date'])!=10 or album['date']<item['since']:continue
                    target=bot.get_user(int(uid)) or await bot.fetch_user(int(uid));await notice(target,'♫ Nuevo lanzamiento',f'**{item["name"]}** — {album["name"]}\n{album["url"]}','music')
                    fresh=personal(uid);current=next((x for x in fresh.get('artists',[]) if x['id']==a['id']),None)
                    if current:current['seen']=list(dict.fromkeys(current['seen']+[album['id']]))[-100:];save_personal(uid,fresh)
            except ValueError:LOG.warning('Spotify catálogo no disponible; se pausa hasta el siguiente ciclo');return
            except discord.HTTPException:continue
