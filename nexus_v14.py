"""V14 guild studio. Configuration and execution live on the bot event loop."""
import asyncio, re, time, uuid, logging, math
from copy import deepcopy
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from urllib.parse import urlsplit
from nexus_storage import atomic_json, read_json
from nexus_v12 import rank, audit_web
from nexus_custom_commands import DEFAULT_PREFIX, ACTIONS, MOD_ACTIONS, validate_prefix
LOG=logging.getLogger(__name__)
from nexus_rate_limits import StatisticsBackoff
_STAT_BACKOFF=StatisticsBackoff()
PERSONAL='ng_v14_personal.json'
RUNTIME='ng_v14_runtime.json'
LIMITS={'messages':(5,10,20,40,80),'forms':(1,3,5,10,20),'custom':(0,3,8,20,50),'voice':(1,2,3,5,10),'stats':(3,5,8,12,20),'autoroles':(3,5,10,20,40),'nicknames':(1,3,5,10,20)}
LANGS=('es','en','pt','de','fr'); THEMES=('dark','black','light','system'); ACCENTS=('gold','plum','pink','wine','copper','moss','forest','twilight','embers','underwood','nocturne')
DEFAULT={'custom_prefix':DEFAULT_PREFIX,'levels':{'enabled':False,'message_mode':'embed','rate':1,'channel':'','color':'#D4AF37','voice':False,'reset':False,'ignore_channels':[],'ignore_roles':[],'rewards':[],'accumulate':True},'birthdays':{'enabled':False,'channel':'','role':'','hour':8,'zone':'America/Bogota'},'automod':{'enabled':False,'words':[],'log':'','caps':False},'disabled':[]}

def text(v,n,required=False):
    if not isinstance(v,str) or len(v)>n or (required and not v.strip()):raise ValueError('Texto inválido o demasiado largo.')
    return v.strip()
def flag(v):
    if type(v) is not bool:raise ValueError('Interruptor inválido.')
    return v
def integer(v,a,b):
    if type(v) is not int or not a<=v<=b:raise ValueError('Número fuera de rango.')
    return v
