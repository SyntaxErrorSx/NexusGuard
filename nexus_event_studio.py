"""Automatic-message decoration only. Never changes routing, mentions, sanctions or log data."""
import base64
import io
import logging
import re
from nexus_storage import read_json, atomic_json

FILE='ng_event_studio.json'
LOG=logging.getLogger(__name__)
# Stable identifiers, independent of language and dynamic message content.
EVENTS={
 'evento bienvenida':('Bienvenida','¡Bienvenido a la comunidad!','Un miembro nuevo se ha unido al servidor.','welcome'),
 'evento despedida':('Despedida','¡Hasta luego!','Un miembro salió del servidor.','welcome'),
 'evento bienvenida dm':('Bienvenida por DM','¡Bienvenido!','Nos alegra tenerte en la comunidad.','welcome'),
 'audit_edit':('Logs · mensajes editados','Mensaje editado','Modificación registrada en un canal público.','logs_edit'),
 'audit_delete':('Logs · mensajes eliminados','Mensaje eliminado','Eliminación registrada en un canal público.','logs_delete'),
 'audit_voice':('Logs · voz','Actividad de voz','Cambio de canal de voz registrado.','logs_voice'),
 'audit_staff':('Logs · staff','Actividad administrativa','Acción administrativa registrada.','logs_staff'),
 'audit_general':('Logs · miembros / general','Actividad del servidor','Cambio registrado en el servidor.','logs_general'),
 'log_general':('Auditoría · otros registros','Registro de NexusGuard','Se registró una actividad.','logs_general'),
 'log_moderation':('Auditoría · moderación','Moderación · sanción','Usuario, responsable y motivo de la acción.','staff'),
 'log_spam':('Auditoría · spam y menciones','Spam bloqueado','Se registró la detección y la acción aplicada.','logs_general'),
 'log_scam':('Auditoría · AntiScam','Anti-Scam / phishing','Resultado de la protección contra estafas.','logs_general'),
 'log_bots':('Auditoría · AntiBots','AntiBots · Actividad detectada','Actividad de un bot registrada.','antibots'),
 'log_alts':('Auditoría · AntiAlts','AntiAlts · Cuenta detectada','Evaluación de seguridad y resultado.','logs_general'),
 'log_ai':('Auditoría · IA DETECTED','IA DETECTED','La revisión de seguridad registró una detección.','security'),
 'log_credentials':('Auditoría · credenciales','Credential detected','Protección de credenciales activada.','logs_general'),
 'log_members':('Auditoría · miembros','Nuevo miembro','Entrada o salida de un miembro.','logs_general'),
 'log_captcha':('Auditoría · captcha','Captcha verificado','Resultado de la verificación.','logs_general'),
 'log_filters':('Auditoría · filtros','Enlace bloqueado','El filtro del servidor bloqueó contenido.','logs_general'),
 'evento defensa global':('Defensa global · incidentes','Global Defense','Incidente de seguridad registrado.',''),
 'evento defensa':('AntiRaid / AntiNuke · alertas','Defensa activa','Incidente detectado por NexusGuard.','antiraid'),
 'defense_status':('AntiRaid / AntiNuke · estado','Defensa del servidor','Estado de la protección.','antiraid'),
 'evento llegada bot':('Entrada de bots','Bot añadido','Un bot se ha unido al servidor.','antibots'),
 'evento llegada nexus':('NexusGuard añadido','NexusGuard conectado','El bot se ha unido a un servidor.','onboarding'),
 'evento avisos':('Avisos del dashboard','Novedades de NexusGuard','Hay novedades disponibles.',''),
 'official_news':('Anuncios oficiales','NexusGuard · Avisos','Comunicado oficial de Nexus Studios.',''),
 'official_offer':('Promociones oficiales','Oferta especial','Consulta las novedades de la tienda.',''),
 'evento automod':('AutoMod · avisos al usuario','Contenido bloqueado','El filtro de seguridad bloqueó contenido.','security'),
 'notice_scam':('AntiScam · aviso / DM','Scam detectado','Se detectaron señales de posible estafa.','scam_v142'),
 'notice_credentials':('ProtectUser · aviso / DM','Credential detected','Revoca y reemplaza la clave expuesta.','credential_v142'),
 'notice_globalban':('Ban global · aviso','Acceso global bloqueado','Resultado del bloqueo de seguridad global.','globalban_v142'),
 'notice_zalgo':('AntiZalgo · aviso','Anti-Zalgo','Texto abusivo bloqueado.','zalgo_v142'),
 'notice_alts':('AntiAlts · aviso / DM','NexusGuard · Seguridad','Resultado de la evaluación de seguridad.','alts_v142'),
 'notice_ban':('Moderación · DM de baneo','Has sido baneado','Información sobre el baneo y cómo apelar.','ban'),
 'notice_birthdays':('Comunidad · cumpleaños','¡Feliz cumpleaños!','La comunidad celebra un cumpleaños.','community'),
 'notice_reminders':('Recordatorios · DM','Recordatorio','Tu recordatorio programado.','community'),
 'notice_updates':('NexusMusic · actualizaciones','Nueva actualización de NexusMusic','Hay una versión disponible.',''),
 'notice_payments':('Nexus Payments · DM','Nexus Payments','Notificación de tu pedido.',''),
 'notice_ticket':('Tickets · apertura','Soporte','Bienvenido a tu canal privado de soporte.','tickets_v12'),
 'notice_alliance':('Comunidad · alianzas','Alianza completada','Se ha registrado una alianza.','alliance_v12'),
 'notice_captcha':('Captcha · avisos','Verificación','Resultado de la verificación.',''),
 'notice_trap':('Canal trampa · detección','Canal trampa','Resultado de la protección del canal.','detected'),
 'notice_health':('Estado · alertas de salud','Estado de NexusGuard','Se detectó un problema de configuración.',''),
 'evento niveles':('Niveles · subida automática','¡Subiste de nivel!','Un miembro alcanzó un nuevo nivel.',''),
 'evento social':('Social Live · notificaciones','Nueva publicación','Hay contenido nuevo disponible.','social_video'),
 'evento verificación':('Verificación · avisos','Verificación','Actividad de verificación registrada.',''),
}
# A custom emoji works in embed titles, descriptions and fields, not in plain-text footer/author.
GLOBAL_ONLY={'notice_payments','notice_reminders'}
SLOTS=('title_start','title_end','description_start','description_end','field_name_start','field_name_end','field_value_start','field_value_end')
NO_FIELDS={'evento bienvenida','evento despedida','evento bienvenida dm','evento automod','notice_scam','notice_credentials','notice_zalgo','notice_alts','notice_ban','notice_birthdays','notice_reminders','notice_payments','notice_ticket','notice_alliance','notice_health'}
EXAMPLE_FIELDS={'audit_edit':[['Autor / editor','Miembro de ejemplo'],['Canal','#general'],['Mensaje','Abrir mensaje'],['Antes','Contenido anterior'],['Después','Contenido nuevo']], 'notice_globalban':[['Usuario','Miembro de ejemplo'],['Motivo','Motivo registrado']], 'evento defensa':[['Actividad confirmada','Acciones registradas'],['Respuesta','Resultado'],['Estado del bloqueo','Estado real'],['Recuperación','Opciones de recuperación']], 'official_offer':[['Producto','Precio anterior → precio nuevo'],['Explorar ofertas','Premium · Tienda']]}
SLOT_LABELS=dict(zip(SLOTS,('Inicio del título','Final del título','Inicio de la descripción','Final de la descripción','Inicio del nombre de campo','Final del nombre de campo','Inicio del valor de campo','Final del valor de campo')))

