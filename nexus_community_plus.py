"""Opt-in community features; existing storage, no arbitrary external fetching."""
import asyncio, io, logging, time, hashlib
from datetime import datetime, timezone
from urllib.parse import urlsplit
import aiohttp
from nexus_storage import read_json, atomic_json

LOG=logging.getLogger(__name__)
GLOBAL='ng_community_plus.json'
GAMES='ng_freegames_seen.json'
DEFAULTS={'freegames_enabled':False,'freegames_channel':None,'freegames_role':'','freegames_stores':'all','memes_mode':'embed','achievements_enabled':False,'achievements_messages':True,'achievements_replies':True,'achievements_edits':True,'achievements_reactions':True,'achievements_channel':None,'achievements_allow_channels':[],'achievements_ignore_channels':[],'achievements_mode':'embed','achievements_banner':'','achievements_upload':'','boost_notice_enabled':False,'boost_notice_channel':None,'afk_destination':'server','afk_mode':'text','roleplay_enabled':False}
PROMPTS=('Interpreta un narrador de fantasía: crea aventuras, personajes y decisiones; no decidas las acciones del jugador.','Interpreta un compañero de ciencia ficción, con exploración espacial y misterios.','Interpreta un personaje de una comunidad de ficción cotidiana, creativo y amable.')
for n,p in enumerate(PROMPTS,1):DEFAULTS.update({f'roleplay_channel_{n}':None,f'roleplay_prompt_{n}':p})

def settings():return {'freegames':True,'roleplay_provider':'nexus',**read_json(GLOBAL,{})}
def get_cfg(bot,g):return {**DEFAULTS,**bot.v12_get_cfg(g.id)}
def permitted(c,g):
    if not c or not g.me or getattr(c,'guild',None)!=g:return False
    perms=c.permissions_for(g.me)
    return bool(perms.view_channel and (getattr(perms,'send_messages_in_threads',False) if getattr(c,'parent_id',None) and hasattr(c,'archived') else perms.send_messages))
def https(v):
    if not isinstance(v,str) or len(v)>1000:return None
    try:
        p=urlsplit(v);return v if p.scheme=='https' and p.hostname and not p.username and not p.password else None
    except ValueError:return None

def global_status(bot):
    # Keep the former saved roleplay preference for compatibility, but the
    # effective engine is now strictly global, including maintenance.
    return {**settings(),'roleplay_provider':bot.nexus_ai.selected(),'providers':bot.nexus_ai.provider_status()['providers']}
async def global_save(bot,uid,p):
    from nexus_owner_panel import require_owner
    require_owner(uid)
    if set(p)!={'action','freegames','roleplay_provider'} or type(p['freegames']) is not bool:raise ValueError('Configuración inválida.')
    name=p['roleplay_provider']
    if not isinstance(name,str) or name not in (*bot.nexus_ai.providers,'off'):raise ValueError('Proveedor inválido.')
    # Do not allow an old browser or community form to override the engine.
    atomic_json(GLOBAL,{**settings(),'freegames':p['freegames']})
    result=global_status(bot)
    result['cloud_pending']=bool(getattr(getattr(bot,'storage',None),'enabled',False)) and not await bot.storage_checkpoint()
    return result

# Games: check actual live promotion dates, not upcoming or permanently F2P items.
EPIC='https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions?locale=es-CO&country=CO&allowCountries=CO'
GP='https://www.gamerpower.com/api/giveaways?type=game'
DEALS='https://www.cheapshark.com/api/1.0/deals?pageSize=30&upperPrice=30&onSale=1'
DEAL_STORES={'1':'Steam','7':'GOG','8':'Origin','13':'Ubisoft','25':'Epic Games'}
STORES=('steam','gog','itch.io','ubisoft','origin','ea','epic games','epic-games-store')
def timestamp(v):
    try:
        d=datetime.fromisoformat(str(v).replace('Z','+00:00'));return d.replace(tzinfo=d.tzinfo or timezone.utc).timestamp()
    except (ValueError,TypeError,OverflowError):return None

