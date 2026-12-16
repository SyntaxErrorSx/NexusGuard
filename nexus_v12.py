"""V12 guild-scoped filters, membership requests, tickets, backups and alliances."""
import asyncio, io, json, os, re, time, logging
from urllib.parse import urlsplit
from datetime import datetime, timezone
from copy import deepcopy
import unicodedata
from nexus_storage import atomic_json, read_json
URL='https://www.nexusforms.lat'
SUPPORT='https://discord.gg/XmuCeFAKdy'
LOG=logging.getLogger(__name__)
FILTERS={'anti_links':False,'anti_invite':True,'link_mode':'all','invite_mode':'all','link_domains':[],'invite_codes':[]}
INVITE=re.compile(r'(?i)(?<![\w.@/\-])(?:https?://)?(?:www\.)?(?:discord\.gg/|discord(?:app)?\.com/invite/)([a-z0-9-]+)')
LINK=re.compile(r'(?i)(?:https?://|www\.)[^\s<>]+|(?<![\w@.])(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}(?:/[^\s<>]*)?(?![\w@.])')
DOMAIN=re.compile(r'(?i)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}')
DEFAULT_LABELS=['Soporte general','Reportar / quejas','Sugerencias']
MAX_TICKET_BUTTONS=10

def ticket_emojis(guild):
    return {str(e.id):e for e in getattr(guild,'emojis',()) if e.available and e.is_usable()}

def validate_ticket_buttons(labels, emojis, guild):
    if not isinstance(labels,list) or not 1<=len(labels)<=MAX_TICKET_BUTTONS or not all(isinstance(x,str) and 1<=len(x.strip())<=60 for x in labels):
        raise ValueError('Configura entre 1 y 10 botones de 1 a 60 caracteres.')
    if not isinstance(emojis,list) or len(emojis)!=len(labels):
        raise ValueError('Selecciona un emoji o ninguno para cada botón.')
    allowed=ticket_emojis(guild)
    if any(not isinstance(x,str) or (x and x not in allowed) for x in emojis):
        raise ValueError('Selecciona emojis disponibles del servidor.')
    return [x.strip() for x in labels],list(emojis)


def ticket_channel_name(display_name, case_no, existing_channels=()):
    raw = unicodedata.normalize('NFKD', str(display_name or '')).encode('ascii', 'ignore').decode('ascii').lower()
    slug = re.sub(r'[^a-z0-9]+', '-', raw).strip('-')[:65]
    base = 'ticket-' + (slug or f'caso-{int(case_no)}')
    used = {str(getattr(c, 'name', '')).lower() for c in existing_channels}
    if base.lower() in used:
        base = f'{base[:75]}-caso-{int(case_no)}'
    return base[:90]

def alliance_format(value):
    if value not in ('embed','text'):raise ValueError('Formato de anuncio inválido.')
    return value

def alliance_content(name,desc,invite):
    return f'{name}\n{desc}'+(f'\n{invite}' if invite else '')

def ticket_button_matches(message,idx,label):
    # Old panels keep working if the button still denotes the same category.
    return any(getattr(b,'custom_id',None)==f'nexus:v12:ticket:{idx}' and getattr(b,'label',None)==label
        for row in getattr(message,'components',()) for b in getattr(row,'children',()))

def rank(bot,guild):
    from nexus_social import rank_for
    return rank_for(bot,guild)

def filter_config(cfg,level):
    result={k:deepcopy(cfg.get(k,v)) for k,v in FILTERS.items()}
    if not level:result.update(link_mode='all',invite_mode='all',link_domains=[],invite_codes=[])
    return result

def domain(value):
    v=value.strip().lower()
    try: host=urlsplit(v if '://' in v else '//'+v).hostname
    except ValueError: host=None
    if not host or not DOMAIN.fullmatch(host):raise ValueError('Dominio inválido; usa ejemplo.com.')
    return host.removeprefix('www.')

def invite_code(value):
    v=value.strip(); m=INVITE.fullmatch(v)
    v=m.group(1) if m else v
    if not re.fullmatch(r'[A-Za-z0-9-]{1,100}',v):raise ValueError('Código de invitación inválido.')
    return v

def matches(host,allowed):return any(host==d or host.endswith('.'+d) for d in allowed)

def violation(text,cfg,level,staff=False):
    if staff:return None
    c=filter_config(cfg,level)
    for m in INVITE.finditer(text or ''):
        permitted=m.group(1) in c['invite_codes']
        if c['anti_invite'] and (c['invite_mode']=='all' or c['invite_mode']=='allow' and not permitted or c['invite_mode']=='deny' and permitted):return 'Invitación bloqueada','antiinvite'
    # Discord invites are handled independently, even when AntiLinks is enabled.
    for m in LINK.finditer(INVITE.sub(' ',text or '')):
        try:host=domain(m.group().rstrip('.,!?)]}'))
        except ValueError:host=''
        permitted=bool(host and matches(host,c['link_domains']))
        if c['anti_links'] and (c['link_mode']=='all' or c['link_mode']=='allow' and not permitted or c['link_mode']=='deny' and permitted):return 'Enlace bloqueado','antilinks'
    return None

async def enforce(bot,message,cfg,notice,audit):
    if not (cfg.get('anti_links',False) or cfg.get('anti_invite',True)):return False
    if not (LINK.search(message.content or '') or INVITE.search(message.content or '')):return False
    staff=message.author.id==message.guild.owner_id or getattr(getattr(message.author,'guild_permissions',None),'administrator',False)
    from nexus_control_center import exempt,trusted
    if staff or exempt(message.author,cfg):return False
    effective=cfg
    if trusted(message.author,cfg):
        effective={**cfg,'anti_links':cfg.get('anti_links',False) and not cfg.get('control_trust_links',False),'anti_invite':cfg.get('anti_invite',True) and not cfg.get('control_trust_invites',False)}
    hit=violation(message.content,effective,rank(bot,message.guild),staff)
    if not hit:return False
    import discord
    try:await message.delete()
    except (discord.Forbidden,discord.HTTPException):return False
    await notice(message,hit[0],f'El filtro del servidor bloqueó contenido enviado por {message.author.mention}.')
    await audit(bot,message.guild,hit[0],f'Usuario: `{message.author.id}` · Canal: {message.channel.mention}',miembro=message.author)
    return True