def read():
    d=read_json(FILE,{})
    if not isinstance(d,dict):raise ValueError('Configuración de eventos inválida.')
    return d

def owner(uid):
    from config import OWNER_IDS
    return uid in OWNER_IDS

def entitled(bot,guild):
    # All Bastion products have rank 4 in commerce; check actual product, not rank.
    from nexus_commerce import active_grants,load
    for g in active_grants(load(),who=guild.owner_id,gid=guild.id):
        p=g['product']
        if p.get('key')=='server_iii' or p.get('personal') in ('ascendant','eternity'):return True
    premium=getattr(bot,'premium',None)
    if premium:
        snap=getattr(premium,'_legacy_snapshot',premium.snapshot)(guild.owner_id)
        return bool(snap.get('active') and snap.get('plan') in ('ascendant','eternity') and str(guild.id) in map(str,snap.get('servers',[])))
    return False

def allowed(bot,guild,member,d=None):
    if owner(member.id):return True
    if member.id!=guild.owner_id and not getattr(member.guild_permissions,'administrator',False):return False
    d=read() if d is None else d
    return d.get('enabled') is True and entitled(bot,guild)

def emoji_assets(bot,guild,global_scope=False):
    from nexus_embed_studio import usable_emoji
    rows={}
    guild_emojis=list(getattr(guild,'emojis',()))
    recent=getattr(bot,'event_studio_uploaded',{})
    if guild:
        import time
        # Only bridge the short upload/cache race, never retain deleted emoji indefinitely.
        guild_emojis.extend(e for g,e,until in recent.values() if g==guild.id and until>time.monotonic())
    for e in [*guild_emojis,*(getattr(bot,'brand_emojis',()) if global_scope else ())]:
        if usable_emoji(e):rows[str(e.id)]={'id':str(e.id),'name':e.name,'animated':bool(e.animated),'url':str(e.url),'markup':str(e)}
    return list(rows.values())