def epic_rows(data,now):
    out=[]
    for g in data.get('data',{}).get('Catalog',{}).get('searchStore',{}).get('elements',[]):
        if not isinstance(g,dict) or g.get('offerType') not in ('BASE_GAME','BUNDLE','EDITION'):continue
        price=(g.get('price') or {}).get('totalPrice') or {}
        if price.get('discountPrice')!=0 or not (price.get('originalPrice') or 0)>0:continue
        slug=g.get('productSlug') or next((x.get('pageSlug') for x in g.get('offerMappings',[]) if x.get('pageSlug')),None)
        if not slug:continue
        import re
        slug=slug.removesuffix('/home')
        if not re.fullmatch(r'[\w-]+',slug):continue
        for group in (g.get('promotions') or {}).get('promotionalOffers',[]):
            for offer in group.get('promotionalOffers',[]):
                start,end=timestamp(offer.get('startDate')),timestamp(offer.get('endDate'))
                if start is None or end is None or not start<=now<end or offer.get('discountSetting',{}).get('discountPercentage')!=0:continue
                out.append(dict(id=f'epic:{g["id"]}:{int(start)}',store='Epic Games',title=str(g['title'])[:200],url='https://store.epicgames.com/es-ES/p/'+slug,image=next((https(i.get('url')) for i in g.get('keyImages',[]) if i.get('type') in ('OfferImageWide','Thumbnail') and https(i.get('url'))),None),end=end,price=str((price.get('fmtPrice') or {}).get('originalPrice') or 'No informado'),source='Epic Games · región Colombia'))
                break
    return out

def gp_rows(data,now):
    out=[]
    for g in data if isinstance(data,list) else []:
        if not isinstance(g,dict) or str(g.get('type','')).lower()!='game' or str(g.get('status','')).lower()!='active':continue
        platform=str(g.get('platforms',''));end=timestamp(g.get('end_date'));url=https(g.get('open_giveaway_url'))
        if not url or not any(x in platform.lower() for x in STORES) or (end is not None and end<=now):continue
        if 'epic' in platform.lower():continue
        if not str(g.get('id','')).isdigit():continue
        out.append(dict(id='gp:'+str(g['id']),store=platform[:150],title=str(g.get('title','Juego gratis'))[:200],url=url,image=https(g.get('image')),end=end,price=str(g.get('worth','No informado'))[:80],source='GamerPower · comprueba disponibilidad regional y condiciones'))
    return out

def deal_rows(data,now):
    rows=[]
    for g in data if isinstance(data,list) else []:
        if not isinstance(g,dict):continue
        store=DEAL_STORES.get(str(g.get('storeID')))
        try: sale=float(g['salePrice']);normal=float(g['normalPrice'])
        except (ValueError,TypeError,KeyError):continue
        if not store or not 0<sale<normal or not g.get('dealID'):continue
        from urllib.parse import quote,unquote
        rows.append(dict(id=f"deal:{g['storeID']}:{g.get('gameID',g['dealID'])}:{sale:.2f}",store=store,title=str(g.get('title','Oferta'))[:200],url='https://www.cheapshark.com/redirect?dealID='+quote(unquote(str(g['dealID'])),safe=''),image=https(g.get('thumb')),end=None,price=f'US${normal:.2f}',sale=f'US${sale:.2f}',source='CheapShark · precios de referencia EE. UU.; confirma región y vigencia'))
    return rows

_cache=[]; _fetched=0; _fetch_lock=asyncio.Lock()
async def games_now():
    global _cache,_fetched
    async with _fetch_lock:
        now=time.time()
        if now-_fetched<300:return [g for g in _cache if not g['end'] or g['end']>now]
        rows=[]; ok=False
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12),headers={'User-Agent':'NexusGuard Free Games/1.0'}) as session:
            for url,parse in ((EPIC,epic_rows),(GP,gp_rows),(DEALS,deal_rows)):
                try:
                    async with session.get(url,allow_redirects=False) as r:
                        if r.status==204:ok=True;continue
                        if r.status!=200:continue
                        raw=bytearray()
                        async for chunk in r.content.iter_chunked(65536):
                            raw.extend(chunk)
                            if len(raw)>4*1024*1024:break
                        if len(raw)>4*1024*1024:continue
                        import json
                        rows.extend(parse(json.loads(raw),now));ok=True
                except Exception as exc:LOG.warning('Free games source: %s',type(exc).__name__)
        if ok:_cache=list({g['id']:g for g in rows}.values());_fetched=now
        return [g for g in _cache if (not g['end'] or g['end']>now) and now-_fetched<3600]