async def send(i,title,body,kind='dashboard_only',view=None):
    import discord
    from nexus_ui import NexusEmbed,banner
    e=NexusEmbed(title=title,description=body,color=0xD4AF37)
    e.set_author(name='NEXUSGUARD / CONTROL CENTER'); e.set_footer(text='Nexus Studios © · V12')
    if view is None:
        view=discord.ui.View();view.add_item(discord.ui.Button(label='Abrir dashboard',url=URL+'/dashboard'))
    opts=banner(e,kind)
    try:await (i.followup.send if i.response.is_done() else i.response.send_message)(embed=e,view=view,ephemeral=True,allowed_mentions=discord.AllowedMentions.none(),**opts)
    finally:
        if 'file' in opts:opts['file'].close()

async def dashboard_only(i,feature):
    return await send(i,'✦ '+feature+' · Centro de control','Esta configuración se administra desde el dashboard de tu servidor. Conserva tus ajustes y accede a las opciones disponibles para tu plan.','dashboard_only')

async def premium_denied(i,minimum='Nexus Ascendant o Eternity'):
    import discord
    view=discord.ui.View();view.add_item(discord.ui.Button(label='Ver Premium',url=URL+'/premium'));view.add_item(discord.ui.Button(label='Solicitar suscripción',url=URL+'/premium#request-plan'))
    await send(i,'♛ Desbloquea Nexus Premium',f'Requiere **{minimum}**.\nConsulta los planes y solicita una membresía.','premium_required',view)

async def audit_web(bot,guild,actor,operation):
    from nexus_audit_logs import effective, staff_channel, embed, send as send_log, identity
    cfg=bot.v12_get_cfg(guild.id)
    cid=effective(cfg,'staff') or effective(cfg,'general',getattr(bot,'audit_legacy_channel',lambda _:None)(guild.id))
    c=guild.get_channel(int(cid)) if cid else None
    if not staff_channel(guild,c):return
    e=embed('staff','✦ Cambio desde el dashboard','Configuración aplicada por el centro de control.',actor)
    e.add_field(name='Responsable',value=identity(actor));e.add_field(name='Módulo',value=operation)
    try:await asyncio.wait_for(send_log(c,e,'staff'),timeout=4)
    except Exception:LOG.warning('No se pudo entregar auditoría web guild=%s',guild.id)


def backup_data(guild):
    return {'guild_id':str(guild.id),'name':guild.name,'created':datetime.now(timezone.utc).isoformat(),
        'roles':[{'id':str(r.id),'name':r.name,'permissions':str(r.permissions.value),'color':r.color.value,'position':r.position,'managed':r.managed,'hoist':r.hoist,'mentionable':r.mentionable} for r in guild.roles],
        'channels':[{'id':str(c.id),'name':c.name,'type':str(c.type),'position':c.position,'category_id':str(c.category_id) if getattr(c,'category_id',None) else None,'overwrites':[{'id':str(t.id),'kind':'role' if t in guild.roles else 'member','allow':str(p.pair()[0].value),'deny':str(p.pair()[1].value)} for t,p in c.overwrites.items()]} for c in guild.channels]}

def create_backup(guild):
    data=backup_data(guild); path=f'v12_backup_{guild.id}.json'; old=read_json(path,[])
    rows=old if isinstance(old,list) else []
    atomic_json(path,[data]+rows[:4]);return data

def save_cfg(bot,guild,cfg):
    atomic_json(bot.v12_filename,{str(k):v for k,v in bot.v12_all_cfg().items()});bot.v12_invalidate(guild.id)

def tickets_config(cfg,level):
    raw=cfg.get('v12_tickets',{})
    from nexus_ticket_archive import settings
    labels=raw.get('labels',DEFAULT_LABELS) if level else DEFAULT_LABELS
    if not isinstance(labels,list) or not 1<=len(labels)<=MAX_TICKET_BUTTONS or not all(isinstance(x,str) and 1<=len(x.strip())<=60 for x in labels):labels=DEFAULT_LABELS
    emojis=raw.get('button_emojis',[]) if level else []
    if not isinstance(emojis,list):emojis=[]
    emojis=[emojis[i] if i<len(emojis) and isinstance(emojis[i],str) else '' for i in range(len(labels))]
    fmt=raw.get('format','embed') if level else 'embed'
    if fmt not in ('embed','text'):fmt='embed'
    review_fmt=raw.get('reviews_format','embed') if level else 'embed'
    if review_fmt not in ('embed','text'):review_fmt='embed'
    return {**settings(raw),'channel':raw.get('channel'),'category':raw.get('category'),'role':raw.get('role'),'labels':list(labels),'button_emojis':emojis,'max_buttons':MAX_TICKET_BUTTONS if level else len(DEFAULT_LABELS),'title':raw.get('title','Centro de soporte') if level else 'Centro de soporte','body':raw.get('body','Selecciona el motivo de tu ticket. El equipo de soporte te atenderá.') if level else 'Selecciona el motivo de tu ticket. El equipo de soporte te atenderá.','banner':raw.get('banner','') if level else '', 'has_upload':bool(raw.get('upload')) if level else False,'format':fmt,'reviews_channel':raw.get('reviews_channel','') if level else '', 'reviews_format':review_fmt}


def ticket_panel(bot,guild):
    import discord
    raw=bot.v12_get_cfg(guild.id)
    cfg=tickets_config(raw,rank(bot,guild))
    view=TicketView(bot,cfg['labels'],[ticket_emojis(guild).get(x) for x in cfg['button_emojis']])
    if cfg['format']=='text':
        return None,view,{},f'**{cfg["title"]}**\n{cfg["body"]}'
    from nexus_ui import banner
    e=discord.Embed(title='✦ '+cfg['title'],description=cfg['body'],color=0xD4AF37);e.set_author(name='NEXUSGUARD / SUPPORT CENTER');e.set_footer(text='Nexus Studios © · Ticket Center')
    opts={}
    if cfg['has_upload']:
        import base64
        upload=raw.get('v12_tickets',{}).get('upload','')
        try:raw_bytes=base64.b64decode(upload)
        except Exception:raw_bytes=b''
        if raw_bytes:
            ext='gif' if raw_bytes.startswith((b'GIF87a',b'GIF89a')) else 'png' if raw_bytes.startswith(b'\x89PNG') else 'jpg';name='ticket-banner.'+ext
            e.set_image(url='attachment://'+name);opts={'file':discord.File(io.BytesIO(raw_bytes),filename=name)}
    elif cfg['banner']:e.set_image(url=cfg['banner'])
    else:opts=banner(e,'tickets_v12')
    return e,view,opts,None


