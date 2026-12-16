"""Dashboard read models, owner-only release notes and explicit permission remediation."""
from datetime import datetime, timezone
from uuid import uuid4
from nexus_storage import atomic_json, read_json

NEWS_FILE = 'ng_dashboard_news.json'

# Only flags backed by real settings count toward the score. Configuration-only
# modules are intentionally not counted as switched off.
def module_map(cfg, *, staff=False, sections=(), defense=None, rank=0, logs=False):
    allowed=set(sections)
    groups={}
    def add(group,label,target,value=None,detail=''):
        groups.setdefault(group,[]).append(dict(label=label,target=target,state='settings' if value is None else 'on' if value else 'off',detail=detail))
    def flag(group,label,target,key,default=False):
        if target in allowed:add(group,label,target,bool(cfg.get(key,default)))
    if staff:
        s=defense or {}
        add('Seguridad','Anti-Nuke','defense',s.get('nuke_enabled'),'Protección automática; distinta del bloqueo activo.')
        add('Seguridad','Anti-Raid','defense',s.get('raid_auto'),'Detección automática; no activa un lockdown manual.')
        add('Seguridad','Ban global NexusGuard','seguridad',None,'Política central del bot; no se modifica por servidor.')
    for label,target,key in [('AntiAlts','seguridad','anti_alts'),('Anti-Bots','antibots','anti_bots_externos'),('Verificación','verificacion','captcha'),('Canal trampa','canal-trampa','trap_channel')]:flag('Seguridad',label,target,key)
    for label,target,key in [('Estafas','seguridad','anti_scam'),('Menciones','seguridad','anti_everyone'),('Nombres spam','seguridad','anti_nick_spam'),('Enlaces','links','anti_links'),('Invitaciones','links','anti_invite'),('DM al bot','filtros','anti_massdm'),('Zalgo','filtros','anti_zalgo'),('Mayúsculas','filtros','anti_mayusculas'),('Repetición','filtros','anti_repeticion'),('Palabras','filtros','filtrar_palabras')]:flag('AutoMod',label,target,key)
    if staff:
        add('AutoMod','ProtectUser','guard-v142',bool(cfg.get('protectuser',False)))
        add('AutoMod','AutoMod Studio','v14-automod',bool(cfg.get('v14',{}).get('automod',{}).get('enabled',False)))
        # The individual filters depend on the Studio master switch.
        auto=cfg.get('v14',{}).get('automod',{})
        for key,label in [('mentions','Menciones Studio'),('duplicate','Duplicados'),('burst','Ráfagas de spam'),('emoji','Exceso de emojis'),('zalgo','Zalgo Studio'),('lines','Saltos de línea'),('stickers','Stickers'),('polls','Encuestas'),('attachments','Adjuntos'),('url_burst','Spam de enlaces'),('spoiler_spam','Spoilers'),('long_message','Mensajes largos'),('char_repeat','Caracteres repetidos')]:
            add('AutoMod avanzado',label,'v14-automod',bool(auto.get('enabled') and auto.get(key)), 'Requiere que AutoMod Studio esté activo.')
    if 'bienvenida' in allowed:
        add('Comunidad','Bienvenidas','bienvenida',bool(cfg.get('welcome_channel') or cfg.get('welcome_auto',True)))
        add('Comunidad','Despedidas','bienvenida',bool(cfg.get('goodbye_channel')))
    flag('Comunidad','Bienvenida por DM','bienvenida-dm','dmwelcome_enabled')
    flag('Comunidad','Comunidad en la web','public-showcase','web_showcase_public')
    flag('Comunidad','Minijuegos','minigames','games_enabled')
    flag('Comunidad','Memes','memes','memes_enabled')
    flag('Comunidad','Juegos gratis','freegames','freegames_enabled')
    flag('Comunidad','Logros y experiencia','achievements','achievements_enabled')
    flag('Comunidad','Boosts','boost-notices','boost_notice_enabled')
    flag('Comunidad','Invitaciones de miembros','invite-notices','invite_notice_enabled')
    flag('Comunidad','Panel de autoroles','selfroles','selfroles_enabled')
    flag('Integraciones','IA Roleplay','roleplay','roleplay_enabled')
    if 'afk-notices' in allowed:add('Comunidad','AFK','afk-notices')
    flag('Integraciones','Nexus AI','ia','ai_enabled',True)
    if staff:
        v=cfg.get('v14',{})
        add('Comunidad','Niveles y XP','v14-levels',bool(v.get('levels',{}).get('enabled')))
        add('Comunidad','Cumpleaños','v14-birthdays',bool(v.get('birthdays',{}).get('enabled')))
        for label,key in [('Roles automáticos','autoroles'),('Apodos','nicknames'),('Contadores','stats'),('Voz temporal','voice'),('Formularios','forms'),('Mensajes','messages'),('Comandos personalizados','custom')]:
            add('Comunidad',label,'v14-'+key,None,'Reglas y elementos configurables.')
        add('Integraciones','Social / Live','social-center',None,'Suscripciones por cuenta y red social.')
        add('Soporte y registro','Tickets','tickets-v12',None,'Publicación y ajustes de paneles.')
        add('Soporte y registro','Copias de seguridad','backups-v12',None,'Copias manuales y automáticas según plan.')
        add('Soporte y registro','Alianzas','alliances-v12',None)
        add('Soporte y registro','Moderación','moderacion',None)
        add('Soporte y registro','Casos','v14-cases',None)
        add('Soporte y registro','Registro de auditoría','v14-audit',None)
        add('Soporte y registro','Auditoría de permisos','permission-audit',None)
        if 'logs' in allowed:add('Soporte y registro','Centro de logs','logs',bool(logs))
        add('Registro y confianza','Bitácora','control-audit',bool(logs and cfg.get('control_audit_enabled',True)))
        add('Registro y confianza','Avisos','control-notices',bool(cfg.get('control_notice_channel')))
        add('Registro y confianza','Confianza','control-trust',None)
        add('Registro y confianza','Lista blanca','control-whitelist',None)
        add('Registro y confianza','Idioma del bot','control-language',None)
        add('Registro y confianza','Registro de incorporación','control-join',None)
    cards=[]
    for name,items in groups.items():
        active=sum(i['state']=='on' for i in items);total=sum(i['state']!='settings' for i in items)
        cards.append(dict(name=name,items=items,active=active,total=total))
    security=[x for g in cards if g['name'] in ('Seguridad','AutoMod') for x in g['items'] if x['state']!='settings']
    return dict(groups=cards,active=sum(g['active'] for g in cards),total=sum(g['total'] for g in cards),score=round(100*sum(x['state']=='on' for x in security)/len(security)) if security else None)