def game_matches(g,c):return c.get('freegames_stores','all')=='all' or c['freegames_stores'] in g['store'].lower()
async def send_game(dest,game,role=None):
    import discord
    e=discord.Embed(title='✦ '+game['title'],url=game['url'],description=('Rebaja detectada. Comprueba el precio final en la tienda.' if game.get('sale') else 'Juego gratuito por tiempo limitado o mientras haya claves. Revisa las condiciones en la tienda.'),color=0x87BBA2)
    e.set_author(name='NEXUSGUARD / FREE GAME WATCH');e.add_field(name='Tienda',value=game['store']);e.add_field(name='Valor habitual',value=game['price']);e.add_field(name='Finaliza',value=f'<t:{int(game["end"])}:F>' if game['end'] else 'Sin fecha confirmada',inline=False)
    if game.get('sale'):e.add_field(name='Precio en oferta',value=game['sale'])
    if game['image']:e.set_image(url=game['image'])
    e.set_footer(text=game['source']);v=discord.ui.View();v.add_item(discord.ui.Button(label='Ver oferta',url=game['url']))
    await dest.send(content=role.mention if role else None,embed=e,view=v,allowed_mentions=discord.AllowedMentions(everyone=False,users=False,roles=[role] if role else False,replied_user=False))

async def games_tick(bot):
    import discord
    from nexus_rate_limits import DISCORD_COOLDOWN
    if not settings()['freegames'] or DISCORD_COOLDOWN.remaining():return
    targets=[(g,get_cfg(bot,g)) for g in bot.guilds];targets=[(g,c) for g,c in targets if c['freegames_enabled'] and not any(c.get(k) for k in ('raid_mode','emergency_mode','lockdown_mode'))]
    if not targets:return
    games=await games_now()
    for g,c in targets:
        if not settings()['freegames'] or DISCORD_COOLDOWN.remaining():return
        c=get_cfg(bot,g)
        if not c['freegames_enabled'] or any(c.get(k) for k in ('raid_mode','emergency_mode','lockdown_mode')):continue
        ch=g.get_channel(c['freegames_channel'] or 0)
        if not permitted(ch,g) or not ch.permissions_for(g.me).embed_links:continue
        role=g.get_role(int(c['freegames_role'] or 0));role=role if role and not role.is_default() and (role.mentionable or ch.permissions_for(g.me).mention_everyone) else None
        for game in [x for x in games if game_matches(x,c)]:
            if DISCORD_COOLDOWN.remaining() or not settings()['freegames']:return
            seen=read_json(GAMES,{});bucket=seen.setdefault(str(g.id),{})
            if game['id'] in bucket:continue
            try:await send_game(ch,game,role)
            except discord.HTTPException as exc:LOG.warning('Free games delivery guild=%s HTTP=%s',g.id,exc.status);continue
            bucket[game['id']]=int(time.time());seen[str(g.id)]={k:v for k,v in bucket.items() if v>time.time()-180*86400};atomic_json(GAMES,seen)
            await asyncio.sleep(.7)
async def games_worker(bot):
    while not bot.is_closed():
        try:
            if bot.is_ready() and getattr(bot,'nexus_initialized',False) and not bot.nexus_maintenance_state():await games_tick(bot)
        except Exception:LOG.exception('Free games worker failed')
        await asyncio.sleep(10*60)

