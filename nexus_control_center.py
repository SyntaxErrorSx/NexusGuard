"""Guild-scoped control center. No automatic privilege grants or invitation creation."""
import asyncio
import logging
import time
from datetime import datetime, timezone
import discord
from nexus_storage import read_json, atomic_json
from nexus_audit_logs import staff_channel, effective, CHANNEL_KEYS
from config import OWNER_IDS

LOG=logging.getLogger(__name__)
GLOBAL_FILE='ng_owner_defense_logs.json'
GROUPS=('general','edit','delete','voice','staff','members')
LANGS=('es','en','pt','de','fr')
JOIN_PREVIEW={}

def has_entry(member, cfg, key):
    if not member or not getattr(member,'id',None):return False
    row=cfg.get(key,{}) or {}
    return str(member.id) in row.get('users',[]) or any(str(r.id) in row.get('roles',[]) for r in getattr(member,'roles',()) if not getattr(r,'is_default',lambda:False)())

def exempt(member,cfg):
    return has_entry(member,cfg,'control_whitelist')

def trusted(member,cfg):
    return has_entry(member,cfg,'control_trust')

def security_allowed(member,guild,cfg):
    if member.id==guild.owner_id or member.id in OWNER_IDS:return True
    from nexus_privacy import staff_allowed
    return staff_allowed(member,guild) and (not cfg.get('control_trust_only',False) or trusted(member,cfg))

def global_config():
    return read_json(GLOBAL_FILE,{})

def owner_destination(guild, channel, actor):
    from nexus_bot_joins import channel_ok
    return bool(actor and actor.id in OWNER_IDS and guild.owner_id==actor.id and isinstance(channel,discord.TextChannel) and channel_ok(guild,channel,actor))

def save_global(guild,actor,channel):
    if actor.id not in OWNER_IDS:raise PermissionError('Solo el owner global.')
    if channel is not None and not owner_destination(guild,channel,actor):raise ValueError('Selecciona un canal de texto de tu servidor donde NexusGuard pueda enviar mensajes, embeds y archivos.')
    previous=global_config()
    result={'guild_id':str(guild.id),'channel_id':str(channel.id),'owner_id':str(actor.id)} if channel else {}
    result['counts']=previous.get('counts',{'incidents':0,'confirmed_sanctions':0})
    result['join_mode']=previous.get('join_mode','embed')
    result['bot_join_mode']=previous.get('bot_join_mode','embed')
    atomic_json(GLOBAL_FILE,result);return result

async def global_incident(bot,guild,system,actor,count,outcome,detail,inviter=None):
    """Best effort, confirmed facts only. Never forward message content or secrets."""
    try:
        row=global_config()
        if not row.get('guild_id'):return
        target=bot.get_guild(int(row['guild_id']))
        if not target:return
        channel=target.get_channel(int(row.get('channel_id',0)));owner=target.get_member(int(row.get('owner_id',0))) or getattr(target,'owner',None)
        if not owner_destination(target,channel,owner):return
        counts=row.setdefault('counts',{'incidents':0,'confirmed_sanctions':0})
        counts['incidents']+=1
        if outcome.startswith('Baneo confirmado') or outcome.endswith('roles peligrosos retirados.') or outcome.startswith('Expulsión confirmada'):counts['confirmed_sanctions']+=1
        atomic_json(GLOBAL_FILE,row)
        e=discord.Embed(title=f'✦ {system} · Incidente detectado',color=0xD4AF60,timestamp=datetime.now(timezone.utc))
        e.add_field(name='Servidor',value=f'{guild.name[:100]} · `{guild.id}`',inline=False)
        e.add_field(name='Responsable de auditoría',value=f'{str(actor)[:100]} · `{actor.id}`' if actor else 'No identificado (entradas masivas)',inline=False)
        e.add_field(name='Tipo de cuenta',value=('Bot' if actor.bot else 'Usuario') if actor and hasattr(actor,'bot') else 'No confirmado')
        e.add_field(name='Agregado por',value=f'{str(inviter)[:100]} · `{inviter.id}`' if inviter else 'No confirmado por Discord')
        e.add_field(name='Actividad detectada',value=str(count))
        e.add_field(name='Resultado confirmado',value=str(outcome)[:1024],inline=False)
        e.add_field(name='Estado de defensa',value=str(detail)[:1024],inline=False)
        e.add_field(name='Incidentes registrados',value=str(counts['incidents']))
        e.add_field(name='Sanciones confirmadas',value=str(counts['confirmed_sanctions']))
        from nexus_embed_studio import event_style
        event_style(e,bot,target,'evento defensa global')
        await channel.send(embed=e,allowed_mentions=discord.AllowedMentions.none())
    except Exception:LOG.warning('Global defense incident delivery failed',exc_info=True)