def news_action(uid,payload,owner_ids,path=None):
    path=path or NEWS_FILE
    rows=read_json(path,[])
    if not isinstance(rows,list):raise RuntimeError('No se pudo guardar')
    if payload is None:return {'items':list(reversed(rows)),'owner':uid in owner_ids}
    if uid not in owner_ids:raise PermissionError('Solo el owner de NexusGuard puede publicar novedades.')
    if not isinstance(payload,dict):raise ValueError('Solicitud inválida.')
    if payload.get('action')=='publish' and {'action','title','body','version'}<=set(payload)<= {'action','title','body','version','banner','broadcast','destination','format'}:
        for key,limit,required in [('title',120,True),('body',4000,True),('version',40,False)]:
            val=payload[key]
            if not isinstance(val,str) or len(val)>limit or (required and not val.strip()):raise ValueError('Texto inválido o demasiado largo.')
        from urllib.parse import urlsplit
        banner=payload.get('banner','')
        if not isinstance(banner,str) or len(banner)>500 or (banner and (urlsplit(banner).scheme!='https' or not urlsplit(banner).hostname or urlsplit(banner).username or urlsplit(banner).password)):raise ValueError('Banner HTTPS inválido.')
        broadcast=payload.get('broadcast',False);destination=payload.get('destination','staff');message_format=payload.get('format','embed')
        if type(broadcast) is not bool or destination not in ('public','staff') or message_format not in ('embed','text'):raise ValueError('Destino o formato inválido.')
        rows.append(dict(banner=banner,broadcast=broadcast,destination=destination,format=message_format,id=uuid4().hex,title=payload['title'].strip(),body=payload['body'].strip(),version=payload['version'].strip(),at=datetime.now(timezone.utc).isoformat()))
        rows=rows[-100:]
    elif payload.get('action')=='delete' and set(payload)=={'action','id'}:
        if not any(x['id']==payload['id'] for x in rows):raise ValueError('Novedad inexistente.')
        rows=[x for x in rows if x['id']!=payload['id']]
    else:raise ValueError('Acción inválida.')
    try:atomic_json(path,rows)
    except OSError:raise RuntimeError('No se pudo guardar') from None
    return {'items':list(reversed(rows)),'owner':True}