async def roleplay(bot,m):
    import discord,re
    from nexus_v12 import rank
    from nexus_ai import AIError,SECRET
    svc=bot.nexus_ai
    if not svc.enabled:return False  # Explicit requests reach normal maintenance handler; ordinary chat is untouched.
    c=get_cfg(bot,m.guild)
    if not c['roleplay_enabled']:return False
    slot=next((n for n in range(1,4) if str(c[f'roleplay_channel_{n}'])==str(m.channel.id)),None)
    if slot is None:return False
    if not c.get('ai_enabled',True) or any(c.get(k) for k in ('raid_mode','lockdown_mode','emergency_mode')):return True
    if m.author.bot or m.webhook_id or m.attachments or getattr(m.author,'is_timed_out',lambda:False)():return True
    prompt=re.sub(rf'<@!?{bot.user.id}>','',m.content or '').strip()
    from nexus_v142_guard import credential_kind
    if not prompt or len(prompt)>2000 or SECRET.search(prompt) or credential_kind(prompt):return True
    scope=(m.guild.id,m.channel.id,m.author.id);mentions=discord.AllowedMentions.none()
    async def say(t):await m.reply(t[:1900],mention_author=False,allowed_mentions=mentions)
    from nexus_v14 import disabled
    if disabled(bot,m.guild,'ia preguntar'):return True
    if rank(bot,m.guild)<1:
        if bot.nexus_roleplay_notice(m):await say('Roleplay requiere Premium vinculado al servidor y créditos IA personales.')
        return True
    if credential_kind(c[f'roleplay_prompt_{slot}']):return True
    provider=svc.providers.get(svc.selected());generation=svc.generation
    if not provider or not provider.key or not provider.model:
        if bot.nexus_roleplay_notice(m):await say('El proveedor de Roleplay no está configurado.')
        return True
    from nexus_commerce import load,save,wallet,refund_ai
    ticket=None;reserved=False
    try:
        svc.reserve(scope);reserved=True
        d=load();w=wallet(d,m.author.id)
        if w.get('credits',0)<1:raise AIError('Necesitas al menos un crédito IA para Roleplay.')
        w['credits']-=1;save(d);ticket=('credits',str(m.author.id))
        instructions='Actúa en un roleplay ficticio. No ejecutas acciones reales ni accedes a datos privados. No pidas credenciales. Mantén contenido apropiado para una comunidad general. Personaje y escena: '+c[f'roleplay_prompt_{slot}']
        # Separate roleplay history and prompts, but the same global provider.
        history=getattr(bot,'nexus_roleplay_history',{});entry=history.get(scope);stamp=time.monotonic()
        prev=entry[2] if entry and stamp-entry[0]<600 and entry[1]==(provider.name,instructions) else []
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30,connect=5)) as session:
            svc.ensure_current(generation)
            answer,_,_=await svc.request(session,provider,[{'role':'system','content':instructions}]+prev+[{'role':'user','content':prompt}])
        svc.ensure_current(generation)
        history[scope]=(stamp,(provider.name,instructions),(prev+[{'role':'user','content':prompt},{'role':'assistant','content':answer[:2000]}])[-6:]);bot.nexus_roleplay_history=history
        while len(history)>300:history.pop(next(iter(history)))
        ticket=None;await say(answer)
    except asyncio.CancelledError:
        if ticket:refund_ai(ticket)
        raise
    except AIError as exc:
        if ticket:refund_ai(ticket)
        if bot.nexus_roleplay_notice(m):await say(str(exc))
    except Exception as exc:
        if ticket:refund_ai(ticket)
        LOG.warning('Roleplay failed: %s',type(exc).__name__)
        if bot.nexus_roleplay_notice(m):await say('Roleplay no está disponible temporalmente.')
    finally:
        if reserved:svc.active.discard(scope)
    return True