async def bot_inviter(guild,actor):
    if not getattr(actor,'bot',False) or not guild.me or not guild.me.guild_permissions.view_audit_log:return None
    try:
        async for entry in guild.audit_logs(limit=20,action=discord.AuditLogAction.bot_add):
            if getattr(entry.target,'id',None)==actor.id:return entry.user
    except discord.HTTPException:pass
    return None

async def private_channel(guild,actor,name):
    if not guild.me or not guild.me.guild_permissions.manage_channels:raise ValueError('Falta Gestionar canales.')
    for ch in guild.text_channels:
        if ch.name==name:
            if staff_channel(guild,ch,actor):return ch
            raise ValueError('Ya existe un canal con ese nombre que no es privado. Selecciona otro.')
    return await guild.create_text_channel(name,overwrites={guild.default_role:discord.PermissionOverwrite(view_channel=False),guild.me:discord.PermissionOverwrite(view_channel=True,send_messages=True,embed_links=True,attach_files=True)},reason='NexusGuard · Configuración del propietario')

async def manage(bot,guild,actor,cfg,payload,save,legacy=None):
    from nexus_privacy import staff_allowed
    if not staff_allowed(actor,guild):raise PermissionError()
    owner=actor.id==guild.owner_id
    def snapshot():
        return dict(owner=owner,global_owner=actor.id in OWNER_IDS,enabled=cfg.get('control_audit_enabled',True),categories=cfg.get('control_audit_categories',list(GROUPS)),log_channel=str(cfg.get('audit_log_general',legacy) or ''),notice_channel=str(cfg.get('control_notice_channel') or ''),trust=cfg.get('control_trust',{'users':[],'roles':[]}),trust_only=cfg.get('control_trust_only',False),trust_links=cfg.get('control_trust_links',False),trust_invites=cfg.get('control_trust_invites',False),whitelist=cfg.get('control_whitelist',{'users':[],'roles':[]}),lang=cfg.get('control_lang','es'),translation=cfg.get('control_translation','normal'),invite=cfg.get('control_share_invite',False),join_mode=cfg.get('control_join_mode','embed'),global_log=global_config() if actor.id in OWNER_IDS else {},join_channel=str(cfg.get('nexus_join_channel') or '') if actor.id in OWNER_IDS else '',channels=[{'id':str(c.id),'name':c.name} for c in guild.text_channels if staff_channel(guild,c,actor)],owner_channels=[{'id':str(c.id),'name':c.name} for c in guild.text_channels if owner_destination(guild,c,actor)],roles=[{'id':str(r.id),'name':r.name} for r in guild.roles if not r.is_default() and not r.managed])
    if payload is None:return snapshot()
    if not isinstance(payload,dict):raise ValueError('Solicitud inválida.')
    op=payload.get('action')
    if op=='join_preview' and set(payload)=={'action'}:
        if not owner:raise PermissionError('Solo el dueño del servidor puede compartir su ficha.')
        now=time.monotonic()
        if now-JOIN_PREVIEW.get(guild.id,-1000)<60:raise ValueError('Espera un minuto antes de reenviar la ficha.')
        JOIN_PREVIEW[guild.id]=now
        from nexus_bot_joins import notify_nexus
        # Reuse the owner's configured destination; no new invites are created.
        configs=getattr(bot,'v12_all_cfg',lambda:{guild.id:cfg})()
        if not await notify_nexus(bot,guild,configs,send_owner_dm=False):raise ValueError('El owner global aún no tiene un destino disponible o el bot no puede enviar allí.')
        return snapshot()
    if op=='join_destination' and set(payload)=={'action','channel'}:
        if actor.id not in OWNER_IDS or not owner:raise PermissionError('Solo el owner global en su servidor.')
        cid=payload['channel'];ch=guild.get_channel(int(cid)) if str(cid).isdigit() else None
        if cid:
            if not owner_destination(guild,ch,actor):raise ValueError('Selecciona un canal de texto accesible de tu servidor.')
        configs=getattr(bot,'v12_all_cfg',lambda:{guild.id:cfg})()
        previous=[(entry,'nexus_join_channel' in entry,entry.get('nexus_join_channel')) for entry in configs.values()]
        if not any(entry is cfg for entry,_,_ in previous):previous.append((cfg,'nexus_join_channel' in cfg,cfg.get('nexus_join_channel')))
        if ch:
            for entry,_,_ in previous:entry.pop('nexus_join_channel',None)
        cfg['nexus_join_channel']=ch.id if ch else None
        try:save()
        except Exception:
            for entry,had,old in previous:
                if had:entry['nexus_join_channel']=old
                else:entry.pop('nexus_join_channel',None)
            raise
        return snapshot()
    if op=='global_log' and set(payload)=={'action','channel'}:
        cid=payload['channel'];ch=guild.get_channel(int(cid)) if str(cid).isdigit() else None
        if cid and not ch:raise ValueError('Canal inexistente.')
        save_global(guild,actor,ch);return snapshot()
    if not owner:raise PermissionError('Solo el propietario del servidor puede cambiar este ajuste.')
    patch={}
    if op=='audit' and set(payload)=={'action','enabled','categories','channel'}:
        enabled=payload['enabled'];cats=payload['categories'];cid=payload['channel']
        if type(enabled) is not bool or not isinstance(cats,list) or any(x not in GROUPS for x in cats):raise ValueError('Categorías inválidas.')
        ch=None
        if cid:
            ch=guild.get_channel(int(cid)) if str(cid).isdigit() else None
            if not staff_channel(guild,ch,actor):raise ValueError('Selecciona un canal privado.')
        elif enabled:ch=await private_channel(guild,actor,'nexus-bitacora')
        patch={'control_audit_enabled':enabled,'control_audit_categories':list(dict.fromkeys(cats))}
        if ch:patch.update({k:ch.id for k in CHANNEL_KEYS})
    elif op=='notice' and set(payload)=={'action','channel'}:
        cid=payload['channel'];ch=None
        if cid=='create':ch=await private_channel(guild,actor,'nexus-avisos-staff')
        elif cid:
            ch=guild.get_channel(int(cid)) if str(cid).isdigit() else None
            if not staff_channel(guild,ch,actor):raise ValueError('Selecciona un canal privado.')
        patch={'control_notice_channel':ch.id if ch else None,'control_notice_enabled':True}
    elif op in ('trust','whitelist') and set(payload)=={'action','kind','id','add'}:
        kind=payload['kind'];uid=str(payload['id']);add=payload['add']
        if kind not in ('users','roles') or not uid.isascii() or not uid.isdigit() or not 15<=len(uid)<=22 or type(add) is not bool:raise ValueError('ID inválido.')
        key='control_'+op;row={k:list(v) for k,v in cfg.get(key,{'users':[],'roles':[]}).items()};items=row.setdefault(kind,[])
        if add:
            try:obj=guild.get_role(int(uid)) if kind=='roles' else await guild.fetch_member(int(uid))
            except discord.NotFound:raise ValueError('El miembro no pertenece al servidor.') from None
            except discord.HTTPException:raise RuntimeError('Discord no disponible') from None
            if not obj or (kind=='roles' and (obj.is_default() or obj.managed)) or (op=='trust' and kind=='users' and obj.bot):raise ValueError('Miembro o rol inválido.')
            if uid not in items:
                if len(items)>=(50 if kind=='users' else 25):raise ValueError('Límite alcanzado.')
                items.append(uid)
        else:row[kind]=[x for x in items if x!=uid]
        patch={key:row}
    elif op=='trust_only' and set(payload)=={'action','enabled'} and type(payload['enabled']) is bool:patch={'control_trust_only':payload['enabled']}
    elif op=='trust_permissions' and set(payload)=={'action','links','invites'} and type(payload['links']) is bool and type(payload['invites']) is bool:patch={'control_trust_links':payload['links'],'control_trust_invites':payload['invites']}
    elif op=='language' and set(payload)=={'action','lang','mode'}:
        if payload['lang'] not in LANGS or payload['mode'] not in ('normal','soft'):raise ValueError('Idioma o modo inválido.')
        patch={'control_lang':payload['lang'],'control_translation':payload['mode']}
    elif op=='join' and set(payload)=={'action','invite','mode'}:
        if type(payload['invite']) is not bool or payload['mode'] not in ('embed','text'):raise ValueError('Formato inválido.')
        patch={'control_share_invite':payload['invite'],'control_join_mode':payload['mode']}
    else:raise ValueError('Acción inválida.')
    old=dict(cfg);cfg.update(patch)
    try:save()
    except Exception:cfg.clear();cfg.update(old);raise
    return snapshot()