def validate(raw,assets):
    if not isinstance(raw,dict) or set(raw)-{'title','note','color','placements'}:raise ValueError('Estilo inválido.')
    out={}
    for k,limit in [('title',72),('note',300)]:
        v=raw.get(k,'')
        if not isinstance(v,str) or len(v)>limit:raise ValueError('Texto demasiado largo.')
        # Disallow mentions, custom markup and control chars in free text; emojis are selected separately.
        if re.search(r'<[@#a:]|@everyone|@here|[\x00-\x08\x0b-\x1f]',v,re.I):raise ValueError('Usa texto sin menciones ni etiquetas Discord.')
        if re.search(r'[\\`*_~|>\[\]]',v) or re.search(r'https?://|discord\.gg/',v,re.I):raise ValueError('Usa texto simple, sin enlaces ni marcas de formato.')
        if v.strip():out[k]=v.strip()
    color=raw.get('color','')
    if color:
        if not isinstance(color,str) or not re.fullmatch(r'#[a-fA-F0-9]{6}',color):raise ValueError('Color inválido.')
        out['color']=color
    placements=raw.get('placements',[]);ids={x['id'] for x in assets}
    if not isinstance(placements,list) or len(placements)>12:raise ValueError('Máximo 12 posiciones de emoji.')
    clean=[]
    for row in placements:
        if not isinstance(row,dict) or set(row)!={'slot','emoji','field'} or row['slot'] not in SLOTS:raise ValueError('Posición inválida.')
        field=row['field'];eid=row['emoji']
        if type(field) is not int or not -1<=field<25 or not isinstance(eid,str) or eid not in ids:raise ValueError('Emoji o campo no disponible.')
        if not row['slot'].startswith('field_'):field=-1
        clean.append(dict(slot=row['slot'],emoji=eid,field=field))
    if clean:out['placements']=clean
    return out

def image_bytes(raw):
    from PIL import Image
    if not isinstance(raw,str) or len(raw)>350000:raise ValueError('Emoji máximo 256 KB.')
    try:
        b=base64.b64decode(raw,validate=True)
        if not 0<len(b)<=262144:raise ValueError()
        with Image.open(io.BytesIO(b)) as im:
            if im.format not in ('PNG','GIF','JPEG','WEBP') or im.width*im.height>1_048_576 or getattr(im,'n_frames',1)>200:raise ValueError()
            if im.format=='WEBP':raise ValueError() # Discord emoji upload accepts PNG, JPEG, GIF.
            im.verify()
        return b
    except Exception:raise ValueError('Emoji inválido. Usa PNG, JPG o GIF de hasta 256 KB.') from None