# Construct classes after importing discord (pure helpers are testable without SDK).
TicketView=None
async def manage(bot,guild,actor,payload):
    import discord
    from nexus_privacy import staff_allowed
    from nexus_ui import banner
    if not staff_allowed(actor,guild):raise PermissionError()
    if not isinstance(payload,dict):raise ValueError('Solicitud inválida.')
    cfg=bot.v12_get_cfg(guild.id);level=rank(bot,guild);op=payload.get('action')
    if op=='list':return {'rank':level,'backup_owner':actor.id==guild.owner_id,'tickets':tickets_config(cfg,level),'categories':[{'id':str(c.id),'name':c.name} for c in guild.categories if c.permissions_for(actor).view_channel], 'roles':[{'id':str(r.id),'name':r.name} for r in guild.roles if not r.is_default() and not r.managed and guild.me and r<guild.me.top_role], 'alliances':[{'servidor_id':str(r['servidor_id']),'nombre':r.get('nombre',''),'descripcion':r.get('descripcion',''),'invite':r.get('invite','')} for r in bot.v12_alliances().get(guild.id,[])] if level>=3 else [],'alliance_channel':cfg.get('v12_alliance_channel'),'alliance_format':cfg.get('v12_alliance_format','embed'),'emojis':[{'id':eid,'name':e.name,'animated':e.animated} for eid,e in ticket_emojis(guild).items()] if level else []}
    def channel(raw,plain=False,attachments=True):
        try:c=guild.get_channel(int(raw))
        except (TypeError,ValueError):raise ValueError('Selecciona un canal válido.') from None
        required=('view_channel','send_messages') if plain else ('view_channel','send_messages','embed_links')+(('attach_files',) if attachments else ())
        if not isinstance(c,discord.TextChannel) or not guild.me or not c.permissions_for(actor).view_channel or not all(getattr(c.permissions_for(guild.me),p) for p in required):raise ValueError('Canal no disponible o sin permisos del bot.')
        return c
    if op=='tickets_save':
        panel_format=payload.get('format','embed') if level else 'embed'
        if panel_format not in ('embed','text'):raise ValueError('Formato del panel inválido.')
        c=channel(payload.get('channel'),plain=panel_format=='text'); category=guild.get_channel(int(payload['category'])) if str(payload.get('category','')).isdigit() else None
        if category is not None and (not isinstance(category,discord.CategoryChannel) or not category.permissions_for(actor).view_channel or not category.permissions_for(guild.me).manage_channels):raise ValueError('Categoría inválida.')
        role=guild.get_role(int(payload['role'])) if str(payload.get('role','')).isdigit() else None
        if role and (role.is_default() or role.managed or role>=guild.me.top_role or actor.id!=guild.owner_id and role>=actor.top_role):raise ValueError('Rol de soporte no autorizado.')
        old=tickets_config(cfg,level);row=dict(old,channel=str(c.id),category=str(category.id) if category else '',role=str(role.id) if role else '')
        if level:
            labels=payload.get('labels',DEFAULT_LABELS);title=payload.get('title','Centro de soporte');body=payload.get('body','Selecciona un tipo de ticket.');image=payload.get('banner','')
            labels,emojis=validate_ticket_buttons(labels,payload.get('button_emojis',['']*len(labels) if isinstance(labels,list) else []),guild)
            if not isinstance(title,str) or not 1<=len(title)<=150 or not isinstance(body,str) or not 1<=len(body)<=1800:raise ValueError('Título o descripción inválidos.')
            if not isinstance(image,str):raise ValueError('Banner inválido.')
            if image:
                p=urlsplit(image)
                if len(image)>500 or p.scheme!='https' or not p.hostname or p.username or p.password:raise ValueError('Banner HTTPS inválido.')
            review_format=payload.get('reviews_format','embed')
            if review_format not in ('embed','text'):raise ValueError('Formato de reseñas inválido.')
            review_raw=payload.get('reviews_channel','')
            review_dest=channel(review_raw,plain=review_format=='text',attachments=False) if review_raw else None
            row.update(labels=labels,button_emojis=emojis,title=title,body=body,banner=image,format=panel_format,
                reviews_channel=str(review_dest.id) if review_dest else '',reviews_format=review_format)
            from nexus_premium_features import image_bytes
            existing_upload=cfg.get('v12_tickets',{}).get('upload')
            if payload.get('upload'):
                raw=image_bytes(payload['upload'])
                if len(raw)>262144:raise ValueError('Imagen demasiado grande (256 KB).')
                row['upload']=payload['upload']
            elif existing_upload and not payload.get('clear_upload'):row['upload']=existing_upload
            row.pop('has_upload',None)
        else:
            # Keep dormant custom settings on downgrade.
            row=dict(cfg.get('v12_tickets',{}),channel=str(c.id),category=str(category.id) if category else '',role=str(role.id) if role else '')
        from nexus_ticket_archive import archive_destination,validate_minutes
        minutes=validate_minutes(payload.get('auto_close_minutes',old['auto_close_minutes']))
        archive=payload.get('transcripts',old['transcripts'])
        if archive and not archive_destination(guild,archive,actor):raise ValueError('El canal de transcripciones debe ser privado y exclusivo de administradores.')
        if minutes and not archive:raise ValueError('Configura transcripciones privadas para habilitar el autocierre.')
        row.update(transcripts=str(archive or ''),auto_close_minutes=minutes)
        cfg['v12_tickets']=row;save_cfg(bot,guild,cfg)
        if payload.get('publish') is True:
            e,v,opts,content=ticket_panel(bot,guild)
            try:
                send_args={'view':v,'allowed_mentions':discord.AllowedMentions.none(),**opts}
                if e is not None:send_args['embed']=e
                if content is not None:send_args['content']=content
                await c.send(**send_args)
            finally:
                if 'file' in opts:opts['file'].close()
        return {'ok':True}
    if isinstance(op,str) and (op=='backup' or op.startswith('backup_')):
        if actor.id!=guild.owner_id:raise PermissionError('Solo el propietario puede gestionar copias de seguridad.')
        import nexus_disaster_recovery as recovery
        if op=='backup_list':return {'copies':recovery.summary(guild.id),'schedule':recovery.schedule(guild.id),'quota':recovery.backup_quota(guild.id,level)}
        if op=='backup_status':return recovery.restore_state(bot,guild)
        if op=='backup_capture_status':
            result=read_json(recovery.capture_path(guild.id),{})
            if result.get('status')=='running' and not recovery.active(bot,guild.id,'disaster_capture_tasks'):result['status']='interrupted'
            return result
        if op=='backup_preview':return recovery.preview(guild,recovery.selected(guild.id,payload.get('created')))
        if op=='backup_download':return recovery.selected(guild.id,payload.get('created'))
        if op=='backup_archive':return {'archive':recovery.archive_zip(recovery.selected(guild.id,payload.get('created')))}
        if op=='backup_history':return {'history':read_json(f'backup_history_{guild.id}.json',[])}
        if op=='backup_schedule':
            hours=payload.get('hours')
            if level<3 and hours!=0:raise PermissionError('Copias automáticas requieren Ascendant o Eternity.')
            if type(hours) is not int or hours not in (0,6,12,24,48,168):raise ValueError('Intervalo no válido.')
            schedule=recovery.schedule(guild.id);schedule['hours']=hours;atomic_json(recovery.settings_path(guild.id),schedule);return schedule
        if op=='backup_restore':return recovery.start_restore(bot,guild,actor,payload.get('created'),payload.get('confirm'),payload.get('publish_archive',False))
        if op=='backup':
            history=payload.get('include_history',False)
            if type(history) is not bool:raise ValueError('Opción de historial inválida.')
            return recovery.start_capture(bot,guild,history)
        raise ValueError('Acción de backup inválida.')
    if isinstance(op,str) and op.startswith('alliance_'):
        if level<3:raise PermissionError('Requiere Nexus Ascendant o Eternity vinculada al servidor.')
        data=bot.v12_alliances();rows=data.setdefault(guild.id,[])
        if op=='alliance_channel':
            fmt=alliance_format(payload.get('format',cfg.get('v12_alliance_format','embed')))
            cfg['v12_alliance_channel']=str(channel(payload.get('channel'),plain=fmt=='text').id);cfg['v12_alliance_format']=fmt;save_cfg(bot,guild,cfg);return {'ok':True}
        sid=str(payload.get('server_id',''))
        if not re.fullmatch(r'\d{15,22}',sid) or sid==str(guild.id):raise ValueError('ID de servidor aliado inválido.')
        if op=='alliance_remove':data[guild.id]=[r for r in rows if str(r['servidor_id'])!=sid];bot.v12_save_alliances();return {'ok':True}
        if op not in {'alliance_add','alliance_edit'}:raise ValueError('Acción inválida.')
        name=payload.get('name','');desc=payload.get('description','');invite=payload.get('invite','')
        if not isinstance(name,str) or not 1<=len(name)<=100 or not isinstance(desc,str) or len(desc)>1500:raise ValueError('Nombre o descripción inválidos.')
        if not isinstance(invite,str) or len(invite)>200 or invite and not INVITE.fullmatch(invite):raise ValueError('Invitación de Discord inválida.')
        previous=next((r for r in rows if str(r['servidor_id'])==sid),None)
        if op=='alliance_edit' and previous is None:raise ValueError('Alianza no encontrada.')
        if op=='alliance_add' and previous is not None:raise ValueError('Alianza ya registrada.')
        if op=='alliance_add' and len(rows)>=100:raise ValueError('Límite de 100 alianzas.')
        fmt=alliance_format(cfg.get('v12_alliance_format','embed'))
        destination=channel(cfg['v12_alliance_channel'],plain=fmt=='text') if cfg.get('v12_alliance_channel') and op=='alliance_add' else None
        if previous is not None:previous.update(nombre=name,descripcion=desc,invite=invite)
        else:rows.append({'servidor_id':int(sid),'nombre':name,'descripcion':desc,'invite':invite,'fecha':datetime.now(timezone.utc).strftime('%d/%m/%Y'),'agregado_por':actor.id})
        bot.v12_save_alliances()
        if destination:
            opts={}
            try:
                if fmt=='text':
                    await destination.send(content=alliance_content(name,desc,invite),allowed_mentions=discord.AllowedMentions.none())
                else:
                    e=discord.Embed(title='✦ Alianza completada',description=alliance_content('**'+name+'**',desc,invite),color=0xD4AF37);e.set_footer(text='Nexus Studios © · Registro local de alianza');opts=banner(e,'alliance_v12')
                    from nexus_event_studio import decorate
                    decorate(e,bot,guild,'notice_alliance')
                    await destination.send(embed=e,allowed_mentions=discord.AllowedMentions.none(),**opts)
            except discord.HTTPException:return {'ok':True,'warning':'Guardada; Discord no confirmó el anuncio.'}
            finally:
                if 'file' in opts:opts['file'].close()
        return {'ok':True}
    raise ValueError('Acción inválida.')