async def health_loop(bot,get_cfg):
    await bot.wait_until_ready();seen={}
    while not bot.is_closed():
        if getattr(bot,'nexus_initialized',False):
            for guild in list(bot.guilds):
                try:
                    cfg=get_cfg(guild.id);cid=cfg.get('control_notice_channel')
                    if not cid and not cfg.get('control_notice_enabled'):continue
                    channel=guild.get_channel(int(cid)) if cid else None;issues=[]
                    if cid and not staff_channel(guild,channel):issues.append('Canal privado de avisos eliminado o sin permisos.')
                    for key in ('captcha_channel','welcome_channel','audit_log_general','audit_log_staff'):
                        if cfg.get(key) and not guild.get_channel(int(cfg[key])):issues.append(f'Canal configurado no disponible: {key}.')
                    for key in ('captcha_pending_role','captcha_verified_role'):
                        if cfg.get(key) and not guild.get_role(int(cfg[key])):issues.append(f'Rol configurado no disponible: {key}.')
                    if guild.me:
                        for perm in ('view_audit_log','manage_roles','manage_channels','send_messages','embed_links','ban_members','kick_members','manage_messages'):
                            if not getattr(guild.me.guild_permissions,perm,False):issues.append(f'Permiso del bot ausente: {perm}.')
                    fingerprint=tuple(issues);prev=seen.get(guild.id)
                    if not issues:seen.pop(guild.id,None);continue
                    if prev and prev[0]==fingerprint and time.monotonic()-prev[1]<86400:continue
                    e=discord.Embed(title='✦ NexusGuard · Revisión de configuración',description='\n'.join('• '+i for i in issues)+'\n\nRevisa la auditoría de permisos desde el dashboard.',color=0xE2B36D)
                    destination=channel if staff_channel(guild,channel) else guild.owner
                    if destination:
                        from nexus_event_studio import decorate
                        decorate(e,bot,guild,'notice_health')
                        await destination.send(embed=e,allowed_mentions=discord.AllowedMentions.none());seen[guild.id]=(fingerprint,time.monotonic())
                except Exception:LOG.warning('Health check failed for guild %s',guild.id)
                finally:await asyncio.sleep(.2)
        await asyncio.sleep(300)