def color(v):
    if not isinstance(v,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',v):raise ValueError('Color inválido.')
    return v
def https(v):
    v=text(v,500)
    if not v:return ''
    try:p=urlsplit(v)
    except ValueError:raise ValueError('URL inválida.') from None
    if p.scheme!='https' or not p.hostname or p.username or p.password:raise ValueError('Usa una URL HTTPS pública.')
    return v
def zone(v):
    v=text(v,64,True)
    try:ZoneInfo(v)
    except (ZoneInfoNotFoundError,ValueError):raise ValueError('Zona horaria IANA inválida.') from None
    return v
def identifier(v):
    if not isinstance(v,str) or not re.fullmatch(r'\d{15,22}',v):raise ValueError('ID inválido.')
    return int(v)
def choice(v,options):
    if v not in options:raise ValueError('Opción inválida.')
    return v
def cfg(bot,guild):return getattr(bot,'v12_get_cfg',lambda _:{})(guild.id).get('v14',{})
def state(bot,guild):
    x=deepcopy(DEFAULT);stored=deepcopy(cfg(bot,guild));x.update(stored);x['levels']={**DEFAULT['levels'],**stored.get('levels',{})};return x
def quota(bot,guild,k):return LIMITS[k][max(0,min(4,rank(bot,guild)))]
def records(bot,guild,k):return cfg(bot,guild).get(k,[])[:quota(bot,guild,k)]
def disabled(bot,guild,path):return bool(guild and path in cfg(bot,guild).get('disabled',[]))
def protect(path):
    return path in {'dashboard','ajustes dasboard','ayuda','centro','ajustes sync','ajustes forcesync','nivelset','comunidad nivelset'} or path.startswith('ajustes premium ')
def persist_cfg(bot,guild,new):
    original=bot.v12_get_cfg(guild.id);old=original.get('v14');original['v14']=new
    try:bot.v14_save()
    except OSError:
        if old is None:original.pop('v14',None)
        else:original['v14']=old
        raise RuntimeError('No se pudo guardar') from None

def channel(guild,actor,v,kind='text',optional=False,*,require_embed=True):
    import discord
    if optional and not v:return ''
    c=guild.get_channel(identifier(v));cls={'text':discord.TextChannel,'voice':discord.VoiceChannel,'category':discord.CategoryChannel}[kind]
    if not isinstance(c,cls) or not guild.me:raise ValueError('Canal inválido.')
    bp=c.permissions_for(guild.me);up=c.permissions_for(actor)
    if not bp.view_channel or not up.view_channel:raise PermissionError('Canal sin acceso.')
    if kind=='text' and not (bp.send_messages and (bp.embed_links or not require_embed) and up.send_messages):raise PermissionError('Canal sin permiso para publicar.')
    if kind in ('voice','category') and not (bp.manage_channels and up.manage_channels):raise PermissionError('Se requiere Gestionar canales.')
    return str(c.id)
def role(guild,actor,v,optional=False):
    if optional and not v:return ''
    r=guild.get_role(identifier(v))
    from nexus_premium_features import safe_role
    if not safe_role(guild,r) or not guild.me.guild_permissions.manage_roles or (actor.id!=guild.owner_id and (not actor.guild_permissions.manage_roles or r>=actor.top_role)):raise PermissionError('Solo roles seguros, sin permisos especiales ni permisos de canal, bajo la jerarquía.')
    return str(r.id)
def autorole_safe(guild,r):
    from nexus_v142_security import verification_role
    return bool(verification_role(guild,r) and guild.me.guild_permissions.manage_roles)
def autorole(guild,actor,v):
    r=guild.get_role(identifier(v))
    if not autorole_safe(guild,r) or (actor.id!=guild.owner_id and (not actor.guild_permissions.manage_roles or r>=actor.top_role)):
        raise PermissionError('El rol automático puede tener permisos normales, pero no administración ni moderación; debe estar debajo de NexusGuard y de tu rol.')
    return str(r.id)

def list_ids(v,validate,maxn=30):
    if not isinstance(v,list) or len(v)>maxn:raise ValueError('Lista inválida.')
    return list(dict.fromkeys(validate(x) for x in v))
def runtime(gid):return read_json(RUNTIME,{}).get(str(gid),{})
def save_runtime(gid,row):
    data=read_json(RUNTIME,{});data[str(gid)]=row;atomic_json(RUNTIME,data)
def save_identity(uid,platform,identity):
    from nexus_v14_connections import PROVIDERS
    if platform not in PROVIDERS:raise ValueError('Proveedor inválido.')
    row=personal(uid);row.setdefault('connections',{})[platform]=identity;save_personal(uid,row);return {'ok':True}
def personal(uid):return read_json(PERSONAL,{}).get(str(uid),{})
def save_personal(uid,row):
    data=read_json(PERSONAL,{});data[str(uid)]=row;atomic_json(PERSONAL,data)

def validate_message(g,a,p):
    body=text(p.get('content',''),2000); title=text(p.get('title',''),256);desc=text(p.get('description',''),4096)
    if not (body or title or desc or p.get('fields') or p.get('image')):raise ValueError('Escribe un mensaje o embed.')
    fields=p.get('fields',[]);buttons=p.get('buttons',[])
    if not isinstance(fields,list) or len(fields)>10 or not isinstance(buttons,list) or len(buttons)>5:raise ValueError('Máximo 10 campos y 5 botones.')
    fields=[{'name':text(f.get('name',''),256,True),'value':text(f.get('value',''),1024,True)} for f in fields if isinstance(f,dict)]
    buttons=[{'label':text(f.get('label',''),80,True),'url':https(f.get('url',''))} for f in buttons if isinstance(f,dict)]
    if any(not b['url'] for b in buttons):raise ValueError('El botón necesita URL.')
    author=text(p.get('author',''),256);footer=text(p.get('footer',''),512)
    if sum(map(len,[title,desc,author,footer]))+sum(len(f['name'])+len(f['value']) for f in fields)>6000:raise ValueError('El embed supera 6000 caracteres.')
    return dict(name=text(p.get('name',''),80,True),channel=channel(g,a,p.get('channel')),content=body,title=title,description=desc,color=color(p.get('color','#D4AF37')),author=author,footer=footer,image=https(p.get('image','')),thumbnail=https(p.get('thumbnail','')),fields=fields,buttons=buttons)
def validate_item(g,a,k,p):
    if not isinstance(p,dict):raise ValueError('Configuración inválida.')
    if k=='messages':return validate_message(g,a,p)
    if k=='forms':
        from nexus_audit_logs import staff_channel
        cid=channel(g,a,p.get('channel'))
        if not staff_channel(g,g.get_channel(int(cid)),a):raise PermissionError('Selecciona un canal privado para administradores y el bot.')
        qs=p.get('questions',[])
        if not isinstance(qs,list) or not 1<=len(qs)<=5:raise ValueError('Entre 1 y 5 preguntas por formulario.')
        return dict(name=text(p.get('name',''),45,True),description=text(p.get('description',''),500),channel=cid,panel_channel=channel(g,a,p.get('panel_channel',''),optional=True),questions=[text(q,45,True) for q in qs])
    if k=='custom':
        n=text(p.get('name',''),32,True).lower()
        if not re.fullmatch(r'[a-z0-9_-]+',n):raise ValueError('Nombre: letras, números, guiones.')
        action=choice(p.get('action','reply'),ACTIONS)
        def filter_channel(x):
            import discord
            c=g.get_channel(identifier(x))
            if not isinstance(c,discord.TextChannel) or not c.permissions_for(a).view_channel:raise ValueError('Canal de filtro inválido o sin acceso.')
            return str(c.id)
        def filter_role(x):
            r=g.get_role(identifier(x))
            if not r or r.is_default():raise ValueError('Rol inválido.')
            return str(r.id)
        destination=channel(g,a,p.get('destination',''),optional=True) if action=='announcement' else ''
        if action in MOD_ACTIONS:
            from nexus_moderation import check_actor
            check_actor(g,a,action)
        return dict(name=n,enabled=flag(p.get('enabled',True)),action=action,body=text(p.get('body',''),1800,action in ('reply','announcement')),title=text(p.get('title',''),256),image=https(p.get('image','')),destination=destination,minutes=integer(p.get('minutes',10),1,40320),reason=text(p.get('reason',''),350),guild_cooldown=integer(p.get('guild_cooldown',0),0,86400),user_cooldown=integer(p.get('user_cooldown',0),0,86400),min_args=integer(p.get('min_args',0),0,10),channels=list_ids(p.get('channels',[]),filter_channel),ignored_channels=list_ids(p.get('ignored_channels',[]),filter_channel),roles=list_ids(p.get('roles',[]),filter_role),ignored_roles=list_ids(p.get('ignored_roles',[]),filter_role))
    if k=='voice':return dict(trigger=channel(g,a,p.get('trigger'),'voice'),category=channel(g,a,p.get('category',''),'category',True),name=text(p.get('name','Canal de {username}'),80,True),limit=integer(p.get('limit',0),0,99))
    if k=='stats':return dict(channel=channel(g,a,p.get('channel'),'voice',True),metric=choice(p.get('metric'),('members','humans','bots','channels','roles')),name=text(p.get('name','Miembros: {count}'),80,True))
    if k=='autoroles':return dict(role=autorole(g,a,p.get('role')),target=choice(p.get('target'),('humans','bots','all')),remove=flag(p.get('remove',False)),on_join=flag(p.get('on_join',True)),keep=flag(p.get('keep',False)),delay=integer(p.get('delay',0),0,3600))
    if k=='nicknames':return dict(remove_hours=integer(p.get('remove_hours',0),0,8760),remove_at=nickname_expiry(p.get('remove_at',''),p.get('remove_zone','America/Bogota'))[0],remove_zone=zone(p.get('remove_zone','America/Bogota')),name=text(p.get('name','{username}'),32,True),target=choice(p.get('target'),('humans','bots','all')),on_join=flag(p.get('on_join',True)),keep=flag(p.get('keep',False)),enforce=flag(p.get('enforce',False)),roles=list_ids(p.get('roles',[]),lambda x:str(g.get_role(identifier(x)).id) if g.get_role(identifier(x)) else (_ for _ in ()).throw(ValueError('Rol inválido'))))
    raise ValueError('Módulo inválido.')

def xp_channel(g,a,x):
    import discord
    c=g.get_channel(identifier(x))
    if not isinstance(c,(discord.TextChannel,discord.VoiceChannel)) or not c.permissions_for(a).view_channel:raise ValueError('Canal de XP inválido.')
    return str(c.id)

def xp_filters(g,a,values,previous=(),label='Canales de XP'):
    # Keep existing unavailable IDs in their original list. Removing them
    # automatically could silently widen an allowlist or lose an exclusion.
    existing={str(x) for x in previous} if isinstance(previous,list) else set()
    def validate(x):
        cid=str(identifier(x))
        if cid in existing:
            return cid
        try:
            return xp_channel(g,a,cid)
        except ValueError:
            raise ValueError(f'{label}: canal {cid} inválido o sin acceso.') from None
    return list_ids(values,validate)

def settings(g,a,k,p,r,previous=None):
    if not isinstance(p,dict):raise ValueError('Configuración inválida.')
    if k=='custom_prefix':return validate_prefix(p)
    if k=='levels':
        previous=previous if isinstance(previous,dict) else {}
        mode=choice(p.get('message_mode','embed'),('embed','text'))
        gif_enabled=p.get('rank_gif_enabled', previous.get('rank_gif_enabled', False))
        if type(gif_enabled) is not bool: raise ValueError('La opción GIF experimental debe ser booleana.')
        gif_url=p.get('rank_gif_url', previous.get('rank_gif_url',''))
        if not isinstance(gif_url,str) or len(gif_url)>500: raise ValueError('URL GIF inválida.')
        gif_url=gif_url.strip()
        if gif_url:
            from urllib.parse import urlsplit
            u=urlsplit(gif_url)
            if u.scheme!='https' or not u.hostname or u.username or u.password or not gif_url.lower().split('?',1)[0].endswith('.gif'): raise ValueError('Usa una URL HTTPS directa terminada en .gif.')
        upload=p.get('rank_upload',previous.get('rank_upload',''))
        if gif_enabled and not gif_url and not upload: raise ValueError('Sube un GIF o añade una URL GIF para activar el modo experimental.')
        if gif_enabled and r<4: raise PermissionError('El GIF experimental de niveles requiere Nexus Eternity (nivel 4), vinculado al servidor.')
        rate=p.get('rate',1)
        if rate not in (.25,.5,.75,1,1.5,2,2.5,3):raise ValueError('Tasa inválida.')
        if r<3 and (rate!=1 or str(p.get('color','#D4AF37')).upper()!='#D4AF37'):raise PermissionError('Ascendant o Eternity.')
        rewards=p.get('rewards',[])
        if not isinstance(rewards,list) or len(rewards)>10 or any(not isinstance(x,dict) for x in rewards):raise ValueError('Máximo 10 recompensas.')
        upload=p.get('rank_upload',previous.get('rank_upload',''))
        if upload:
            if r<3:raise PermissionError('Ascendant o Eternity.')
            from nexus_premium_features import image_bytes
            import io
            from PIL import Image
            try:
                raw_upload=image_bytes(upload)
                with Image.open(io.BytesIO(raw_upload)) as im:
                    if im.width*im.height>4_000_000 or getattr(im,'n_frames',1)>180:raise ValueError()
                    im.verify()
                if gif_enabled and not gif_url and not raw_upload.startswith(b'GIF'):raise ValueError()
            except Exception:raise ValueError('Banner inválido, demasiado grande o se necesita un GIF animado') from None
        return dict(message_mode=mode,rank_upload=upload,rank_gif_enabled=gif_enabled,rank_gif_url=gif_url,enabled=flag(p.get('enabled',False)),rate=rate,color=color(p.get('color','#D4AF37')),channel=channel(g,a,p.get('channel',''),optional=True,require_embed=mode=='embed'),voice=flag(p.get('voice',False)),reset=flag(p.get('reset',False)),rank_image=https(p.get('rank_image','')) if r>=3 else '',allow_channels=xp_filters(g,a,p.get('allow_channels',[]),previous.get('allow_channels',[]),'Canales con XP'),ignore_channels=xp_filters(g,a,p.get('ignore_channels',[]),previous.get('ignore_channels',[]),'Canales sin XP'),ignore_roles=list_ids(p.get('ignore_roles',[]),lambda x:str(g.get_role(identifier(x)).id) if g.get_role(identifier(x)) else (_ for _ in ()).throw(ValueError('Rol inválido'))),rewards=[dict(level=integer(x.get('level'),1,1000),role=role(g,a,x.get('role'))) for x in rewards],accumulate=flag(p.get('accumulate',True)))
    if k=='birthdays':return dict(enabled=flag(p.get('enabled',False)),channel=channel(g,a,p.get('channel',''),optional=not p.get('enabled')),role=role(g,a,p.get('role',''),True),hour=integer(p.get('hour',8),0,23),zone=zone(p.get('zone','America/Bogota')))
    if k=='automod':
        from nexus_audit_logs import staff_channel
        cid=channel(g,a,p.get('log',''),optional=True)
        if cid and not staff_channel(g,g.get_channel(int(cid)),a):raise PermissionError('Selecciona un canal privado de auditoría.')
        words=p.get('words',[])
        if not isinstance(words,list) or len(words)>100:raise ValueError('Máximo 100 palabras.')
        return dict(enabled=flag(p.get('enabled',False)),words=[text(w,80,True).casefold() for w in words],caps=flag(p.get('caps',False)),log=cid,**{key:flag(p.get(key,False)) for key in ('mentions','duplicate','burst','emoji','zalgo','lines','stickers','polls','attachments','url_burst','spoiler_spam','long_message','char_repeat')})
    raise ValueError('Módulo inválido.')

async def publish(g,a,item):
    import discord
    cid=channel(g,a,item['channel']);c=g.get_channel(int(cid));e=discord.Embed(title=item['title'] or None,description=item['description'] or None,color=int(item['color'][1:],16))
    if item['author']:e.set_author(name=item['author'])
    if item['footer']:e.set_footer(text=item['footer'])
    if item['image']:e.set_image(url=item['image'])
    if item['thumbnail']:e.set_thumbnail(url=item['thumbnail'])
    for f in item['fields']:e.add_field(name=f['name'],value=f['value'],inline=False)
    v=discord.ui.View() if item['buttons'] else None
    if v:
        for b in item['buttons']:v.add_item(discord.ui.Button(label=b['label'],url=b['url']))
    msg=await c.send(content=item['content'] or None,embed=e if any([item['title'],item['description'],item['fields'],item['image'],item['author'],item['footer'],item['thumbnail']]) else None,view=v,allowed_mentions=discord.AllowedMentions.none())
    return {'url':msg.jump_url}

async def manage(bot,g,a,p,commands):
    import discord
    from nexus_privacy import staff_allowed
    if not staff_allowed(a,g):raise PermissionError()
    if not isinstance(p,dict):raise ValueError('Solicitud inválida.')
    op=p.get('action');k=p.get('module');paths={c['name'] for c in commands if not c.get('owner_only') and not c.get('premium_admin') and not protect(c['name'])}
    def snapshot():
        conf=state(bot,g);levels=conf['levels'];raw=levels.pop('rank_upload','');levels['has_rank_upload']=bool(raw);levels['rank_preview']=raw if rank(bot,g)>=3 else '';return {'config':conf,'limits':{k:quota(bot,g,k) for k in LIMITS},'rank':rank(bot,g),'commands':sorted(paths),'channels':[{'id':str(c.id),'name':c.name,'type':'text' if isinstance(c,discord.TextChannel) else 'voice' if isinstance(c,discord.VoiceChannel) else 'category'} for c in g.channels if isinstance(c,(discord.TextChannel,discord.VoiceChannel,discord.CategoryChannel)) and c.permissions_for(a).view_channel], 'roles':[{'id':str(r.id),'name':r.name} for r in g.roles if not r.is_default() and not r.managed], 'profile':{'nick':g.me.display_name if g.me else 'NexusGuard','avatar':str(g.me.display_avatar.url) if g.me else '', 'banner':str(g.me.display_banner.url) if g.me and getattr(g.me,'display_banner',None) else ''}}
    if op=='list':return snapshot()
    if op=='history':
        data=read_json('logs/audit_'+str(g.id)+'.json',[]);return {'rows':list(reversed(data[-100:])) if isinstance(data,list) else [],'cases':list(reversed(runtime(g.id).get('cases',[])[-100:]))}
    async with bot.v14_lock:
        s=deepcopy(cfg(bot,g))
        if op=='toggle':
            path=p.get('path')
            if path not in paths:raise PermissionError('Comando protegido o inexistente.')
            d=set(s.get('disabled',[]));d.discard(path) if flag(p.get('enabled')) else d.add(path);s['disabled']=sorted(d)
        elif op=='settings':
            value=p.get('value',{})
            if k=='levels' and rank(bot,g)>=3 and 'rank_upload' not in value:value={**value,'rank_upload':s.get('levels',{}).get('rank_upload','')}
            s[k]=settings(g,a,k,value,rank(bot,g),previous=s.get(k))
        elif op in ('put','delete','publish'):
            if k not in LIMITS:raise ValueError('Módulo inválido.')
            rows=s.setdefault(k,[]);id=p.get('id');old=next((x for x in rows if x['id']==id),None)
            if op=='delete':
                if not old:raise ValueError('Elemento no encontrado.')
                rows.remove(old)
            elif op=='publish':
                if k not in ('messages','forms') or not old or rows.index(old)>=quota(bot,g,k):raise PermissionError('Elemento no disponible.')
                try:result=await (publish(g,a,old) if k=='messages' else publish_form(g,a,old))
                except discord.HTTPException as e:raise ValueError(f'Discord rechazó la publicación (HTTP {e.status}). Revisa permisos y tamaño.') from None
                return result
            else:
                if id and not old:raise ValueError('Elemento no encontrado.')
                if (not old and len(rows)>=quota(bot,g,k)) or (old and rows.index(old)>=quota(bot,g,k)):raise PermissionError('Cuota agotada o plan no disponible.')
                v=validate_item(g,a,k,p.get('value',{}));v['id']=id or uuid.uuid4().hex
                if k=='stats' and not v['channel'] and old and old.get('channel') and g.get_channel(int(old['channel'])):
                    v['channel']=old['channel']
                if k=='stats' and not v['channel']:
                    if not g.me.guild_permissions.manage_channels or not a.guild_permissions.manage_channels:raise PermissionError('Se requiere Gestionar canales.')
                    label=stat_name(g,v)
                    # Dedicated read-only voice channel; no member permission escalations.
                    c=await g.create_voice_channel(label,overwrites={g.default_role:discord.PermissionOverwrite(connect=False)},reason='Nexus estadísticas')
                    v['channel']=str(c.id)
                if k=='stats':
                    c=g.get_channel(int(v['channel']))
                    if c and c.name!=stat_name(g,v):
                        try:await c.edit(name=stat_name(g,v),reason='Nexus estadísticas')
                        except discord.HTTPException:raise ValueError('Discord no permite cambiar el nombre del canal. Revisa permisos o límite de frecuencia.') from None
                if k in ('custom','voice','stats') and any(x['id']!=v['id'] and x.get({'custom':'name','voice':'trigger','stats':'channel'}[k])==v.get({'custom':'name','voice':'trigger','stats':'channel'}[k]) for x in rows):raise ValueError('Ya existe una regla equivalente.')
                if old:rows[rows.index(old)]=v
                else:rows.append(v)
        else:raise ValueError('Acción inválida.')
        persist_cfg(bot,g,s)
        result=snapshot()
        if op=='put':result['saved_id']=v['id']
        return result

async def open_form(bot,i,r):
    import discord
    class Form(discord.ui.Modal):
        def __init__(self):
            super().__init__(title=r['name'],timeout=300)
            for q in r['questions']:self.add_item(discord.ui.TextInput(label=q,max_length=500,style=discord.TextStyle.paragraph))
        async def on_submit(self,j):
            current=next((x for x in records(bot,j.guild,'forms') if x==r),None)
            if not current or j.user.id!=i.user.id or j.guild_id!=i.guild_id or disabled(bot,j.guild,'comunidad formulario'):return await j.response.send_message('Formulario cambiado o no disponible.',ephemeral=True)
            c=j.guild.get_channel(int(r['channel']))
            from nexus_audit_logs import staff_channel
            if not staff_channel(j.guild,c):return await j.response.send_message('El canal de respuestas debe ser privado para staff.',ephemeral=True)
            await j.response.defer(ephemeral=True);e=discord.Embed(title=r['name'],description=f'Autor: {j.user.id}',color=0xD4AF37)
            for item in self.children:e.add_field(name=item.label,value=item.value,inline=False)
            try:await c.send(embed=e,allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:return await j.followup.send('No se pudo enviar la respuesta; avisa al staff.',ephemeral=True)
            await j.followup.send('Respuesta enviada.',ephemeral=True)
    await i.response.send_modal(Form())

async def publish_form(g,a,item):
    import discord
    cid=channel(g,a,item.get('panel_channel',''));c=g.get_channel(int(cid))
    e=discord.Embed(title=item['name'],description=item['description'] or 'Pulsa el botón para responder el formulario.',color=0xD4AF37)
    e.set_footer(text='NexusGuard · Formulario privado');e.set_image(url='https://www.nexusforms.lat/studio/banner/v14_forms')
    view=discord.ui.View(timeout=None);view.add_item(discord.ui.Button(label='Responder formulario',custom_id='ng142:form:'+item['id'],style=discord.ButtonStyle.primary))
    msg=await c.send(embed=e,view=view,allowed_mentions=discord.AllowedMentions.none());return {'url':msg.jump_url}

async def notice(dest,title,body,kind='community',*,event_path=None,bot=None):
    import discord
    from nexus_ui import banner
    e=discord.Embed(title=title,description=body,color=0xD4AF37);e.set_author(name='NEXUSGUARD / COMMUNITY STUDIO');e.set_footer(text='Nexus Studios © · V14');opts=banner(e,kind)
    if event_path:
        from nexus_event_studio import apply
        apply(e,getattr(dest,'guild',None),event_path,bot=bot)
    try:return await dest.send(embed=e,allowed_mentions=discord.AllowedMentions.none(),**opts)
    finally:
        if 'file' in opts:opts['file'].close()

async def moderate(bot,m):
    import discord
    g=m.guild;s=cfg(bot,g).get('automod',{});a=m.author
    from nexus_control_center import exempt
    if not s.get('enabled') or a.bot or a.id==g.owner_id or a.guild_permissions.administrator or exempt(a,bot.v12_get_cfg(g.id)):return False
    from nexus_v142_security import rule_match
    reason=rule_match(m,s)
    if not reason:return False
    try:await m.delete()
    except discord.HTTPException:return False
    record_case(g.id,'automod',a.id,bot.user.id,reason)
    c=g.get_channel(int(s['log'])) if s.get('log') else None
    from nexus_audit_logs import staff_channel
    if c and staff_channel(g,c):
        try:await notice(c,'Mensaje bloqueado',f'Usuario: {a.id} · Canal: {m.channel.id} · Regla: {reason}','security',event_path='evento automod',bot=bot)
        except discord.HTTPException:pass
    return True

def record_case(gid,action,target,actor,reason):
    row=runtime(gid);cases=row.setdefault('cases',[]);seq=int(row.get('case_seq',0))+1;row['case_seq']=seq;cases.append(dict(id=seq,action=action,target=str(target),actor=str(actor),reason=str(reason)[:350],at=datetime.now(timezone.utc).isoformat()));row['cases']=cases[-500:];save_runtime(gid,row)
def level_for(x):return math.isqrt(max(0,int(x))//100)
def xp_data(gid):return runtime(gid).get('xp',{})
def rank_position(guild,data,member_id,xp):
    # Match /top: only members currently in this server, ties in stored order.
    rows=[(uid,v) for uid,v in data.items() if str(uid)==str(member_id) or guild.get_member(int(uid)) is not None]
    if not any(str(uid)==str(member_id) for uid,_ in rows):rows.append((member_id,{'xp':xp}))
    rows.sort(key=lambda pair:pair[1]['xp'],reverse=True)
    return next(i for i,(uid,_) in enumerate(rows,1) if str(uid)==str(member_id))
async def xp_gain(bot,member,channel_id=None,voice=False):
    import discord
    g=member.guild;s=cfg(bot,g).get('levels',{});uid=str(member.id)
    if not s.get('enabled') or member.bot or (s.get('allow_channels') and str(channel_id) not in s['allow_channels']) or str(channel_id) in s.get('ignore_channels',[]) or any(str(r.id) in s.get('ignore_roles',[]) for r in member.roles) or (voice and not s.get('voice')):return
    row=runtime(g.id);data=row.setdefault('xp',{});x=data.setdefault(uid,{'xp':0,'last':0,'last_voice':0});now=time.time();key='last_voice' if voice else 'last'
    if now-x.get(key,0)<(55 if voice else 60):return
    old=level_for(x['xp']);x['xp']+=max(1,round((5 if voice else 15)*(s.get('rate',1) if rank(bot,g)>=3 else 1)));x[key]=now;new=level_for(x['xp']);save_runtime(g.id,row)
    if new<=old:return
    await apply_level_rewards(member,s,new)
    c=g.get_channel(int(s['channel'])) if s.get('channel') else g.get_channel(channel_id) if channel_id else None
    if not isinstance(c,discord.TextChannel):c=g.system_channel
    if c:
        try:await announce_level(bot,c,member,old,new,x['xp'])
        except discord.HTTPException as exc:LOG.warning('Level announcement guild=%s HTTP=%s',g.id,exc.status)
    else:LOG.warning('Level announcement guild=%s: no text channel',g.id)

async def apply_level_rewards(member,s,new,reconcile=False):
    import discord
    from nexus_premium_features import safe_role
    g=member.guild;rewards=sorted(s.get('rewards',[]),key=lambda r:r['level']);earned=[r for r in rewards if r['level']<=new];wanted=earned if s.get('accumulate',True) else earned[-1:]
    wanted_ids={r['role'] for r in wanted}
    for r in rewards:
        role_obj=g.get_role(int(r['role']))
        if safe_role(g,role_obj):
            try:
                if r['role'] in wanted_ids and role_obj not in member.roles:await member.add_roles(role_obj,reason='Nexus XP')
                elif r['role'] not in wanted_ids and role_obj in member.roles and (reconcile or (not s.get('accumulate',True) and r in earned)):await member.remove_roles(role_obj,reason='Nexus XP reward sync')
            except discord.HTTPException:pass

async def set_level(bot,actor,member,level):
    g=member.guild
    if actor.id!=g.owner_id:raise PermissionError('Solo el propietario del servidor puede establecer niveles.')
    if member.bot:raise ValueError('No se pueden asignar niveles a bots.')
    level=integer(level,0,1000);s=cfg(bot,g).get('levels',{})
    if not s.get('enabled'):raise ValueError('Activa Niveles y XP desde el dashboard primero.')
    row=runtime(g.id);data=row.setdefault('xp',{});x=data.setdefault(str(member.id),{'xp':0,'last':0,'last_voice':0});old=level_for(x['xp']);x['xp']=level*level*100;save_runtime(g.id,row)
    await apply_level_rewards(member,s,level,reconcile=True)
    return old,x['xp']

def level_embed(member,xp,lv,pos=None,old=None,lower=None,upper=None,color_value=0xD4AF37):
    import discord
    from nexus_rank_card import progress_values
    lower=lv*lv*100 if lower is None else lower;upper=(lv+1)*(lv+1)*100 if upper is None else upper
    progress,span,pct=progress_values(xp,lower,upper);filled=int(pct*16)
    title='✦ ¡Subiste de nivel!' if old is not None else '✦ Perfil de nivel'
    e=discord.Embed(title=title,description=(f'**{discord.utils.escape_markdown(member.display_name)}** · Nivel **{old} → {lv}**' if old is not None else f'**{discord.utils.escape_markdown(member.display_name)}** · Trayectoria de experiencia'),color=color_value,timestamp=discord.utils.utcnow())
    e.set_author(name='NEXUSGUARD / EXPERIENCE SYSTEM')
    e.add_field(name='NIVEL',value=f'**{lv}**');e.add_field(name='RANK',value=f'**#{pos}**' if pos is not None else '—');e.add_field(name='XP TOTAL',value=f'**{xp:,}**')
    e.add_field(name='Progreso al siguiente nivel',value=f'`{"█"*filled}{"░"*(16-filled)}` **{pct:.1%}**\n{progress:,} / {span:,} XP · Faltan **{max(0,upper-xp):,} XP**',inline=False)
    e.set_footer(text='Nexus Studios © · Sigue participando en la comunidad')
    return e

async def announce_level(bot,dest,member,old,new,xp):
    s=cfg(bot,member.guild).get('levels',{});data=xp_data(member.guild.id);pos=rank_position(member.guild,data,member.id,xp)
    await send_rank_card(bot,dest,member,xp,new,pos,old=old,settings=s)

def rank_color(bot,g,s,premium_rank=None):
    try:return int((s.get('color','#D4AF37') if (rank(bot,g) if premium_rank is None else premium_rank)>=3 else '#D4AF37')[1:],16)
    except Exception:return 0xD4AF37

async def rank_card(bot,ctx,member):
    s=cfg(bot,member.guild).get('levels',{});data=await asyncio.to_thread(xp_data,member.guild.id);xp=max(0,int(data.get(str(member.id),{}).get('xp',0)));lv=level_for(xp);pos=rank_position(member.guild,data,member.id,xp)
    await send_rank_card(bot,ctx,member,xp,lv,pos,settings=s)

async def send_rank_card(bot,dest,member,xp,lv,pos=None,old=None,lower=None,upper=None,settings=None,reward=None):
    import discord,io
    from nexus_rank_card import render_card,avatar_bytes,background_bytes,progress_values,member_badge
    s=settings or {};g=member.guild
    lower=lv*lv*100 if lower is None else lower;upper=(lv+1)*(lv+1)*100 if upper is None else upper
    try: premium_rank=await asyncio.wait_for(asyncio.to_thread(rank,bot,g),timeout=3)
    except Exception: premium_rank=0;LOG.warning('Rank premium lookup failed guild=%s',g.id)
    accent=rank_color(bot,g,s,premium_rank)
    e=level_embed(member,xp,lv,pos,old,lower,upper,accent)
    if reward is not None:e.add_field(name='Recompensa',value=f'+{reward:,} monedas',inline=False)
    progress,span,pct=progress_values(xp,lower,upper)
    plain=f'**{e.title}** · {e.description}\nNivel {lv} · Rank {f"#{pos}" if pos is not None else "—"} · {xp:,} XP total\n{progress:,} / {span:,} XP · {pct:.1%}'
    if reward is not None:plain+=f'\n+{reward:,} monedas'
    mode=s.get('message_mode','embed');mentions=discord.AllowedMentions(everyone=False,roles=False,users=[member] if old is not None else False,replied_user=False)
    mention_content=member.mention if old is not None else None
    if mention_content:plain=mention_content+' · '+plain
    gif_raw=None
    if s.get('rank_gif_enabled'):
        upload=s.get('rank_upload')
        if upload:
            try:
                from nexus_premium_features import image_bytes
                candidate=image_bytes(upload)
                if candidate.startswith(b'GIF'):gif_raw=candidate
            except (ValueError,TypeError):pass
        if gif_raw is None and s.get('rank_gif_url'):
            gif_raw=await background_bytes(s['rank_gif_url'])
            if gif_raw and not gif_raw.startswith(b'GIF'):gif_raw=None
    background=None
    if premium_rank>=3 and s.get('rank_upload'):
        from nexus_premium_features import image_bytes
        try:background=image_bytes(s['rank_upload'])
        except (ValueError,TypeError):LOG.warning('Invalid rank background guild=%s',g.id)
    if background is None and premium_rank>=3 and s.get('rank_image'):
        avatar,background=await asyncio.gather(avatar_bytes(member),background_bytes(s['rank_image']))
    else:avatar=await avatar_bytes(member)
    if gif_raw and premium_rank>=4:
        try:
            animated=await asyncio.wait_for(asyncio.to_thread(__import__('nexus_rank_card').render_animated_rank_card,member.display_name,g.name,xp,lv,lower,upper,pos,old,accent,avatar,gif_raw,member_badge(member),member.joined_at.strftime('%d/%m/%Y') if getattr(member,'joined_at',None) else None),timeout=15)
        except Exception:LOG.warning('Animated rank rendering failed guild=%s',g.id);animated=None
        if animated:
            filename='nexus-rank.gif';file=discord.File(io.BytesIO(animated),filename=filename)
            if mode=='embed':
                e.set_image(url='attachment://'+filename);await dest.send(content=mention_content,embed=e,file=file,allowed_mentions=mentions)
            else:await dest.send(content=plain,file=file,allowed_mentions=mentions)
            return
    if old is not None and mode=='embed':
        from nexus_event_studio import decorate
        decorate(e,bot,g,'evento niveles')
    try:
        raw=await asyncio.wait_for(asyncio.to_thread(render_card,member.display_name,g.name,xp,lv,lower,upper,pos,old,accent,avatar,background,member_badge(member),member.joined_at.strftime("%d/%m/%Y") if getattr(member,"joined_at",None) else None),timeout=10)
    except Exception as exc:
        LOG.warning('Rank rendering failed guild=%s: %s',g.id,type(exc).__name__);raw=None
    # On missing embed permission preserve the image in text mode. On missing attachment permission preserve XP information.
    if raw:
        for use_embed in ([True,False] if mode=='embed' else [False]):
            attachment=discord.File(io.BytesIO(raw),filename='nexus-rank.png')
            try:
                if use_embed:
                    e.set_image(url='attachment://nexus-rank.png')
                    from nexus_embed_studio import event_style
                    try:event_style(e,bot,g,'evento niveles')
                    except Exception:LOG.exception('Rank style failed guild=%s',g.id)
                    await dest.send(content=mention_content,embed=e,file=attachment,allowed_mentions=mentions)
                else:await dest.send(content=plain,file=attachment,allowed_mentions=mentions)
                return
            except discord.HTTPException as exc:
                if exc.status not in (400,403,413):raise
            finally:attachment.close()
    if mode=='embed' and getattr(member,'display_avatar',None):
        e.remove_image()
        e.set_thumbnail(url=member.display_avatar.url)
        try:
            await dest.send(content=mention_content,embed=e,allowed_mentions=mentions);return
        except discord.HTTPException as exc:
            if exc.status not in (400,403,413):raise
    await dest.send(content=plain,allowed_mentions=mentions)

def nickname_expiry(value, zone_name='America/Bogota'):
    tz=ZoneInfo(zone(zone_name))
    if not value:return '',None
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}',value):raise ValueError('Fecha de retiro inválida.')
    local=datetime.strptime(value,'%Y-%m-%dT%H:%M').replace(tzinfo=tz)
    if local.timestamp()<0:raise ValueError('Fecha de retiro inválida.')
    if datetime.fromtimestamp(local.timestamp(),tz).replace(tzinfo=None)!=local.replace(tzinfo=None):raise ValueError('La hora no existe en esta zona horaria.')
    return value,local.timestamp()


def nickname_deadline(rule, assigned_at=None):
    fixed=nickname_expiry(rule.get('remove_at',''),rule.get('remove_zone','America/Bogota'))[1]
    hours=rule.get('remove_hours',0)
    relative=assigned_at+hours*3600 if assigned_at is not None and type(hours) is int and hours>0 else None
    deadlines=[d for d in (fixed,relative) if d is not None]
    return min(deadlines) if deadlines else None


def managed_nickname_deadline(rule, entry):
    if rule is None:return entry.get('deadline')
    return nickname_deadline(rule,entry.get('assigned_at'))



def save_nickname_entry(gid,uid,entry):
    row=runtime(gid);managed=row.setdefault('managed_nicknames',{})
    if entry is None:managed.pop(str(uid),None)
    else:managed[str(uid)]=entry
    save_runtime(gid,row)


async def expire_nicknames(bot,g):
    import discord
    # Only undo names we actually set, never unrelated/manual nicknames.
    rows=runtime(g.id).get('managed_nicknames',{})
    rules={r['id']:r for r in records(bot,g,'nicknames')}
    processed=0
    for uid,entry in list(rows.items()):
        if entry.get('expired') and entry.get('removed'):continue
        rule=rules.get(entry.get('rule'))
        deadline=managed_nickname_deadline(rule,entry)
        if not entry.get('expired') and (deadline is None or deadline>time.time()):continue
        if processed>=20:break
        processed+=1
        # Preserve the relative expiry for this membership, so enforcement or
        # role updates cannot grant the temporary name again after it expires.
        relative=bool(entry.get('expired') or (rule and rule.get('remove_hours',0)) or entry.get('relative'))
        def finish():
            if relative:save_nickname_entry(g.id,uid,{**entry,'expired':True,'removed':True})
            else:save_nickname_entry(g.id,uid,None)
        m=g.get_member(int(uid))
        if m is None:
            try:m=await g.fetch_member(int(uid))
            except discord.NotFound:save_nickname_entry(g.id,uid,None);continue
            except discord.HTTPException:continue
        if m.nick!=entry.get('nick') or m.id==g.owner_id or m.id==getattr(g.me,'id',None):
            finish();continue
        if not g.me or not g.me.guild_permissions.manage_nicknames or m.top_role>=g.me.top_role:continue
        if relative:save_nickname_entry(g.id,uid,{**entry,'expired':True,'removed':False})
        try:await m.edit(nick=None,reason='NexusGuard · fin del apodo programado')
        except discord.HTTPException:continue
        finish()


def target_matches(member,kind):return kind=='all' or (kind=='bots' and member.bot) or (kind=='humans' and not member.bot)
async def member_join(bot,m):
    import discord
    from nexus_premium_features import safe_role
    for r in records(bot,m.guild,'autoroles'):
        obj=m.guild.get_role(int(r['role']))
        if (r.get('on_join',True) or (r.get('keep') and r['role'] in runtime(m.guild.id).get('return_members',{}).get(str(m.id),{}).get('roles',[]))) and target_matches(m,r['target']) and autorole_safe(m.guild,obj):
            if r.get('delay',0):
                asyncio.create_task(delayed_role(bot,m,r));continue
            try:await m.add_roles(obj,reason='Nexus autorole')
            except discord.HTTPException:pass
    await apply_nickname(bot,m,joining=True)

async def apply_nickname(bot,m,joining=False,previous=None):
    import discord
    if m.id==getattr(m.guild.me,'id',None):return
    for r in records(bot,m.guild,'nicknames'):
        deadline=nickname_deadline(r)
        if deadline is not None and deadline<=time.time():continue
        if ((joining and (r.get('on_join',True) or (r.get('keep') and runtime(m.guild.id).get('return_members',{}).get(str(m.id),{}).get('nick')))) or (not joining and (r.get('enforce') or (previous is not None and r.get('roles') and not any(str(x.id) in r['roles'] for x in previous.roles))))) and target_matches(m,r['target']) and (not r.get('roles') or any(str(x.id) in r['roles'] for x in m.roles)) and m.id!=m.guild.owner_id and m.guild.me and m.top_role<m.guild.me.top_role:
            entry=runtime(m.guild.id).get('managed_nicknames',{}).get(str(m.id),{})
            same_rule=entry.get('rule')==r['id']
            if same_rule:
                deadline=managed_nickname_deadline(r,entry)
                if entry.get('expired') or (deadline is not None and deadline<=time.time()):break
            try:
                old=runtime(m.guild.id).get('return_members',{}).get(str(m.id),{}).get('nick') if r.get('keep') and joining else None
                desired=(old or r['name'].replace('{username}',m.name))[:32]
                if m.nick!=desired and m.guild.me.guild_permissions.manage_nicknames:
                    # Re-enforcement must not restart the original countdown.
                    assigned_at=entry.get('assigned_at') if same_rule else None
                    if assigned_at is None:assigned_at=time.time()
                    deadline=nickname_deadline(r,assigned_at)
                    await m.edit(nick=desired,reason='Nexus auto nickname')
                    save_nickname_entry(m.guild.id,m.id,{'rule':r['id'],'nick':desired,'deadline':deadline,'assigned_at':assigned_at,'relative':bool(r.get('remove_hours',0))})
            except discord.HTTPException:pass
            break
async def delayed_role(bot,m,rule):
    import discord
    from nexus_premium_features import safe_role
    await asyncio.sleep(rule['delay'])
    current=m.guild.get_member(m.id)
    if current is None or current.joined_at!=m.joined_at or rule not in records(bot,m.guild,'autoroles'):return
    obj=m.guild.get_role(int(rule['role']))
    if target_matches(current,rule['target']) and autorole_safe(m.guild,obj):
        try:await current.add_roles(obj,reason='Nexus autorole delayed')
        except discord.HTTPException:pass

async def member_update(bot,b,a):
    import discord
    from nexus_premium_features import safe_role
    if b.nick!=a.nick or b.roles!=a.roles:await apply_nickname(bot,a,previous=b)
    added={r.id for r in a.roles}-{r.id for r in b.roles}
    if not added:return
    configured={int(r['role']) for r in records(bot,a.guild,'autoroles')}
    if not (added-configured):return
    for r in records(bot,a.guild,'autoroles'):
        obj=a.guild.get_role(int(r['role']))
        if r['remove'] and target_matches(a,r['target']) and obj in a.roles and autorole_safe(a.guild,obj):
            try:await a.remove_roles(obj,reason='Nexus autorole replacement')
            except discord.HTTPException:pass
async def voice_change(bot,m,b,a):
    import discord
    if m.bot or not m.guild.me:return
    g=m.guild
    async with bot.v14_voice_lock:
        row=runtime(g.id);temps=row.setdefault('temp_voice',{})
        if b.channel and str(b.channel.id) in temps and not b.channel.members:
            try:await b.channel.delete(reason='Nexus temporary voice empty')
            except discord.HTTPException:pass
            else:fresh=runtime(g.id);fresh.get('temp_voice',{}).pop(str(b.channel.id),None);save_runtime(g.id,fresh)
        if not a.channel or a.channel==b.channel:return
        rule=next((r for r in records(bot,g,'voice') if r['trigger']==str(a.channel.id)),None)
        if not rule or not g.me.guild_permissions.manage_channels or not g.me.guild_permissions.move_members:return
        if len(temps)>=30:return
        cat=g.get_channel(int(rule['category'])) if rule['category'] else a.channel.category
        if cat and not isinstance(cat,discord.CategoryChannel):return
        try:
            if not cat:
                cat=next((x for x in g.categories if x.name=='Nexus · Voz temporal'),None)
                if not cat:cat=await g.create_category('Nexus · Voz temporal',overwrites=a.channel.overwrites,reason='Nexus temporary voice')
            c=await g.create_voice_channel(rule['name'].replace('{username}',m.display_name)[:100],category=cat,user_limit=rule['limit'],overwrites=a.channel.overwrites,reason='Nexus temporary voice');row=runtime(g.id);row.setdefault('temp_voice',{})[str(c.id)]=str(m.id);save_runtime(g.id,row)
            if m.voice and m.voice.channel==a.channel:await m.move_to(c,reason='Nexus temporary voice')
        except discord.HTTPException:pass

def valid_birthday(raw):
    try:return datetime.strptime('2000-'+text(raw,5,True),'%Y-%m-%d').strftime('%m-%d')
    except ValueError:raise ValueError('Fecha MM-DD inválida.') from None

def stat_name(g,r):
    counts={'members':g.member_count or len(g.members),'humans':sum(not m.bot for m in g.members),'bots':sum(m.bot for m in g.members),'channels':len(g.channels),'roles':len(g.roles)}
    return r['name'].replace('{count}',str(counts[r['metric']]))[:100]

async def sweep(bot):
    import discord
    from nexus_premium_features import safe_role
    active_stats=set()
    for g in bot.guilds:
        try:
            await expire_nicknames(bot,g)
            for r in records(bot,g,'stats'):
                key=(g.id,int(r['channel']));active_stats.add(key)
                c=g.get_channel(key[1])
                if not isinstance(c,discord.VoiceChannel) or not g.me or not _STAT_BACKOFF.allowed(key):continue
                name=stat_name(g,r)
                if c.name==name:continue
                if not c.permissions_for(g.me).manage_channels:
                    _STAT_BACKOFF.failure(key,403);continue
                try:
                    await c.edit(name=name,reason='Nexus statistics')
                    _STAT_BACKOFF.success(key)
                except discord.HTTPException as exc:
                    delay=_STAT_BACKOFF.failure(key,exc.status,getattr(exc,'response',None))
                    LOG.warning('Statistics paused guild=%s channel=%s HTTP=%s retry=%.0fs',g.id,c.id,exc.status,delay)
            for c in g.voice_channels:
                active=[m for m in c.members if not m.bot and m.voice and not m.voice.deaf and not m.voice.self_deaf and c!=g.afk_channel]
                if len(active)>1:
                    for m in active:await xp_gain(bot,m,c.id,True)
            async with bot.v14_voice_lock:
                row=runtime(g.id);temps=row.get('temp_voice',{});changed=False
                for cid in list(temps):
                    c=g.get_channel(int(cid))
                    if c is None or (isinstance(c,discord.VoiceChannel) and not c.members):
                        if c:
                            try:await c.delete(reason='Nexus temporary voice cleanup')
                            except discord.HTTPException:continue
                        temps.pop(cid);changed=True
                if changed:
                    fresh=runtime(g.id);fresh['temp_voice']=temps;save_runtime(g.id,fresh)
            s=cfg(bot,g).get('birthdays',{})
            if s.get('enabled'):
                now=datetime.now(ZoneInfo(s['zone']));day=now.date().isoformat();row=runtime(g.id);birth=row.get('birthdays',{});sent=row.setdefault('birthday_sent',{});assigned=row.setdefault('birthday_roles',{});c=g.get_channel(int(s['channel'])) if s.get('channel') else None
                for uid,record in list(assigned.items()):
                    if record['day']==day:continue
                    m=g.get_member(int(uid));obj=g.get_role(int(record['role']))
                    if m and obj in m.roles and safe_role(g,obj):await m.remove_roles(obj,reason='Birthday ended')
                    assigned.pop(uid,None);fresh=runtime(g.id);fresh.setdefault('birthday_roles',{}).pop(uid,None);save_runtime(g.id,fresh)
                if c and now.hour>=s['hour']:
                    for uid,date in birth.items():
                        if date!=now.strftime('%m-%d') or sent.get(uid)==day:continue
                        m=g.get_member(int(uid))
                        if not m:continue
                        await notice(c,'🎂 ¡Feliz cumpleaños!',f'Celebramos el cumpleaños de **{m.display_name}**.','community',event_path='notice_birthdays',bot=bot);sent[uid]=day;fresh=runtime(g.id);fresh.setdefault('birthday_sent',{})[uid]=day;save_runtime(g.id,fresh)
                        obj=g.get_role(int(s['role'])) if s.get('role') else None
                        if safe_role(g,obj) and obj not in m.roles:await m.add_roles(obj,reason='Nexus birthday');assigned[uid]={'role':str(obj.id),'day':day};fresh=runtime(g.id);fresh.setdefault('birthday_roles',{})[uid]=assigned[uid];save_runtime(g.id,fresh)
        except (discord.HTTPException,ValueError,OSError,KeyError):LOG.warning('V14 sweep guild=%s',g.id,exc_info=True)
    _STAT_BACKOFF.prune(active_stats)
    # Persisted reminders, delivery only by DM. No public fallback.
    data=read_json(PERSONAL,{})
    for uid,row in data.items():
        for r in list(row.get('reminders',[])):
            if r['at']>time.time() or r.get('failed'):continue
            try:u=bot.get_user(int(uid)) or await bot.fetch_user(int(uid));await notice(u,'⏰ Recordatorio',r['body'],'community',event_path='notice_reminders',bot=bot)
            except discord.HTTPException:
                fresh=personal(uid);next((x.update(failed=True) for x in fresh.get('reminders',[]) if x['id']==r['id']),None);save_personal(uid,fresh)
            else:
                fresh=personal(uid);fresh['reminders']=[x for x in fresh.get('reminders',[]) if x['id']!=r['id']];save_personal(uid,fresh)

async def personal_action(bot,uid,p):
    if not isinstance(p,dict):raise ValueError('Solicitud inválida.')
    op=p.get('action');row=personal(uid)
    if op in ('gift_request','gift_approve','gift_cancel'):
        from nexus_v14_extras import gift_action
        await gift_action(bot,uid,p);row=personal(uid)
    elif op in ('artist_add','artist_remove'):
        from nexus_v14_extras import artist_action
        await artist_action(bot,uid,p);row=personal(uid)
    elif op=='settings':
        row.update(lang=choice(p.get('lang'),LANGS),zone=zone(p.get('zone')),theme=choice(p.get('theme'),THEMES),accent=choice(p.get('accent'),ACCENTS));save_personal(uid,row)
    elif op=='disconnect':
        from nexus_v14_connections import PROVIDERS
        if p.get('platform') not in PROVIDERS:raise ValueError('Proveedor inválido.')
        row.get('connections',{}).pop(p['platform'],None);save_personal(uid,row)
    elif op=='privacy':
        row.update(reject_votes=flag(p.get('reject_votes',False)),hide_votes=flag(p.get('hide_votes',False)),blocked=list_ids(p.get('blocked',[]),lambda x:str(identifier(x)),100),afk_notify=flag(p.get('afk_notify',True)));save_personal(uid,row)
    elif op=='reminder_delete':
        row['reminders']=[r for r in row.get('reminders',[]) if r['id']!=p.get('id')];save_personal(uid,row)
    elif op=='reminder_edit':
        r=next((r for r in row.get('reminders',[]) if r['id']==p.get('id')),None)
        if not r:raise ValueError('Recordatorio inexistente.')
        r.update(body=text(p.get('body',''),1000,True),at=int(time.time())+integer(p.get('minutes'),1,525600),failed=False);save_personal(uid,row)
    elif op=='afk_delete':
        gid=identifier(p.get('guild'));g=bot.get_guild(gid)
        if not g:raise PermissionError()
        await clear_afk(bot,g,uid)
    elif op=='birthday_delete':
        gid=identifier(p.get('guild'));g=bot.get_guild(gid)
        if not g or not g.get_member(uid):raise PermissionError()
        rr=runtime(gid);rr.get('birthdays',{}).pop(str(uid),None);save_runtime(gid,rr)
    elif op!='list':raise ValueError('Acción inválida.')
    from nexus_v14_connections import available
    result={**{'connections':{},'reject_votes':False,'hide_votes':False,'blocked':[],'afk_notify':True,'lang':'es','zone':'America/Bogota','theme':'dark','accent':'gold','reminders':[]},**row};result['birthdays']=[{'guild':str(g.id),'name':g.name,'date':runtime(g.id).get('birthdays',{}).get(str(uid))} for g in bot.guilds if g.get_member(uid) and runtime(g.id).get('birthdays',{}).get(str(uid))];result['premium']=bot.premium.snapshot(uid);result['connection_available']={p:available(p) for p in ('twitch','kick')};result['afk']=[]
    for g in bot.guilds:
        r=runtime(g.id).get('afk',{}).get(str(uid))
        if r:
            if not g.get_member(uid):
                import discord
                try:await g.fetch_member(uid)
                except (discord.HTTPException,AttributeError):continue
            result['afk'].append({'guild':str(g.id),'name':g.name,'reason':r.get('reason','Ausente'),'at':r.get('at',0)})
    from nexus_v14_extras import gift_snapshot,spotify_enabled
    result['uid']=str(uid);result.update(gift_snapshot(bot,uid));result['artists']=row.get('artists',[]);result['artist_limit']=(1,3,5,10,20)[result['premium']['rank']];result['spotify_available']=spotify_enabled();return result

def add_reminder(uid,seconds,body):
    row=personal(uid);r=row.setdefault('reminders',[])
    if len(r)>=20:raise ValueError('Límite de 20 recordatorios.')
    if not 1<=seconds<=31536000:raise ValueError('Duración entre 1 segundo y 365 días.')
    r.append({'id':uuid.uuid4().hex,'body':text(body,1000,True),'at':int(time.time())+seconds,'failed':False});save_personal(uid,row)

def install(bot,save):
    import discord
    from discord.ext import tasks
    bot.v14_save=save;bot.v14_lock=asyncio.Lock();bot.v14_voice_lock=asyncio.Lock()
    @tasks.loop(minutes=1)
    async def worker():
        if bot.is_ready() and getattr(bot,'nexus_initialized',False):
            try:await sweep(bot)
            except Exception:LOG.exception('V14 maintenance cycle failed')
            from nexus_v14_extras import artist_sweep
            if not getattr(bot,'v14_artist_task',None) or bot.v14_artist_task.done():bot.v14_artist_task=asyncio.create_task(artist_sweep(bot))
    @bot.listen('on_ready')
    async def start_v14():
        if not worker.is_running():worker.start()
    @bot.listen('on_member_join')
    async def joined(m):
        if getattr(bot,'nexus_initialized',False):await member_join(bot,m)
    @bot.listen('on_member_update')
    async def updated(b,a):
        if getattr(bot,'nexus_initialized',False):await member_update(bot,b,a)
    @bot.listen('on_member_remove')
    async def left(m):
        if getattr(bot,'nexus_initialized',False):
            row=runtime(m.guild.id);uid=str(m.id)
            row.get('afk',{}).pop(uid,None)
            row.get('managed_nicknames',{}).pop(uid,None)
            if cfg(bot,m.guild).get('levels',{}).get('reset'):row.get('xp',{}).pop(uid,None)
            ids={str(x.id) for x in m.roles};keep=[r['role'] for r in records(bot,m.guild,'autoroles') if r.get('keep') and r['role'] in ids]
            nick=m.nick if any(r.get('keep') and (nickname_deadline(r) is None or nickname_deadline(r)>time.time()) and target_matches(m,r['target']) for r in records(bot,m.guild,'nicknames')) else None
            saved=row.setdefault('return_members',{});saved.pop(uid,None)
            if keep or nick:saved[uid]={'roles':keep,'nick':nick}
            while len(saved)>3000:saved.pop(next(iter(saved)))
            save_runtime(m.guild.id,row)
    @bot.listen('on_voice_state_update')
    async def voice(m,b,a):
        if getattr(bot,'nexus_initialized',False):await voice_change(bot,m,b,a)
    @bot.listen('on_interaction')
    async def form_button(i):
        cid=(i.data or {}).get('custom_id','')
        if not isinstance(cid,str) or not cid.startswith('ng142:form:') or not i.guild:return
        r=next((x for x in records(bot,i.guild,'forms') if x['id']==cid.removeprefix('ng142:form:')),None)
        if not r or disabled(bot,i.guild,'comunidad formulario') or str(i.channel_id)!=r.get('panel_channel'):return await i.response.send_message('Formulario no disponible.',ephemeral=True)
        await open_form(bot,i,r)
    filter_group=bot.tree.get_command('filtros')
    if filter_group is not None:
        @filter_group.command(name='antiphishing',description='Configura la protección unificada de estafas y phishing')
        async def phishing(i:discord.Interaction,estado:str='status'):
            from nexus_privacy import staff_allowed
            if not i.guild or not staff_allowed(i.user,i.guild):return await i.response.send_message('Solo administradores del servidor.',ephemeral=True)
            if estado not in ('on','off','status'):return await i.response.send_message('Usa on, off o status.',ephemeral=True)
            c=bot.v12_get_cfg(i.guild.id)
            if estado!='status':
                old=c.get('anti_scam');c['anti_scam']=estado=='on'
                try:bot.v14_save();bot.v12_invalidate(i.guild.id)
                except OSError:c['anti_scam']=old;return await i.response.send_message('No se pudo guardar.',ephemeral=True)
            from nexus_ui import banner
            e=discord.Embed(title='✦ AntiScam / AntiPhishing',description=('Protección activada' if c.get('anti_scam') else 'Protección desactivada')+' · Configura los filtros desde el dashboard.',color=0xD4AF37)
            opts=banner(e,'scam_v142' if c.get('anti_scam') else 'disabled_v12')
            try:await i.response.send_message(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none(),**opts)
            finally:
                if 'file' in opts:opts['file'].close()
    group=bot.tree.get_command('comunidad')
    @group.command(name='personalizado',description='Ejecuta un comando personalizado de este servidor')
    async def custom(i:discord.Interaction,nombre:str,argumentos:str=''):
        from nexus_custom_commands import execute
        if not i.guild:return await i.response.send_message('Solo disponible en un servidor.',ephemeral=True)
        r=next((r for r in records(bot,i.guild,'custom') if r['name']==nombre.casefold()),None)
        if not r:return await i.response.send_message('Comando no disponible.',ephemeral=True)
        async def send(private=False,**options):
            options['allowed_mentions']=discord.AllowedMentions.none()
            if i.response.is_done():await i.followup.send(**options,ephemeral=private)
            else:await i.response.send_message(**options,ephemeral=private)
        async def defer():
            if not i.response.is_done():await i.response.defer(ephemeral=True)
        await execute(bot,i.guild,i.user,i.channel,r,argumentos,send,defer=defer)
    @group.command(name='formulario',description='Responde un formulario del servidor')
    async def form(i:discord.Interaction,nombre:str):
        r=next((r for r in records(bot,i.guild,'forms') if r['name'].casefold()==nombre.casefold()),None)
        if not r:return await i.response.send_message('Formulario no disponible.',ephemeral=True)
        await open_form(bot,i,r)

    @group.command(name='cumpleanos',description='Registra tu cumpleaños en este servidor (MM-DD)')
    async def birthday(i:discord.Interaction,fecha:str):
        try:date=valid_birthday(fecha)
        except ValueError as e:return await i.response.send_message(str(e),ephemeral=True)
        row=runtime(i.guild_id);row.setdefault('birthdays',{})[str(i.user.id)]=date;save_runtime(i.guild_id,row);await i.response.send_message('Cumpleaños registrado. Puedes eliminarlo en tus ajustes web.',ephemeral=True)

    @group.command(name='afk',description='Activa un estado AFK para este servidor')
    async def afk(i:discord.Interaction,motivo:str='Ausente'):
        try:reason=text(motivo,150,True)
        except ValueError as e:return await i.response.send_message(str(e),ephemeral=True)
        if not i.response.is_done():await i.response.defer(thinking=True)
        await set_afk(bot,i.user,reason)
        await i.followup.send(f'✦ {i.user.mention} está AFK desde <t:{int(time.time())}:F> (<t:{int(time.time())}:R>). Hasta que vuelva a hablar.',allowed_mentions=discord.AllowedMentions(everyone=False,roles=False,users=[i.user],replied_user=False))

async def set_afk(bot,member,reason):
    import discord
    g=member.guild;uid=str(member.id);row=runtime(g.id);states=row.setdefault('afk',{})
    previous=states.get(uid,{})
    original=previous.get('original_nick',member.nick)
    desired=('(AFK) '+(original or member.name))[:32]
    states[uid]={'reason':text(reason,150,True),'at':int(time.time()),'original_nick':original,'afk_nick':desired,'watchers':previous.get('watchers',[]),'watcher_channels':previous.get('watcher_channels',{})}
    save_runtime(g.id,row)
    if g.me and g.me.guild_permissions.manage_nicknames and member.id!=g.owner_id and member.top_role<g.me.top_role:
        try:await member.edit(nick=desired,reason='NexusGuard AFK')
        except discord.HTTPException:pass

async def clear_afk(bot,g,uid,member=None,channel=None):
    import discord
    row=runtime(g.id);state=row.get('afk',{}).pop(str(uid),None)
    if not state:return
    save_runtime(g.id,row)
    member=member or g.get_member(int(uid))
    if member and state.get('afk_nick') and member.nick==state['afk_nick']:
        try:await member.edit(nick=state.get('original_nick'),reason='NexusGuard AFK finalizado')
        except discord.HTTPException:pass
    if not personal(uid).get('afk_notify',True):return
    from nexus_community_plus import get_cfg
    config=get_cfg(bot,g)
    if member:
        body=f'✦ {member.display_name} ha regresado. AFK durante {max(0,int(time.time())-int(state.get("at",time.time())))//60} min.'
        await afk_notice(channel if channel and config['afk_destination']=='server' else member,body,config['afk_mode'])
    for watcher in state.get('watchers',[])[:20]:
        target=g.get_member(int(watcher))
        if target and not blocked(int(watcher),int(uid)) and personal(int(watcher)).get('afk_notify',True):
            dest=target
            if config['afk_destination']=='server':
                candidate=g.get_channel(int(state.get('watcher_channels',{}).get(str(watcher),0)))
                if candidate and candidate.permissions_for(target).view_channel and (not member or candidate.permissions_for(member).view_channel):dest=candidate
                else:continue
            asyncio.create_task(afk_notice(dest,f'✦ {member.display_name if member else uid} regresó de AFK en {g.name}.',config['afk_mode']))

async def afk_message(bot,m):
    import discord
    g=m.guild;uid=str(m.author.id)
    if uid in runtime(g.id).get('afk',{}):
        asyncio.create_task(clear_afk(bot,g,uid,m.author,m.channel))
    if not personal(m.author.id).get('afk_notify',True):return
    for target in m.mentions[:5]:
        row=runtime(g.id);r=row.get('afk',{}).get(str(target.id))
        if not r or target.id==m.author.id or not personal(target.id).get('afk_notify',True) or blocked(m.author.id,target.id):continue
        watchers=r.setdefault('watchers',[])
        if uid in watchers or len(watchers)>=20:continue
        watchers.append(uid);r.setdefault('watcher_channels',{})[uid]=str(m.channel.id);save_runtime(g.id,row)
        from nexus_community_plus import get_cfg
        config=get_cfg(bot,g)
        async def notify(target=target,reason=r['reason'],at=r['at'],config=config):
            dest=m.channel if config['afk_destination']=='server' else m.author
            await afk_notice(dest,f'✦ {target.display_name} está AFK desde <t:{int(at)}:R>. Motivo: {reason}. Te avisaré cuando regrese.',config['afk_mode'])
        asyncio.create_task(notify())

async def afk_notice(dest,body,mode):
    import discord
    try:
        opts={'allowed_mentions':discord.AllowedMentions.none()}
        if mode=='embed':opts['embed']=discord.Embed(title='NexusGuard · Estado AFK',description=body,color=0x87BBA2)
        else:opts['content']=body
        await asyncio.wait_for(dest.send(**opts),timeout=4)
    except (discord.HTTPException,asyncio.TimeoutError):pass

def blocked(a,b):
    return str(b) in personal(a).get('blocked',[]) or str(a) in personal(b).get('blocked',[])

def vote_allowed(a,b):
    return not blocked(a,b) and not personal(a).get('reject_votes') and not personal(b).get('reject_votes')