# Role permission flags are valid Discord permission attributes. Keep findings
# contextual: privileged staff roles are not automatically misconfigured.
RISK={
'administrator':('Administrador','Control total; ignora restricciones de canales.'),
'manage_guild':('Gestionar servidor','Puede cambiar ajustes del servidor e integraciones.'),
'manage_roles':('Gestionar roles','Puede cambiar roles inferiores y sus permisos.'),
'manage_channels':('Gestionar canales','Puede modificar o borrar canales.'),
'manage_webhooks':('Gestionar webhooks','Puede crear o modificar emisores de mensajes.'),
'ban_members':('Banear miembros','Puede excluir miembros del servidor.'),
'kick_members':('Expulsar miembros','Puede expulsar miembros del servidor.'),
'moderate_members':('Moderar miembros','Puede restringir temporalmente a miembros.'),
'mention_everyone':('Menciones masivas','Puede mencionar a todos y a roles no mencionables.'),
'manage_messages':('Gestionar mensajes','Puede eliminar mensajes ajenos.'),
'manage_threads':('Gestionar hilos','Puede modificar o borrar hilos.'),
'view_audit_log':('Ver registro de auditoría','Acceso a eventos administrativos.'),
'use_external_apps':('Apps externas','Puede publicar respuestas de aplicaciones externas.'),
'create_instant_invite':('Crear invitaciones','Puede compartir invitaciones al servidor.'),
'manage_events':('Gestionar eventos','Puede alterar eventos de la comunidad.'),
'manage_expressions':('Gestionar expresiones','Puede administrar emojis y stickers.'),
'mute_members':('Silenciar voz','Puede silenciar miembros en voz.'),
'deafen_members':('Ensordecer voz','Puede ensordecer miembros en voz.'),
'move_members':('Mover miembros','Puede mover o desconectar miembros de voz.'),
}
URGENT={'administrator','manage_roles','manage_channels','manage_webhooks','manage_guild','ban_members','kick_members'}
BOT_REQUIRED={'view_audit_log':'AntiNuke y auditoría','manage_roles':'Verificación y cuarentena','manage_channels':'Canales y recuperación','kick_members':'Expulsiones','ban_members':'Baneos','moderate_members':'Timeouts','manage_messages':'AutoMod','send_messages':'Avisos','embed_links':'Embeds','attach_files':'Tarjetas y archivos'}

def can_fix(guild,actor,role):
    me=guild.me
    return bool(me and actor.id==guild.owner_id and me.guild_permissions.manage_roles and not role.managed and role<me.top_role and (role.is_default() or role not in me.roles))