def install(bot,get_cfg):
    @bot.tree.command(name='antinukelogs',description='Owner global: destino de incidentes AntiRaid y AntiNuke')
    async def configure(i:discord.Interaction,canal:discord.TextChannel|None=None):
        if i.user.id not in OWNER_IDS or not i.guild:return await i.response.send_message('Solo el owner global.',ephemeral=True)
        try:save_global(i.guild,i.user,canal)
        except (ValueError,PermissionError) as exc:return await i.response.send_message(str(exc),ephemeral=True)
        await i.response.send_message('Destino guardado.' if canal else 'Registro global desactivado.',ephemeral=True)
    @bot.listen('on_ready')
    async def ready():
        task=getattr(bot,'control_health_task',None)
        if not task or task.done():bot.control_health_task=asyncio.create_task(health_loop(bot,get_cfg))

async def publish_news_notice(bot,get_cfg,news):
    from nexus_rate_limits import DISCORD_COOLDOWN
    from nexus_embed_studio import event_style
    for guild in list(bot.guilds):
        try:
            if DISCORD_COOLDOWN.remaining():return
            dest=news.get('destination','staff')
            name='nexus-avisos-staff' if dest=='staff' else 'avisos-nexus'
            ch=next((c for c in guild.text_channels if c.name==name),None)
            if not ch or not guild.me:continue
            perms=ch.permissions_for(guild.me)
            if not (perms.view_channel and perms.send_messages and (news.get('format','embed')=='text' or perms.embed_links)):continue
            if dest=='staff' and not staff_channel(guild,ch):continue
            e=discord.Embed(title=news['title'][:256],description=news['body'][:4000],color=0xD4AF60)
            e.set_footer(text='Nexus Studios · '+(news['version'] or 'Novedades'))
            event_style(e,bot,guild,'evento avisos')
            banner_url=news.get('banner') or 'https://www.nexusforms.lat/static/news-default.png'
            e.set_image(url=banner_url)
            if news.get('format','embed')=='text':
                from nexus_announcements import send_text
                await send_text(ch,e,'dashboard')
            else:
                await ch.send(embed=e,allowed_mentions=discord.AllowedMentions.none())
        except Exception:LOG.warning('News notice delivery failed for %s',guild.id)
        finally:await asyncio.sleep(.8)