async def request_plan(bot,uid,plan):
    import discord
    from nexus_premium import PLANS
    from nexus_ui import banner
    from nexus_commerce import catalog
    if not isinstance(plan,str) or plan not in PLANS:raise ValueError('Plan inválido.')
    item=catalog()[plan]
    if not item['enabled']:raise ValueError('Plan no disponible.')
    gid=os.getenv('NEXUS_PREMIUM_REQUEST_GUILD_ID','');cid=os.getenv('NEXUS_PREMIUM_REQUEST_CATEGORY_ID','')
    if not gid.isdigit():raise ValueError('El staff todavía no ha configurado las solicitudes. Visita '+SUPPORT)
    guild=bot.get_guild(int(gid))
    if not guild or not guild.me or not guild.me.guild_permissions.manage_channels:raise ValueError('Servidor de solicitudes no disponible.')
    try:user=await guild.fetch_member(int(uid))
    except discord.NotFound:raise ValueError('Únete primero al servidor de soporte: '+SUPPORT) from None
    category=guild.get_channel(int(cid)) if cid.isdigit() else None
    if cid and not isinstance(category,discord.CategoryChannel):raise ValueError('Categoría de solicitudes inválida.')
    async with bot.v12_ticket_lock:
        topic=f'Nexus Premium request:{uid}'
        existing=next((c for c in guild.text_channels if c.topic==topic),None)
        if existing:
            # Never disclose an unrelated channel; exact ownership and permissions.
            if not existing.permissions_for(user).view_channel:raise ValueError('Contacta con soporte.')
            return {'url':existing.jump_url,'existing':True}
        c=await guild.create_text_channel(f'premium-{uid}',category=category,topic=topic,overwrites={guild.default_role:discord.PermissionOverwrite(view_channel=False),user:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True),guild.me:discord.PermissionOverwrite(view_channel=True,send_messages=True,embed_links=True,attach_files=True)},reason='Nexus Premium request')
        e=discord.Embed(title='♛ Solicitud de membresía',description=f'Plan solicitado: **{item["name"]}**\nPrecio: **${item["price"]} USD/mes**\nSolicitante: <@{uid}>\nEl staff verificará la solicitud. No se ha efectuado ningún cobro.',color=0xD4AF37);opts=banner(e,'premium')
        try:await c.send(embed=e,allowed_mentions=discord.AllowedMentions.none(),**opts)
        finally:
            if 'file' in opts:opts['file'].close()
        return {'url':c.jump_url,'existing':False}