def install(bot,maintenance):
    import discord
    from discord.ext import commands
    bot.nexus_maintenance_state=maintenance
    notices={}
    def notice(m):
        key=(m.guild.id,m.author.id);now=time.monotonic()
        if now-notices.get(key,-1e9)<30:return False
        notices[key]=now
        if len(notices)>1000:notices.pop(next(iter(notices)))
        return True
    bot.nexus_roleplay_notice=notice
    from discord import app_commands
    group=app_commands.Group(name='logros',description='Consulta tus logros y experiencia')
    @group.command(name='personales',description='Muestra tus logros personales y el progreso de este servidor')
    @app_commands.guild_only()
    async def personales(i:discord.Interaction):
        from nexus_v14 import runtime
        row=runtime(i.guild.id);uid=str(i.user.id);c=get_cfg(bot,i.guild)
        lines=['# 🏆 NEXUSGUARD · LOGROS PERSONALES',f'**{discord.utils.escape_markdown(i.user.display_name)}** · {discord.utils.escape_markdown(i.guild.name)}','']
        unlocked=total=0
        for kind,label in [('messages','Mensajes'),('replies','Respuestas'),('edits','Ediciones'),('reactions','Reacciones')]:
            count=int(row.get('achievement_'+kind,{}).get(uid,{}).get('count',0));steps=ACHIEVEMENTS[kind][0]
            unlocked+=sum(count>=n for n in steps);total+=sum(x for n,x in steps.items() if count>=n)
            nxt=next((n for n in steps if count<n),max(steps));filled=min(10,count*10//nxt)
            lines.extend([f'**{label}** · {count}/{nxt} '+('· desactivado' if not c.get('achievements_'+kind,True) else ''),'`'+('█'*filled+'░'*(10-filled))+'`',' · '.join(('✓' if count>=n else '○')+f' {n} (+{xp} XP)' for n,xp in steps.items()),''])
        why=achievement_status(bot,i.guild,i.user,i.channel)
        last=_achievement_trace.get((i.guild.id,i.user.id))
        if last:lines.append(f'**Último mensaje recibido:** <t:{int(last[0])}:R> · {last[1]}')
        lines.extend([f'**Desbloqueados:** {unlocked}/12 · **XP de hitos:** {total}',f'**Canal actual:** {why or "Válido para logros"}',f'**Avisos pendientes:** {len(row.get("achievement_pending",{}).get(uid,[]))}','-# Progreso real guardado · Los mensajes bloqueados por moderación no cuentan.'])
        lang=c.get('control_lang','es')
        translations={
            'en':('PERSONAL ACHIEVEMENTS','Messages','Replies','Edits','Reactions','Unlocked','Milestone XP','Current channel','Pending notices','Valid for achievements','disabled'),
            'pt':('CONQUISTAS PESSOAIS','Mensagens','Respostas','Edições','Reações','Desbloqueadas','XP de conquistas','Canal atual','Avisos pendentes','Válido para conquistas','desativado'),
            'fr':('SUCCÈS PERSONNELS','Messages','Réponses','Modifications','Réactions','Débloqués','XP des succès','Canal actuel','Notifications en attente','Valide pour les succès','désactivé'),
            'de':('PERSÖNLICHE ERFOLGE','Nachrichten','Antworten','Bearbeitungen','Reaktionen','Freigeschaltet','Erfolgs-XP','Aktueller Kanal','Ausstehende Meldungen','Für Erfolge gültig','deaktiviert')}
        source=('LOGROS PERSONALES','Mensajes','Respuestas','Ediciones','Reacciones','Desbloqueados','XP de hitos','Canal actual','Avisos pendientes','Válido para logros','desactivado')
        if lang in translations:
            pairs=dict(zip(source,translations[lang]));lines=[__import__('re').sub('|'.join(map(__import__('re').escape,source)),lambda m:pairs[m.group()],line) if n!=1 else line for n,line in enumerate(lines)]
        await i.response.send_message('\n'.join(lines),ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
    bot.tree.add_command(group)
    @bot.listen('on_ready')
    async def achievement_ready():
        task=getattr(bot,'nexus_achievement_retry_task',None)
        if task is None or task.done():bot.nexus_achievement_retry_task=asyncio.create_task(achievement_retry_worker(bot))
    @bot.hybrid_command(name="freegames_now",description='Consulta juegos gratuitos activos')
    async def freegames_now(ctx):
        if not settings()['freegames'] or maintenance():return await ctx.send('Free Game Watch está desactivado temporalmente.',ephemeral=True)
        if ctx.interaction and not ctx.interaction.response.is_done():await ctx.defer()
        rows=await games_now()
        if not rows:return await ctx.send('No hay ofertas verificadas disponibles o las fuentes están temporalmente fuera de servicio.')
        e=discord.Embed(title='✦ Juegos gratuitos y rebajas',description='Consulta las condiciones y disponibilidad regional.',color=0x87BBA2)
        for game in rows[:10]:e.add_field(name=game['title'],value=f'[{game["store"]}]({game["url"]}) · '+(game.get('sale') or 'Gratis')+(f' · Hasta <t:{int(game["end"])}:R>' if game['end'] else ''),inline=False)
        await ctx.send(embed=e,allowed_mentions=discord.AllowedMentions.none())

async def boost(bot,b,a):
    import discord
    if b.premium_since or not a.premium_since or a.bot:return
    if not getattr(bot,'nexus_initialized',False):return
    c=get_cfg(bot,a.guild);ch=a.guild.get_channel(c['boost_notice_channel'] or 0)
    if c['boost_notice_enabled'] and permitted(ch,a.guild):
        await ch.send(f'✦ ¡Gracias por impulsar **{discord.utils.escape_markdown(a.guild.name)}**, {a.mention}!\nTu boost ayuda a que esta comunidad siga creciendo. 💚',allowed_mentions=discord.AllowedMentions(everyone=False,roles=False,users=[a],replied_user=False))

# Lifetime milestones. Preserve the previous reaction record schema verbatim.
ACHIEVEMENTS={
    'reactions':({5:10,25:20,100:40},3,'Reaccionaste a {count} mensajes distintos'),
    'messages':({25:10,100:25,500:50},0,'Enviaste {count} mensajes'),
    'replies':({5:10,25:20,100:40},0,'Respondiste a {count} mensajes distintos'),
    'edits':({5:5,20:10,50:20},60,'Editaste {count} mensajes distintos'),
}

def achievement_label(kind,count):
    return ACHIEVEMENTS[kind][2].format(count=count)

def advance_achievement(row,uid,kind,event_id,now,digest=None):
    """Pure synchronous transition; the caller saves counters and XP together.
    Keep every counted ID up to the final milestone, including across restarts.
    No message content is persisted. Existing reaction counts remain unchanged.
    """
    milestones,cooldown,_=ACHIEVEMENTS[kind]
    users=row.setdefault('achievement_reactions' if kind=='reactions' else 'achievement_'+kind,{})
    record=users.setdefault(str(uid),{'ids':[],'count':0,'last':0})
    if record['count']>=max(milestones) or str(event_id) in record['ids'] or (cooldown and now-record['last']<cooldown):return None
    if digest and digest==record.get('digest') and (kind not in ('messages','replies') or now-record.get('last',0)<10):return None
    record['ids'].append(str(event_id));record['count']+=1;record['last']=now
    if digest:record['digest']=digest
    count=record['count']
    return count,milestones.get(count,0)

def activity_events(message,before=None):
    """Recognize real text activity, not embed refreshes or repeated edits.
    Replies count only when Discord supplied the referenced human message.
    """
    import discord
    if getattr(message,'webhook_id',None) or message.author.bot:return []
    body=' '.join((message.content or '').casefold().split())
    if not body and not getattr(message,'attachments',None) and not getattr(message,'stickers',None):return []
    digest=hashlib.sha256(body.encode('utf-8')).hexdigest() if body else None
    if before is not None:
        old=' '.join((before.content or '').casefold().split())
        if len(body)<3 or old==body or (discord.utils.utcnow()-message.created_at).total_seconds()>86400:return []
        return [('edits',message.id,digest)]
    if message.type not in (discord.MessageType.default,discord.MessageType.reply):return []
    events=[('messages',message.id,digest)]
    ref=getattr(message,'reference',None);target=getattr(ref,'resolved',None) or getattr(ref,'cached_message',None)
    if (message.type==discord.MessageType.reply and isinstance(target,discord.Message)
            and target.guild==message.guild and target.channel.id==message.channel.id
            and not target.author.bot and target.author.id!=message.author.id):
        events.append(('replies',target.id,digest))
    return events

# Prevent concurrent delivery attempts for the same member. XP and milestones
# are persisted before any Discord/network await; only notices are retried.
_achievement_delivering=set()

def achievement_channel(g,raw):
    try:return (getattr(g,'get_channel_or_thread',g.get_channel))(int(raw or 0))
    except (TypeError,ValueError):return None

async def deliver_achievement_pending(g,m,ch,c):
    from nexus_v14 import runtime,save_runtime
    key=(g.id,m.id);uid=str(m.id)
    if key in _achievement_delivering:return
    _achievement_delivering.add(key)
    try:
        while True:
            row=runtime(g.id); pending=row.get('achievement_pending',{}).get(uid,[])
            if not pending:return
            entry=pending[0];now=time.time()
            if now-entry.get('attempt',0)<30:return
            # Explicit destination is respected even if it becomes unavailable.
            dest=achievement_channel(g,c.get('achievements_channel')) if c.get('achievements_channel') else (achievement_channel(g,entry.get('channel')) or ch)
            if not permitted(dest,g):
                entry['attempt']=now;save_runtime(g.id,row)
                LOG.warning('Achievement notice pending guild=%s: notification channel unavailable',g.id)
                return
            entry['attempt']=now;save_runtime(g.id,row)
            try:await achievement_notice(dest,m,c,entry['count'],entry['reward'],entry['kind'])
            except Exception:
                LOG.exception('Achievement notice pending guild=%s',g.id);return
            # Re-read after await so other messages/XP updates are not lost.
            row=runtime(g.id); queue=row.get('achievement_pending',{}).get(uid,[])
            queue[:]=[x for x in queue if (x['kind'],x['count'])!=(entry['kind'],entry['count'])]
            if not queue:row.get('achievement_pending',{}).pop(uid,None)
            save_runtime(g.id,row)
    finally:_achievement_delivering.discard(key)

def achievement_status(bot,g,m,ch):
    from nexus_v14 import cfg
    if not getattr(bot,'nexus_initialized',False):return 'El bot está iniciando.'
    if not g or not m or m.bot or m.guild!=g:return 'Solo miembros humanos del servidor.'
    if m.is_timed_out():return 'Tu cuenta tiene un timeout activo.'
    c=get_cfg(bot,g)
    if not c['achievements_enabled']:return 'Logros desactivados.'
    if any(c.get(k) for k in ('raid_mode','emergency_mode','lockdown_mode')):return 'Modo de seguridad activo.'
    if not ch or not g.me or getattr(ch,'guild',None)!=g or not ch.permissions_for(g.me).view_channel:return 'NexusGuard no puede ver este canal.'
    ids={str(ch.id)}
    parent=getattr(ch,'parent_id',None)
    if parent:ids.add(str(parent))
    if c.get('captcha') and str(c.get('captcha_channel')) in ids:return 'Canal de verificación.'
    s=cfg(bot,g).get('levels',{})
    if not s.get('enabled'):return 'Niveles y XP desactivados.'
    if ids.intersection(map(str,s.get('ignore_channels') or [])):return 'Canal excluido de XP.'
    if {str(r.id) for r in m.roles}.intersection(map(str,s.get('ignore_roles') or [])):return 'Tu rol está excluido de XP.'
    allowed=set(map(str,c.get('achievements_allow_channels') or []))
    ignored=set(map(str,c.get('achievements_ignore_channels') or []))
    if ids & ignored:return 'Canal excluido de logros.'
    if allowed and not ids & allowed:return 'Canal no incluido en logros.'
    xp_allowed=set(map(str,s.get('allow_channels') or []))
    if not allowed and xp_allowed and not ids & xp_allowed:return 'Canal no incluido en XP.'
    if not allowed and not ch.permissions_for(g.default_role).view_channel:return 'Canal privado: selecciónalo explícitamente en Logros.'
    return None

async def achievement_retry_worker(bot):
    from nexus_v14 import RUNTIME
    from nexus_rate_limits import DISCORD_COOLDOWN
    while not bot.is_closed():
        await asyncio.sleep(45)
        if not bot.is_ready() or not getattr(bot,'nexus_initialized',False) or bot.nexus_maintenance_state() or DISCORD_COOLDOWN.remaining():continue
        try:
            rows=read_json(RUNTIME,{})
            budget=25
            for g in bot.guilds:
                c=get_cfg(bot,g)
                if not c['achievements_enabled'] or any(c.get(k) for k in ('raid_mode','emergency_mode','lockdown_mode')):continue
                for uid,queue in rows.get(str(g.id),{}).get('achievement_pending',{}).items():
                    if budget<=0 or DISCORD_COOLDOWN.remaining():break
                    if not queue:continue
                    m=g.get_member(int(uid));ch=achievement_channel(g,queue[0].get('channel'))
                    if not m or (not c.get('achievements_channel') and not ch):continue
                    budget-=1
                    await deliver_achievement_pending(g,m,ch,c)
                    await asyncio.sleep(.3)
        except Exception:LOG.exception('Achievement retry worker')

async def award_activity(bot,g,m,ch,events):
    from nexus_v14 import runtime,save_runtime,cfg,level_for,apply_level_rewards,announce_level
    if achievement_status(bot,g,m,ch):return
    c=get_cfg(bot,g);s=cfg(bot,g).get('levels',{})
    events=[e for e in events if c.get('achievements_'+e[0],True)]
    if not events:return
    row=runtime(g.id);now=time.time();earned=[];changed=False
    for kind,event_id,digest in events:
        result=advance_achievement(row,m.id,kind,event_id,now,digest)
        if result is None:continue
        changed=True;count,reward=result
        if reward:earned.append((kind,count,reward))
    old=new=xp=0
    if earned:
        x=row.setdefault('xp',{}).setdefault(str(m.id),{'xp':0,'last':0,'last_voice':0})
        old=level_for(x['xp']);x['xp']+=sum(e[2] for e in earned);xp=x['xp'];new=level_for(xp)
        queue=row.setdefault('achievement_pending',{}).setdefault(str(m.id),[])
        queue.extend({'kind':kind,'count':count,'reward':reward,'attempt':0,'channel':str(ch.id)} for kind,count,reward in earned)
    if changed:save_runtime(g.id,row)
    if row.get('achievement_pending',{}).get(str(m.id)):
        await deliver_achievement_pending(g,m,ch,c)
    if new>old:
        await apply_level_rewards(m,s,new)
        dest=achievement_channel(g,c.get('achievements_channel')) if c.get('achievements_channel') else ch
        target=achievement_channel(g,s['channel']) if s.get('channel') else dest
        if permitted(target,g):await announce_level(bot,target,m,old,new,xp)

async def reaction(bot,payload):
    g=bot.get_guild(payload.guild_id or 0)
    if not g:return
    await award_activity(bot,g,getattr(payload,'member',None),achievement_channel(g,payload.channel_id),[('reactions',payload.message_id,None)])

_achievement_trace={}
def trace_activity(message,status):
    if not getattr(message,'guild',None) or getattr(message.author,'bot',False):return
    key=(message.guild.id,message.author.id)
    _achievement_trace[key]=(time.time(),status)
    if len(_achievement_trace)>10000:_achievement_trace.pop(next(iter(_achievement_trace)))

async def message_activity(bot,message,before=None):
    if not message.guild:return
    why=achievement_status(bot,message.guild,message.author,message.channel)
    if why:
        if before is None:trace_activity(message,why)
        return
    events=activity_events(message,before)
    if not events:
        if before is None:trace_activity(message,'Mensaje sin actividad válida (tipo de mensaje o contenido).')
        return
    from nexus_v14 import runtime
    uid=str(message.author.id)
    old=runtime(message.guild.id).get('achievement_messages',{}).get(uid,{}).get('count',0) if before is None else 0
    await award_activity(bot,message.guild,message.author,message.channel,events)
    if before is None:
        count=runtime(message.guild.id).get('achievement_messages',{}).get(uid,{}).get('count',0)
        trace_activity(message,f'Mensaje registrado: {count}.' if count>old else 'No sumó: categoría desactivada, mensaje repetido o meta final completada.')

def achievement_card(name,avatar,count,reward,kind='reactions'):
    from PIL import Image,ImageDraw,ImageFilter
    from nexus_member_cards import circle_avatar,load_image
    from nexus_unicode_cards import textfit
    im=Image.new('RGB',(1000,360),'#101816');a=Image.new('RGBA',im.size);d=ImageDraw.Draw(a);d.ellipse((-180,-180,620,480),fill=(43,106,78,160));im=Image.alpha_composite(im.convert('RGBA'),a.filter(ImageFilter.GaussianBlur(95)));d=ImageDraw.Draw(im);d.rounded_rectangle((12,12,987,347),radius=30,outline='#688D7B',width=2);circle_avatar(im,load_image(avatar,(220,220)),name,48,70,220);d=ImageDraw.Draw(im);textfit(d,'NEXUS / ACHIEVEMENT UNLOCKED',(315,62),620,22,'#9DD6B6',True);textfit(d,name,(315,132),640,52,'white',True);textfit(d,achievement_label(kind,count),(315,207),640,33,'#DFEAE4');d.rounded_rectangle((315,252,940,312),radius=24,fill='#203D30');textfit(d,f'+{reward} XP  ·  LOGRO DESBLOQUEADO',(627,282),590,27,'#B4E8C6',True,'mm');out=io.BytesIO();im.convert('RGB').save(out,'PNG');return out.getvalue()
async def achievement_notice(dest,m,c,count,reward,kind='reactions'):
    import discord
    mention=discord.AllowedMentions(everyone=False,roles=False,users=[m],replied_user=False)
    body=f'✦ ¡Logro desbloqueado, {m.mention}! {achievement_label(kind,count)}. **+{reward} XP**.'
    permissions=dest.permissions_for(m.guild.me)
    files=[];card=None;extra=None;url=https(c.get('achievements_banner'))
    try:
        if permissions.attach_files:
            try:
                from nexus_rank_card import avatar_bytes
                avatar=await avatar_bytes(m)
                raw=await asyncio.to_thread(achievement_card,m.display_name,avatar,count,reward,kind)
                card=discord.File(io.BytesIO(raw),filename='nexus-achievement.png');files.append(card)
            except Exception:LOG.exception('Achievement card unavailable; sending notice without card')
            if c.get('achievements_upload'):
                try:
                    from nexus_embed_studio import validate_upload
                    data=validate_upload(c['achievements_upload']);ext='gif' if data.startswith(b'GIF') else 'png' if data.startswith(b'\x89PNG') else 'jpg'
                    extra=discord.File(io.BytesIO(data),filename='nexus-achievement-banner.'+ext);files.append(extra)
                except Exception:LOG.exception('Achievement banner unavailable; sending notice without banner')
        try:
            if c['achievements_mode']=='embed' and permissions.embed_links:
                e=discord.Embed(title='✦ Nuevo logro',description=f'{achievement_label(kind,count)}\n**+{reward} XP**',color=0x87BBA2);e.set_thumbnail(url=m.display_avatar.url)
                if card:e.set_image(url='attachment://nexus-achievement.png')
                embeds=[e]
                if extra or url:
                    banner=discord.Embed(color=0x87BBA2);banner.set_image(url='attachment://'+extra.filename if extra else url);embeds.append(banner)
                await dest.send(content=m.mention,embeds=embeds,files=files,allowed_mentions=mention)
            else:await dest.send(content=body+('\n'+url if url else ''),files=files,allowed_mentions=mention)
        except discord.HTTPException as exc:
            # Only retry definite client rejections, not ambiguous network/5xx errors.
            if exc.status not in (400,403,413) or (not files and c['achievements_mode']!='embed'):raise
            await dest.send(content=body,allowed_mentions=mention)
    finally:
        for file in files:file.close()