def log_path(title):
    t=title.casefold()
    for key,words in [('log_ai',('ia detected',)),('log_scam',('anti-scam','antiscam','phishing')),('log_bots',('antibots',)),('log_alts',('antialts','posible alt','cuenta sospechosa','cuenta nueva')),('log_credentials',('credential','credencial','protectuser')),('log_spam',('spam','mass dm')),('log_captcha',('captcha',)),('log_filters',('enlace bloqueado','invitación bloqueada','lenguaje bloqueado','zalgo','comando extraño')),('log_moderation',('moderación','mute','warn','desbaneado','baneado','expulsado','blacklist')),('log_members',('nuevo miembro','salió','miembro salió'))]:
        if any(w in t for w in words):return key
    return 'log_general'

def get_bot(guild):
    try:return guild._state._get_client()
    except (AttributeError,TypeError):return None

def effective(bot,guild,path,d):
    if guild and path not in GLOBAL_ONLY and d.get('enabled') is True:
        row=d.get('guilds',{}).get(str(guild.id),{}).get(path)
        if row and entitled(bot,guild):return row,guild,False
    row=d.get('global',{}).get(path,{})
    gid=row.get('source')
    return row.get('style',{}),bot.get_guild(int(gid)) if gid else None,True

def decorate(embed,bot,guild,path):
    """Best effort: an unavailable style must never block the original event."""
    if path not in EVENTS or not bot:return
    try:
        style,source,global_scope=effective(bot,guild,path,read())
        if not style:return
        # Work on a copy, commit only after validation. Guard repeat attempts on same embed.
        if getattr(embed,'_event_studio_applied',False):return
        markers={x['id']:x['markup'] for x in emoji_assets(bot,source,global_scope)}
        candidate=embed.copy()
        def change(old,new,limit):
            return new if len(new)<=limit and len(candidate)+len(new)-len(old)<=6000 else old
        def add(old,slot,field=-1):
            old=old or ''; tokens=[markers.get(p['emoji'],'') for p in style.get('placements',[]) if p['slot']==slot and p['field'] in (-1,field)]
            tokens=' '.join(filter(None,tokens))
            return ' '.join(filter(None,(tokens,old) if slot.endswith('_start') else (old,tokens)))
        for key,limit in [('title',256),('description',4096)]:
            old=getattr(candidate,key) or '';new=old
            if key=='title' and style.get('title'):new=style['title']+' · '+new
            if key=='description' and style.get('note'):new='\n\n'.join(filter(None,(new,style['note'])))
            new=add(add(new,key+'_start'),key+'_end')
            if new!=old:setattr(candidate,key,change(old,new,limit))
        for i,f in enumerate(candidate.fields):
            name=change(f.name,add(add(f.name,'field_name_start',i),'field_name_end',i),256)
            value=add(add(f.value,'field_value_start',i),'field_value_end',i)
            if len(value)>1024 or len(candidate)+len(name)-len(f.name)+len(value)-len(f.value)>6000:value=f.value
            candidate.set_field_at(i,name=name,value=value,inline=f.inline)
        if style.get('color'):candidate.color=int(style['color'][1:],16)
        embed.title=candidate.title;embed.description=candidate.description;embed.color=candidate.color
        for i,f in enumerate(candidate.fields):embed.set_field_at(i,name=f.name,value=f.value,inline=f.inline)
        try:embed._event_studio_applied=True
        except AttributeError:pass
    except Exception:LOG.warning('Event decoration skipped: %s',path,exc_info=True)

def apply(embed,guild,path,bot=None):
    decorate(embed,bot or get_bot(guild),guild,path)