def install(bot,get_cfg,all_cfg,filename,invalidate,alliances,save_alliances):
    import discord
    from discord import app_commands
    from nexus_privacy import staff_allowed,public_command
    from nexus_premium import REQUIRED, PLANS, plan_for
    from nexus_ui import banner
    global TicketView
    bot.v12_get_cfg=get_cfg;bot.v12_all_cfg=all_cfg;bot.v12_filename=filename;bot.v12_invalidate=invalidate;bot.v12_alliances=alliances;bot.v12_save_alliances=save_alliances
    bot.v12_ticket_lock=asyncio.Lock()

    class TicketRatingModal(discord.ui.Modal):
        def __init__(self, channel, owner, rating):
            super().__init__(title='Valorar la atención', timeout=300)
            self.ticket_channel=channel;self.owner=owner;self.rating=rating
            self.comment=discord.ui.TextInput(label='Comentario (opcional)',style=discord.TextStyle.paragraph,
                placeholder='Cuéntanos cómo fue la atención…',required=False,max_length=1000)
            self.add_item(self.comment)

        async def on_submit(self,i):
            from nexus_ticket_archive import is_ticket,close_ticket
            if i.user.id!=self.owner or not i.guild or not is_ticket(self.ticket_channel,i.guild):
                return await i.response.send_message('Este ticket ya no está disponible para valorar.',ephemeral=True)
            await i.response.defer(ephemeral=True,thinking=True)
            try:
                result=await close_ticket(bot,self.ticket_channel,i.user,review={'rating':self.rating,'comment':self.comment.value})
                sent=bool(result.get('review_sent')) if isinstance(result,dict) else False
                message='Gracias por valorar la atención. El ticket fue archivado y cerrado.'
                if not sent:message+=' La valoración no pudo publicarse; revisa el canal y los permisos configurados.'
                await i.followup.send(message,ephemeral=True)
            except (ValueError,PermissionError) as exc:
                await i.followup.send(str(exc),ephemeral=True)
            except discord.HTTPException:
                await i.followup.send('Discord no completó el cierre. El ticket sigue disponible; contacta con el equipo.',ephemeral=True)
            except Exception:
                LOG.exception('Ticket rating close failed guild=%s channel=%s',getattr(i.guild,'id',0),self.ticket_channel.id)
                await i.followup.send('No se pudo completar el cierre. El ticket sigue disponible.',ephemeral=True)


    class TicketRatingView(discord.ui.View):
        def __init__(self,channel,owner):
            super().__init__(timeout=300);self.ticket_channel=channel;self.owner=owner
            for rating in range(1,6):
                button=discord.ui.Button(label='⭐'*rating,style=discord.ButtonStyle.primary if rating>=4 else discord.ButtonStyle.secondary)
                async def choose(i,value=rating):
                    from nexus_ticket_archive import is_ticket
                    if i.user.id!=self.owner or not i.guild or not is_ticket(self.ticket_channel,i.guild):
                        return await i.response.send_message('Esta valoración ya no está disponible.',ephemeral=True)
                    await i.response.send_modal(TicketRatingModal(self.ticket_channel,self.owner,value))
                button.callback=choose;self.add_item(button)
            skip=discord.ui.Button(label='Cerrar sin valorar',style=discord.ButtonStyle.secondary)
            async def skip_rating(i):
                from nexus_ticket_archive import is_ticket,close_ticket
                if i.user.id!=self.owner or not i.guild or not is_ticket(self.ticket_channel,i.guild):
                    return await i.response.send_message('Este ticket ya no está disponible.',ephemeral=True)
                await i.response.defer(ephemeral=True,thinking=True)
                try:
                    await close_ticket(bot,self.ticket_channel,i.user)
                    await i.followup.send('Ticket archivado y cerrado. Gracias por usar NexusGuard.',ephemeral=True)
                except (ValueError,PermissionError) as exc:
                    await i.followup.send(str(exc),ephemeral=True)
                except discord.HTTPException:
                    await i.followup.send('Discord no completó el cierre. El ticket sigue disponible.',ephemeral=True)
            skip.callback=skip_rating;self.add_item(skip)


    class TicketClose(discord.ui.View):
        def __init__(self):super().__init__(timeout=None)

        @discord.ui.button(label='Reclamar ticket',emoji='🛡️',style=discord.ButtonStyle.success,custom_id='nexus:v12:ticket:claim')
        async def claim(self,i,button):
            from nexus_ticket_archive import is_ticket,owner_id,case_number,claimed_by,build_topic,ticket_staff
            c=i.channel;cfg=bot.v12_get_cfg(i.guild.id) if i.guild else {}
            if not i.guild or not is_ticket(c,i.guild) or not ticket_staff(i.user,i.guild,cfg):
                return await i.response.send_message('Solo el equipo de soporte puede reclamar este ticket.',ephemeral=True)
            try:
                async with bot.v12_ticket_lock:
                    current=claimed_by(c)
                    if current:
                        if current==i.user.id:return await i.response.send_message('Este ticket ya está asignado a ti.',ephemeral=True)
                        return await i.response.send_message(f'Este ticket ya está siendo atendido por <@{current}>.',ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
                    await c.edit(topic=build_topic(owner_id(c),case_number(c),i.user.id),reason=f'Ticket claimed by {i.user.id}')
                e=discord.Embed(title='🛡️ Ticket reclamado',description=f'{i.user.mention} se encargará de atender esta solicitud.',color=0x3B82F6)
                e.set_footer(text=f'Caso #{case_number(c) or "—"} · NexusGuard Support')
                await c.send(embed=e,allowed_mentions=discord.AllowedMentions.none())
                await i.response.send_message(f'Te has asignado el caso #{case_number(c) or "—"}.',ephemeral=True)
            except discord.HTTPException:
                if not i.response.is_done():await i.response.send_message('No se pudo asignar el ticket. Revisa los permisos del bot.',ephemeral=True)

        @discord.ui.button(label='Liberar ticket',emoji='↩️',style=discord.ButtonStyle.secondary,custom_id='nexus:v12:ticket:release')
        async def release(self,i,button):
            from nexus_ticket_archive import is_ticket,owner_id,case_number,claimed_by,build_topic,ticket_staff
            c=i.channel;cfg=bot.v12_get_cfg(i.guild.id) if i.guild else {};current=claimed_by(c)
            if not i.guild or not is_ticket(c,i.guild) or not ticket_staff(i.user,i.guild,cfg):
                return await i.response.send_message('Solo el equipo de soporte puede liberar este ticket.',ephemeral=True)
            if current is None:return await i.response.send_message('Este ticket todavía no está reclamado.',ephemeral=True)
            try:
                async with bot.v12_ticket_lock:
                    current=claimed_by(c)
                    if current is None:return await i.response.send_message('Este ticket ya fue liberado.',ephemeral=True)
                    if current!=i.user.id and not staff_allowed(i.user,i.guild):
                        return await i.response.send_message('Solo quien lo reclamó o un administrador puede liberarlo.',ephemeral=True)
                    await c.edit(topic=build_topic(owner_id(c),case_number(c)),reason=f'Ticket released by {i.user.id}')
                e=discord.Embed(title='↩️ Ticket liberado',description='El caso vuelve a estar disponible para el equipo de soporte.',color=0x64748B)
                e.set_footer(text=f'Caso #{case_number(c) or "—"} · NexusGuard Support')
                await c.send(embed=e,allowed_mentions=discord.AllowedMentions.none())
                await i.response.send_message('Ticket liberado correctamente.',ephemeral=True)
            except discord.HTTPException:
                if not i.response.is_done():await i.response.send_message('No se pudo liberar el ticket.',ephemeral=True)

        @discord.ui.button(label='Cerrar ticket',style=discord.ButtonStyle.danger,custom_id='nexus:v12:ticket:close')
        async def close(self,i,button):
            from nexus_ticket_archive import is_ticket,owner_id,ticket_staff
            c=i.channel;cfg=bot.v12_get_cfg(i.guild.id) if i.guild else {}
            if not i.guild or not is_ticket(c,i.guild) or not (i.user.id==owner_id(c) or ticket_staff(i.user,i.guild,cfg)):
                return await i.response.send_message('No tienes permiso para cerrar este ticket.',ephemeral=True)
            if i.user.id==owner_id(c) and cfg.get('v12_tickets',{}).get('reviews_channel'):
                return await i.response.send_message(
                    '¿Deseas valorar la atención que recibiste? Elige de 1 a 5 estrellas para dejar un comentario, o cierra sin valorar.',
                    view=TicketRatingView(c,i.user.id),ephemeral=True)
            v=discord.ui.View(timeout=30)
            b=discord.ui.Button(label='Confirmar cierre',style=discord.ButtonStyle.danger)
            async def confirmed(j):
                if j.user.id!=i.user.id:return await j.response.send_message('No autorizado.',ephemeral=True)
                latest_cfg=bot.v12_get_cfg(j.guild.id) if j.guild else {}
                if not j.guild or not is_ticket(j.channel,j.guild) or not (j.user.id==owner_id(j.channel) or ticket_staff(j.user,j.guild,latest_cfg)) or getattr(j.channel,'id',None)!=c.id:
                    return await j.response.send_message('No autorizado.',ephemeral=True)
                await j.response.defer(ephemeral=True)
                from nexus_ticket_archive import close_ticket
                try:
                    await close_ticket(bot,c,j.user)
                    await j.followup.send('Ticket archivado y cerrado.',ephemeral=True)
                except (ValueError,PermissionError) as exc:await j.followup.send(str(exc),ephemeral=True)
                except discord.HTTPException:await j.followup.send('Discord no completó el cierre. Revisa los permisos y el archivo de transcripciones.',ephemeral=True)
            b.callback=confirmed;v.add_item(b);await i.response.send_message('¿Cerrar y archivar este ticket?',view=v,ephemeral=True)

        @discord.ui.button(label='Transcripción',style=discord.ButtonStyle.secondary,custom_id='nexus:v12:ticket:transcript')
        async def export(self,i,button):
            from nexus_ticket_archive import is_ticket,owner_id,transcript,ticket_staff
            c=i.channel;cfg=bot.v12_get_cfg(i.guild.id) if i.guild else {}
            if not i.guild or not is_ticket(c,i.guild) or not (i.user.id==owner_id(c) or ticket_staff(i.user,i.guild,cfg)):
                return await i.response.send_message('No autorizado.',ephemeral=True)
            await i.response.defer(ephemeral=True)
            try:
                data=await transcript(c);f=discord.File(io.BytesIO(data),filename=f'ticket-{c.id}.txt')
                try:await i.followup.send('Transcripción privada de tu ticket.',file=f,ephemeral=True)
                finally:f.close()
            except ValueError as exc:await i.followup.send(str(exc),ephemeral=True)
            except discord.HTTPException:await i.followup.send('No se pudo leer o adjuntar la transcripción.',ephemeral=True)

    class V12TicketView(discord.ui.View):
        def __init__(self,bot,labels=DEFAULT_LABELS,emojis=None):
            super().__init__(timeout=None);self.bot=bot
            for idx,label in enumerate(labels):
                b=discord.ui.Button(label=label,emoji=emojis[idx] if emojis and idx<len(emojis) else None,style=discord.ButtonStyle.primary if idx==0 else discord.ButtonStyle.secondary,custom_id=f'nexus:v12:ticket:{idx}',row=idx//5)
                async def callback(i,index=idx):await self.open_ticket(i,index)
                b.callback=callback;self.add_item(b)
        async def open_ticket(self,i,idx):
            if not i.guild or i.user.bot:return await i.response.send_message('No disponible.',ephemeral=True)
            await i.response.defer(ephemeral=True)
            guild=i.guild
            try:
                async with bot.v12_ticket_lock:
                    cfg_raw=get_cfg(guild.id) or {}
                    cfg=tickets_config(cfg_raw,rank(bot,guild))
                    if idx>=len(cfg['labels']) or not ticket_button_matches(i.message,idx,cfg['labels'][idx]):
                        return await i.followup.send('Este botón pertenece a un panel anterior. Usa el panel actualizado o avisa al staff.',ephemeral=True)
                    from nexus_ticket_archive import owner_id,build_topic,remember
                    existing=next((c for c in guild.text_channels if owner_id(c)==i.user.id),None)
                    if existing:return await i.followup.send('Ya tienes un ticket: '+existing.mention if existing.permissions_for(i.user).view_channel else 'Ya existe una solicitud. Contacta con soporte.',ephemeral=True)
                    category=guild.get_channel(int(cfg['category'])) if cfg['category'] else None
                    role=guild.get_role(int(cfg['role'])) if cfg['role'] else None
                    if not isinstance(category,discord.CategoryChannel):category=None
                    case_no=int(cfg_raw.get('v12_ticket_sequence',0) or 0)+1
                    topic=build_topic(i.user.id,case_no)
                    perms={guild.default_role:discord.PermissionOverwrite(view_channel=False),i.user:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True,attach_files=True),guild.me:discord.PermissionOverwrite(view_channel=True,send_messages=True,embed_links=True,attach_files=True,manage_channels=True,read_message_history=True)}
                    if role and not role.is_default() and not role.managed and role<guild.me.top_role:perms[role]=discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True)
                    channel_name=ticket_channel_name(getattr(i.user,'display_name',None) or getattr(i.user,'name','miembro'),case_no,guild.text_channels)
                    c=await guild.create_text_channel(channel_name,category=category,topic=topic,overwrites=perms,reason='NexusGuard support ticket')
                    cfg_raw['v12_ticket_sequence']=case_no
                    save_cfg(bot,guild,cfg_raw)
                    remember(bot,guild,c)
                    e=discord.Embed(title='✦ '+cfg['labels'][idx],description=f'Bienvenido a tu canal privado de soporte.\nDescribe tu consulta y evita compartir contraseñas o tokens.\n\n**Caso #{case_no}** · Solicitante: {i.user.mention}',color=0xD4AF37)
                    e.set_footer(text=f'Nexus Studios © · Support Center · Caso #{case_no}')
                    opts=banner(e,'tickets_v12')
                    from nexus_event_studio import decorate
                    decorate(e,bot,guild,'notice_ticket')
                    try:await c.send(embed=e,view=TicketClose(),allowed_mentions=discord.AllowedMentions.none(),**opts)
                    finally:
                        if 'file' in opts:opts['file'].close()
                    await i.followup.send(f'Ticket creado: {c.mention} · Caso #{case_no}',ephemeral=True)
            except discord.HTTPException:await i.followup.send('Discord no completó la operación. Comprueba los permisos o contacta con el staff.',ephemeral=True)
    TicketView=V12TicketView
    bot.v12_ticket_rating_view=TicketRatingView
    async def register_views():
        if not getattr(bot,'v12_views_registered',False):
            bot.add_view(TicketView(bot,[f'Ticket {i+1}' for i in range(MAX_TICKET_BUTTONS)]))
            bot.add_view(TicketClose())
            bot.v12_views_registered=True
            # Upgrade controls on already-open V12 tickets without touching their messages.
            from nexus_ticket_archive import is_ticket
            for guild in list(getattr(bot,'guilds',())):
                cfg=get_cfg(guild.id) or {}
                for cid in list(cfg.get('v12_open_tickets',{})):
                    try:
                        channel=guild.get_channel(int(cid))
                        if not channel or not is_ticket(channel,guild):continue
                        async for message in channel.history(limit=25):
                            ids={getattr(component,'custom_id',None) for row in getattr(message,'components',()) for component in getattr(row,'children',())}
                            if 'nexus:v12:ticket:close' in ids:
                                await message.edit(view=TicketClose())
                                break
                        await asyncio.sleep(.15)
                    except Exception as exc:
                        LOG.warning('Could not upgrade open ticket controls guild=%s channel=%s (%s)',guild.id,cid,type(exc).__name__)
    bot.add_listener(register_views,'on_ready')
    async def start_archive():
        from nexus_ticket_archive import monitor
        task=getattr(bot,'v12_archive_task',None)
        if task is None or task.done():bot.v12_archive_task=asyncio.create_task(monitor(bot))
    bot.add_listener(start_archive,'on_ready')
    from nexus_disaster_recovery import install as install_recovery
    install_recovery(bot)

    class PlanModal(discord.ui.Modal,title='Solicitar Nexus Premium'):
        plan=discord.ui.TextInput(label='Aegis / Sovereign / Ascendant / Eternity',placeholder='Eternity',max_length=30)
        async def on_submit(self,i):
            await i.response.defer(ephemeral=True)
            try:
                result=await request_plan(bot,i.user.id,self.plan.value.strip().casefold());v=discord.ui.View();v.add_item(discord.ui.Button(label='Abrir solicitud privada',url=result['url']));await send(i,'♛ Solicitud Premium','Tu solicitud está abierta. El staff te atenderá allí.','premium',v)
            except (ValueError,discord.HTTPException) as exc:await i.followup.send(str(exc) if isinstance(exc,ValueError) else 'Discord no completó la solicitud.',ephemeral=True)
    class PremiumRequestView(discord.ui.View):
        def __init__(self):
            super().__init__(timeout=180);self.add_item(discord.ui.Button(label='Ir a Premium',url=URL+'/premium'))
        @discord.ui.button(label='Solicitar suscripción',style=discord.ButtonStyle.primary)
        async def request(self,i,b):await i.response.send_modal(PlanModal())

    class Catalog(discord.ui.View):
        def __init__(self,owner,entries,title,kind):
            super().__init__(timeout=180);self.owner=owner;self.entries=entries;self.title=title;self.kind=kind;self.page=0;self.pages=max(1,(len(entries)+7)//8);self.update()
        def update(self):self.prev.disabled=self.page==0;self.next.disabled=self.page>=self.pages-1
        def make(self):
            e=discord.Embed(title=self.title,description='\n\n'.join(f'**`/{name}`**\n{desc[:150]}' for name,desc in self.entries[self.page*8:(self.page+1)*8]) or 'No hay comandos disponibles.',color=0xD4AF37);e.set_author(name='NEXUSGUARD / COMMAND CENTER');e.set_footer(text=f'Nexus Studios © · Página {self.page+1}/{self.pages}');e.set_image(url=URL+'/studio/banner/'+self.kind);return e
        async def interaction_check(self,i):
            if i.user.id==self.owner:return True
            await i.response.send_message('Este catálogo pertenece a otro usuario.',ephemeral=True);return False
        @discord.ui.button(label='Atrás',style=discord.ButtonStyle.secondary)
        async def prev(self,i,b):self.page=max(0,self.page-1);self.update();await i.response.edit_message(embed=self.make(),view=self)
        @discord.ui.button(label='Siguiente',style=discord.ButtonStyle.primary)
        async def next(self,i,b):self.page=min(self.pages-1,self.page+1);self.update();await i.response.edit_message(embed=self.make(),view=self)
    async def user_catalog(i):
        entries=sorted((c.qualified_name,c.description) for c in bot.tree.walk_commands() if isinstance(c,app_commands.Command) and public_command(c.qualified_name) and c.qualified_name not in REQUIRED)
        v=Catalog(i.user.id,entries,'✦ Centro de comandos','help');await i.response.send_message(embed=v.make(),view=v,ephemeral=True)
    bot.v12_user_catalog=user_catalog
    # Reuse a nonessential root slot; retain the previous command under /informacion.
    old=bot.tree.remove_command('membercount')
    if old:bot.tree.get_command('informacion').add_command(old)
    @bot.tree.command(name='vercomandospremium',description='Explora tus comandos y beneficios Premium')
    async def premium_catalog(i:discord.Interaction):
        s=bot.premium.snapshot(i.user.id)
        if not s['active']:
            await send(i,'♛ Hazte Premium','Este catálogo es exclusivo de miembros con una suscripción activa. El rol VIP por sí solo no acredita una compra.','premium_required',PremiumRequestView());return
        entries=sorted((c.qualified_name,c.description+' · '+(plan_for(c.qualified_name) or 'Premium')) for c in bot.tree.walk_commands() if isinstance(c,app_commands.Command) and c.qualified_name in REQUIRED and REQUIRED[c.qualified_name]<=s['rank'])
        entries.extend([('ajustes premium beneficios','Consulta tus cuotas y ventajas.'),('ajustes premium autoresponder','Respuestas automáticas del servidor vinculado.'),('ajustes premium reaccion','Roles de reacción del servidor vinculado.'),('ajustes premium bienvenida','Bienvenidas adicionales.'),('bot antiraid-premium','Defensa avanzada · administrador y servidor vinculado.'),('bot antinuke-premium','Defensa avanzada · administrador y servidor vinculado.'),('dashboard','Configura tus funciones y planes.')])
        if s['rank']>=3:entries.extend([('bot backup-seguro','Exporta estructura y permisos del servidor vinculado.'),('setalianza','Registra una alianza · administrador.'),('removealianza','Retira una alianza · administrador.'),('ajustes premium apodo','Personaliza el apodo del bot.')])
        if s['rank']>=4:entries.append(('ajustes premium identidad','Personaliza avatar, banner y biografía.'))
        v=Catalog(i.user.id,entries,'♛ '+s['name']+' · Comandos','premium');await i.response.send_message(embed=v.make(),view=v,ephemeral=True)
    # Keep backups independent of old potentially destructive restoration routines.
    group=bot.tree.get_command('bot')
    if len(group.commands)<25:
        @group.command(name='backup-seguro',description='Exporta canales, roles y permisos del servidor (Premium)')
        async def backup(i:discord.Interaction):
            if not staff_allowed(i.user,i.guild):
                from nexus_ui import send_access_denied
                return await send_access_denied(i)
            if rank(bot,i.guild)<3:return await premium_denied(i)
            from nexus_disaster_recovery import raid_busy,active,check_quota,consume_quota
            if i.user.id!=i.guild.owner_id:return await i.response.send_message('Solo el propietario puede crear copias.',ephemeral=True)
            if raid_busy(bot,i.guild) or active(bot,i.guild.id) or active(bot,i.guild.id,'disaster_capture_tasks'):return await i.response.send_message('Finaliza AntiRaid o las operaciones de recuperación primero.',ephemeral=True)
            try:check_quota(i.guild.id,rank(bot,i.guild));consume_quota(i.guild.id,rank(bot,i.guild))
            except ValueError as exc:return await i.response.send_message(str(exc),ephemeral=True)
            data=create_backup(i.guild);f=discord.File(io.BytesIO(json.dumps(data,ensure_ascii=False,indent=2).encode()),filename=f'nexus-backup-{i.guild.id}.json');e=discord.Embed(title='✦ Copia de seguridad creada',description=f'{len(data["channels"])} canales · {len(data["roles"])} roles. Exportación de estructura y permisos; no incluye mensajes ni tokens.',color=0xD4AF37);e.set_image(url=URL+'/studio/banner/backup_v12');await i.response.send_message(embed=e,file=f,ephemeral=True)