def audit_permissions(guild,actor,cfg,roles=None,legacy_log=None):
    roles=list(guild.roles if roles is None else roles)
    role_ids={r.id:r for r in roles}
    rows=[]; seen=set()
    def add(severity,kind,title,detail,**extra):
        key=(kind,title,detail)
        if key not in seen:
            seen.add(key);rows.append(dict(severity=severity,kind=kind,title=title,detail=detail,**extra))
    for role in roles:
        everyone=role.is_default(); perms=role.permissions
        for key,(name,desc) in RISK.items():
            if not getattr(perms,key,False):continue
            severity=('urgent' if key in URGENT else 'warning') if everyone else ('warning' if key in URGENT else 'info')
            if everyone and key=='create_instant_invite':severity='info'
            if role.managed:severity='info' if not everyone else severity
            title=f'{role.name} · {name}'
            detail=desc+(' Está concedido a todos los miembros.' if everyone else ' Revisa si este rol realmente necesita este permiso.')
            if role.managed:detail+=' Rol gestionado por una integración; no se modifica aquí.'
            add(severity,'role',title,detail,role_id=str(role.id),permission=key,expected=str(perms.value),fixable=can_fix(guild,actor,role))
    scanned=0
    for channel in guild.channels:
        if not channel.permissions_for(actor).view_channel:continue
        scanned+=1
        for target,overwrite in channel.overwrites.items():
            everyone=target.id==guild.default_role.id
            target_name=role_ids[target.id].name if target.id in role_ids else str(getattr(target,'display_name',target.id))
            for key in RISK.keys() & (URGENT|{'mention_everyone','manage_messages','manage_threads','use_external_apps'}):
                if getattr(overwrite,key,None) is True:add('warning' if everyone else 'info','channel',f'{channel.name} · {RISK[key][0]}', f'Permiso explícito para {target_name}. '+RISK[key][1])
        if guild.me and not channel.permissions_for(guild.me).view_channel:
            add('info','channel',channel.name,'El bot no puede ver este canal; no se garantiza cobertura de moderación.')
    if guild.me:
        for key,desc in BOT_REQUIRED.items():
            if not getattr(guild.me.guild_permissions,key,False):add('warning','bot',f'NexusGuard · falta {key}',desc+' puede verse limitado.')
        for key in ('captcha_pending_role','captcha_verified_role'):
            try: role=guild.get_role(int(cfg.get(key) or 0))
            except (ValueError,TypeError):role=None
            if cfg.get(key) and (role is None or role.managed or role>=guild.me.top_role or role.is_default()):add('urgent','verification',key,'El rol no existe o no es administrable por el bot.')
            elif role and any(getattr(role.permissions,k,False) for k in URGENT):add('urgent','verification',key,'El rol de verificación concede permisos administrativos peligrosos.')
        if cfg.get('captcha_pending_role') and str(cfg.get('captcha_pending_role'))==str(cfg.get('captcha_verified_role')):add('urgent','verification','Roles de verificación iguales','El rol pendiente y verificado deben ser diferentes.')
    from nexus_audit_logs import effective,staff_channel,KINDS
    for key in KINDS:
        cid=effective(cfg,key,legacy_log)
        if cid:
            try:c=guild.get_channel(int(cid))
            except (ValueError,TypeError):c=None
            if not staff_channel(guild,c,actor):add('urgent','logs',f'Logs · {KINDS[key]}','El canal no cumple la política de privacidad o los permisos requeridos.')
    rows.sort(key=lambda x:({'urgent':0,'warning':1,'info':2}[x['severity']],x['kind'],x['title']))
    return dict(roles=len(roles),channels=scanned,total_channels=len(guild.channels),urgent=sum(x['severity']=='urgent' for x in rows),warnings=sum(x['severity']=='warning' for x in rows),info=sum(x['severity']=='info' for x in rows),findings=rows[:1000],truncated=len(rows)>1000)

async def remove_permission(guild,actor,payload):
    import discord
    if actor.id!=guild.owner_id:raise PermissionError('Solo el propietario del servidor puede quitar permisos desde esta auditoría.')
    if not isinstance(payload,dict) or set(payload)!={'action','role_id','permission','expected'} or payload['action']!='remove':raise ValueError('Solicitud inválida.')
    key=payload['permission'];rid=payload['role_id'];expected=payload['expected']
    if not isinstance(key,str) or key not in RISK or not isinstance(rid,str) or not rid.isascii() or not rid.isdigit() or not isinstance(expected,str):raise ValueError('Permiso o rol inválido.')
    # Fetch roles to reject stale snapshots; the bot must retain its own roles.
    try:roles=await guild.fetch_roles()
    except discord.HTTPException:raise RuntimeError('No se pudo consultar Discord.') from None
    role=next((r for r in roles if str(r.id)==rid),None)
    if role is None or not can_fix(guild,actor,role):raise PermissionError('Rol protegido o no administrable.')
    if str(role.permissions.value)!=expected or not getattr(role.permissions,key,False):raise ValueError('Los permisos cambiaron. Actualiza la auditoría antes de repetir.')
    if role.is_default() and (key in BOT_REQUIRED or key=='administrator') and not any(getattr(r.permissions,key,False) or r.permissions.administrator for r in guild.me.roles if not r.is_default()):raise PermissionError('No se puede quitar el permiso que utiliza NexusGuard.')
    p=discord.Permissions(role.permissions.value);setattr(p,key,False)
    try:await role.edit(permissions=p,reason=f'NexusGuard: auditoría de permisos, retirada de {key}, propietario {actor.id}')
    except discord.HTTPException:raise RuntimeError('Discord no confirmó la acción; actualiza la lista antes de repetir.') from None
    return {'removed':True,'permission':key,'role_id':rid}