async def action(bot,guild,member,payload):
    import discord
    import asyncio
    d=read();is_owner=owner(member.id)
    if not allowed(bot,guild,member,d):raise PermissionError('Editor reservado a Nexus Bastion III, Ascendant o Eternity vinculada al servidor y habilitado por Nexus Studios.')
    if payload is None:payload={'action':'get'}
    if not isinstance(payload,dict):raise ValueError('Solicitud inválida.')
    op=payload.get('action');scope=payload.get('scope','global' if is_owner else 'local')
    if scope not in ('global','local') or scope=='global' and not is_owner:raise PermissionError()
    source=guild
    if scope=='global' and payload.get('source'):
        sid=str(payload['source'])
        if not sid.isdigit():raise ValueError('Servidor inválido.')
        source=bot.get_guild(int(sid))
        if not source:raise ValueError('Servidor no conectado.')
    if op=='toggle':
        if not is_owner or type(payload.get('enabled')) is not bool:raise PermissionError()
        d['enabled']=payload['enabled'];atomic_json(FILE,d)
    elif op=='save':
        path=payload.get('path')
        if not isinstance(path,str) or path not in EVENTS:raise ValueError('Evento desconocido.')
        if scope=='local' and path in GLOBAL_ONLY:raise PermissionError('Aviso reservado a Nexus Studios.')
        style=validate(payload.get('style'),emoji_assets(bot,source,scope=='global'))
        rows=d.setdefault('global',{}) if scope=='global' else d.setdefault('guilds',{}).setdefault(str(guild.id),{})
        if style:rows[path]={'source':str(source.id),'style':style} if scope=='global' else style
        else:rows.pop(path,None)
        atomic_json(FILE,d)
    elif op=='upload':
        name=payload.get('name','')
        if not isinstance(name,str) or not re.fullmatch(r'[a-zA-Z0-9_]{2,32}',name):raise ValueError('Nombre: 2–32 letras, números o guion bajo.')
        b=await asyncio.to_thread(image_bytes,payload.get('data'))
        try:
            if scope=='global':
                e=await bot.create_application_emoji(name=name,image=b)
                bot.brand_emojis=[*getattr(bot,'brand_emojis',()),e]
            else:
                perms=getattr(guild.me,'guild_permissions',None)
                if not perms or not (getattr(perms,'create_expressions',False) or getattr(perms,'manage_expressions',False) or getattr(perms,'manage_emojis_and_stickers',False)):raise PermissionError('El bot necesita permiso para crear expresiones en tu servidor.')
                e=await guild.create_custom_emoji(name=name,image=b,reason='NexusGuard · Editor de eventos')
                import time
                recent=getattr(bot,'event_studio_uploaded',{})
                recent={k:v for k,v in recent.items() if v[2]>time.monotonic()}
                recent[str(e.id)]=(guild.id,e,time.monotonic()+20);bot.event_studio_uploaded=recent
        except discord.HTTPException:raise ValueError('Discord rechazó el emoji. Comprueba permisos, formato, límites y espacio disponible.') from None
        result={'id':str(e.id),'name':e.name,'animated':bool(e.animated),'url':str(e.url),'markup':str(e)}
        # Avoid relying on the gateway cache updating before the HTTP response.
        return {'uploaded':result}
    elif op!='get':raise ValueError('Acción inválida.')
    return dict(owner=is_owner,enabled=d.get('enabled') is True,source=str(source.id),sources=[{'id':str(g.id),'name':g.name} for g in sorted(bot.guilds,key=lambda g:g.name.casefold())] if is_owner else [],emojis=emoji_assets(bot,source,scope=='global'),events={k:dict(label=v[0],title=v[1],body=v[2],banner=v[3],fields=EXAMPLE_FIELDS.get(k,[] if k in NO_FIELDS else [['Usuario','Miembro de ejemplo'],['Resultado','Actividad registrada']])) for k,v in EVENTS.items() if is_owner or k not in GLOBAL_ONLY},slots=SLOT_LABELS,styles=d.get('global',{}) if scope=='global' else d.get('guilds',{}).get(str(guild.id),{}))
