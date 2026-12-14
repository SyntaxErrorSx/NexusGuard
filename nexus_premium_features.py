"""Owner-scoped premium automation and annual branding. All runtime actions fail closed on expiration."""
import asyncio, time, uuid, os
from nexus_storage import read_json, atomic_json
from nexus_premium import snow, tr, language, embed, send
FILE='ng_premium_features.json'
QUOTAS={0:(0,0,0),1:(1,1,1),2:(5,5,2),3:(10,10,2),4:(100,100,5)}
ANNUAL={'branding':('Personaliza NexusGuard','99.99'),'private_bot':('Tu propio bot','149.99')}
KINDS=('replies','reactions','welcomes')

def read():return read_json(FILE,{})
def record(gid):return read().get(str(gid),{})
def save(gid,row):
    d=read();d[str(gid)]=row;atomic_json(FILE,d)
def annual(gid):
    from nexus_commerce import annual as purchased
    a=record(gid).get('annual',{});return a.get('plan') if a.get('expires',0)>time.time() else purchased(gid)

def annual_memberships(bot,uid):
    # Display only active annual products on guilds the account currently owns.
    rows=read(); now=time.time(); result=[]
    for guild in getattr(bot,'guilds',[]):
        if guild.owner_id!=int(uid):continue
        a=rows.get(str(guild.id),{}).get('annual',{})
        if a.get('plan') in ANNUAL and a.get('expires',0)>now:
            result.append({'guild_id':str(guild.id),'plan':a['plan'],'expires':a['expires']})
    return result

def grant_annual(gid,plan,actor):
    gid=snow(gid);snow(actor)
    if plan not in ANNUAL:raise ValueError('Plan anual inválido / Invalid annual plan')
    r=record(gid);a=r.get('annual',{});base=max(time.time(),a.get('expires',0)) if a.get('plan')==plan else time.time()
    r['annual']={'plan':plan,'expires':int(base+365*86400),'actor':str(actor)};save(gid,r);return r['annual']

def revoke_annual(gid,actor):
    snow(gid);snow(actor);r=record(gid);r.pop('annual',None);save(gid,r);return {'plan':'revoked','expires':0}

def limits(bot,guild):
    from nexus_social import rank_for
    return QUOTAS[rank_for(bot,guild)]

def profile_snapshot(bot,guild,member=None):
    """Expose the guild profile, with last confirmed bio/style (not available on discord.py Member)."""
    m=member or getattr(guild,'me',None);r=record(guild.id);user=getattr(bot,'user',None)
    def asset(name):
        a=getattr(m,name,None) or getattr(user,name,None)
        return str(a.url) if a and getattr(a,'url',None) else ''
    return {'nick':getattr(m,'display_name',None) or getattr(user,'display_name',None) or 'NexusGuard ©',
            'avatar':asset('display_avatar'),'banner':asset('display_banner'),
            'bio':r.get('brand_bio','Seguridad con sello de distinción.'),'style':r.get('brand_name_style')}

def status(bot,guild):
    from nexus_social import rank_for
    from nexus_premium import PLANS
    r=record(guild.id);s=bot.premium.snapshot(guild.owner_id);rank=rank_for(bot,guild);q=QUOTAS[rank];a=annual(guild.id)
    plan=next((v['name'] for v in PLANS.values() if v['rank']==rank),s['name'])
    return {'limits':dict(zip(KINDS,q)),'items':{k:r.get(k,[]) for k in KINDS},'linked':bool(rank),'active':bool(rank or s['active']),'plan':plan,'rank':max(rank,s['rank']),'annual':a,'annual_expires':r.get('annual',{}).get('expires') if a else None,'can_nick':bool(a or rank>=3),'can_brand':bool(a or rank>=4),'profile':profile_snapshot(bot,guild)}

def text(v,n):
    if not isinstance(v,str) or not 1<=len(v.strip())<=n:raise ValueError('Texto inválido / Invalid text')
    return v.strip()

def safe_role(guild,role):
    return bool(role and guild.me and not role.is_default() and not role.managed and role<guild.me.top_role and not role.permissions.value and not any(c.overwrites_for(role).pair()[0].value for c in guild.channels))

def channel_for(guild,raw):
    import discord
    c=guild.get_channel(int(snow(raw)))
    if not isinstance(c,discord.TextChannel) or not guild.me or not c.permissions_for(guild.me).send_messages or not c.permissions_for(guild.me).view_channel:raise ValueError('Canal no disponible / Channel unavailable')
    return c

def image_bytes(raw):
    import base64,binascii
    if not isinstance(raw,str) or len(raw)>1400000:raise ValueError('Imagen demasiado grande / Image too large (1 MB)')
    try:b=base64.b64decode(raw,validate=True)
    except (ValueError,binascii.Error):raise ValueError('Imagen inválida / Invalid image') from None
    if len(b)>1048576 or not (b.startswith(b'\x89PNG\r\n\x1a\n') or b.startswith(b'\xff\xd8\xff') or b.startswith((b'GIF87a',b'GIF89a'))):raise ValueError('PNG, JPEG o GIF hasta 1 MB / up to 1 MB')
    return b

def nickname_matches(member,value):
    if member is None or not hasattr(member,'nick'):return False
    return (member.nick or None)==(value or None)

async def manage(bot,guild,member,p):
    import discord
    if member.id!=guild.owner_id:raise PermissionError('Solo el propietario del servidor puede gestionar Premium Studio / Only the server owner can manage Premium Studio.')
    if not isinstance(p,dict):raise ValueError('Solicitud inválida')
    action=p.get('action');gid=guild.id
    if action=='list':
        result=status(bot,guild)
        if getattr(bot,'user',None):
            try:result['profile']=profile_snapshot(bot,guild,await guild.fetch_member(bot.user.id))
            except discord.HTTPException:pass
        return result
    if action=='link':
        from nexus_commerce import load,assign,active_grants
        if any(g['product'].get('slots') for g in active_grants(load(),who=member.id)):
            assign(bot,load(),member.id,gid)
        else:bot.premium.link(member.id,gid)
        return status(bot,guild)
    if action=='name_style':
        from nexus_name_style import apply_style
        if not status(bot,guild)['can_nick']:raise PermissionError('Requiere Ascendant, Eternity o plan anual vinculado.')
        async with bot.premium.feature_lock:
            result=await apply_style(bot,guild,p)
            row=record(gid);row['brand_name_style']=None if p.get('reset') is True else result;save(gid,row)
        return {**status(bot,guild),'name_style':result}
    if action=='brand':
        s=status(bot,guild);field=p.get('field');value=p.get('value')
        if field not in ('nick','bio','avatar','banner'):raise ValueError('Campo inválido')
        if not (s['can_nick'] if field=='nick' else s['can_brand']):
            if s['active'] and not s['linked'] and s['rank'] >= (3 if field=='nick' else 4):
                raise PermissionError('Vincula tu suscripción a este servidor primero / Link your membership to this server first.')
            raise PermissionError('Requiere Ascendant, Eternity o un plan anual para el apodo; Eternity o un plan anual para el perfil / Required: Ascendant, Eternity or annual for nickname; Eternity or annual for profile.')
        if field in ('avatar','banner'):value=image_bytes(value) if value else None
        elif value:value=text(value,32 if field=='nick' else 190)
        else:value=None
        if not guild.me:raise RuntimeError('Discord no disponible')
        async with bot.premium.feature_lock:
            try:updated=await guild.me.edit(**{field:value},reason='Nexus Premium guild branding')
            except discord.Forbidden:raise PermissionError('Discord rechazó el cambio de identidad. Revisa los permisos del bot / Discord denied the profile change. Check bot permissions.') from None
            except discord.HTTPException:raise ValueError('Discord rechazó el cambio de perfil / Discord rejected the profile change') from None
            if field=='nick':
                # Verify the actual nickname, not the dashboard draft or cached member.
                if not nickname_matches(updated,value):
                    try:updated=await guild.fetch_member(bot.user.id)
                    except discord.HTTPException:raise ValueError('No se pudo verificar el apodo en Discord.') from None
                if not nickname_matches(updated,value):raise ValueError('Discord no confirmó el apodo solicitado. Comprueba los permisos del bot.')
            if field=='bio':
                row=record(gid);row['brand_bio']=value or '';save(gid,row)
            return {**status(bot,guild),'profile':profile_snapshot(bot,guild,updated)}
    kind=p.get('kind')
    if kind not in KINDS:raise ValueError('Tipo inválido')
    # Serialise writes across slash/dashboard while awaiting Discord API.
    async with bot.premium.feature_lock:
        r=record(gid);items=r.setdefault(kind,[])
        if action=='delete':
            r[kind]=[x for x in items if x['id']!=p.get('id')];save(gid,r);return status(bot,guild)
        if action!='add':raise ValueError('Acción inválida')
        if len(items)>=limits(bot,guild)[KINDS.index(kind)]:raise ValueError('Cuota agotada o suscripción sin vincular / Quota reached or membership not linked')
        item={'id':uuid.uuid4().hex[:12]}
        if kind=='replies':
            item.update(trigger=text(p.get('trigger'),100).casefold(),body=text(p.get('body'),1000))
            if any(x['trigger']==item['trigger'] for x in items):raise ValueError('Disparador duplicado / Duplicate trigger')
        elif kind=='welcomes':
            c=channel_for(guild,p.get('channel'));item.update(channel=str(c.id),body=text(p.get('body'),1000))
        else:
            c=channel_for(guild,p.get('channel'));mid=int(snow(p.get('message')));role=guild.get_role(int(snow(p.get('role'))));emoji=text(p.get('emoji'),100)
            if not safe_role(guild,role):raise ValueError('Usa un rol sin permisos ni accesos especiales / Use a role without permissions or special access')
            if any(x['message']==str(mid) and (x['emoji']==emoji or x['role']==str(role.id)) for x in items):raise ValueError('Reacción duplicada / Duplicate reaction')
            try:msg=await c.fetch_message(mid);await msg.add_reaction(emoji)
            except discord.HTTPException:raise ValueError('Discord rechazó el mensaje o emoji / Discord rejected the message or emoji') from None
            item.update(channel=str(c.id),message=str(mid),role=str(role.id),emoji=emoji)
        if len(items)>=limits(bot,guild)[KINDS.index(kind)]:raise PermissionError()
        items.append(item);save(gid,r);return status(bot,guild)

_reply_last={}
async def reply(bot,message):
    import discord
    q=limits(bot,message.guild)[0]
    if not q:return
    now=time.monotonic();key=message.guild.id
    if now-_reply_last.get(key,-100)<3:return
    for x in record(key).get('replies',[])[:q]:
        if message.content.strip().casefold()==x['trigger']:
            _reply_last[key]=now
            try:await message.channel.send(x['body'],allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:pass
            return

async def welcome(bot,member):
    import discord
    q=limits(bot,member.guild)[2]
    if not q:return
    for x in record(member.guild.id).get('welcomes',[])[:q]:
        c=member.guild.get_channel(int(x['channel']))
        if c:
            body=x['body'].replace('{user}',member.display_name).replace('{server}',member.guild.name).replace('{mencion}',member.mention)
            try:await c.send(embed=embed('✦ Bienvenido / Welcome',body),allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:pass

async def reaction(bot,payload,remove=False):
    import discord
    if not payload.guild_id or payload.user_id==bot.user.id:return
    guild=bot.get_guild(payload.guild_id)
    if not guild:return
    q=limits(bot,guild)[1]
    if not q:return
    for x in record(guild.id).get('reactions',[])[:q]:
        if x['message']!=str(payload.message_id) or x['channel']!=str(payload.channel_id) or x['emoji']!=str(payload.emoji):continue
        role=guild.get_role(int(x['role']))
        if not safe_role(guild,role):return
        try:
            member=payload.member or await guild.fetch_member(payload.user_id) if hasattr(payload,'member') else await guild.fetch_member(payload.user_id)
            if member.bot:return
            if remove:await member.remove_roles(role,reason='Nexus reaction role')
            else:await member.add_roles(role,reason='Nexus reaction role')
        except discord.HTTPException:pass
        return

async def auto_vip(bot,uid,gid=None):
    import discord
    if bot.premium.snapshot(uid)['rank']<3:return 'not_eligible'
    target=gid or os.getenv('NEXUS_VIP_GUILD_ID','')
    if not target:
        linked=bot.premium.snapshot(uid)['servers']
        if len(linked)==1:target=linked[0]
        else:
            shared=[g.id for g in getattr(bot,'guilds',[]) if g.get_member(int(uid)) is not None]
            if len(shared)==1:target=shared[0]
            else:return 'choose_server'
    try:
        guild=bot.get_guild(int(snow(target)))
        if not guild:return 'server_unavailable'
        async def assign():
            member=await guild.fetch_member(int(uid));await bot.premium.role(guild,member)
        await asyncio.wait_for(assign(),timeout=8);return 'assigned'
    except (discord.HTTPException,PermissionError,ValueError,OSError,TimeoutError):return 'not_assigned'

async def on_join_vip(bot,member):
    if str(member.guild.id)==os.getenv('NEXUS_VIP_GUILD_ID','') and not member.bot:
        await auto_vip(bot,member.id,member.guild.id)

def install(bot,group):
    import discord
    from discord import app_commands
    bot.premium.feature_lock=asyncio.Lock()
    @group.command(name='beneficios',description='Consulta beneficios y cuotas / Benefits and quotas')
    async def benefits(i:discord.Interaction):
        s=bot.premium.snapshot(i.user.id);q=QUOTAS[s['rank']];e=embed('✦ Nexus Benefits',f'Autoresponders: {q[0]}\nReaction roles: {q[1]}\nWelcome messages: {q[2]}',language(i),s);await send(i,e,language(i))
    @group.command(name='vincular',description='Vincula tu servidor / Link your server')
    async def link(i:discord.Interaction):
        await run(i,{'action':'link'})
    @group.command(name='autoresponder',description='Crea una respuesta exacta / Add an exact reply')
    async def autoresponder(i:discord.Interaction,disparador:str,respuesta:str):await run(i,{'action':'add','kind':'replies','trigger':disparador,'body':respuesta})
    @group.command(name='bienvenida',description='Añade bienvenida Premium / Add Premium welcome')
    async def welcomes(i:discord.Interaction,canal:discord.TextChannel,mensaje:str):await run(i,{'action':'add','kind':'welcomes','channel':str(canal.id),'body':mensaje})
    @group.command(name='reaccion',description='Configura rol por reacción / Set reaction role')
    async def reactions(i:discord.Interaction,canal:discord.TextChannel,mensaje_id:str,emoji:str,rol:discord.Role):await run(i,{'action':'add','kind':'reactions','channel':str(canal.id),'message':mensaje_id,'emoji':emoji,'role':str(rol.id)})
    @group.command(name='apodo',description='Cambia apodo del bot en tu servidor / Bot nickname')
    async def nickname(i:discord.Interaction,apodo:str):await run(i,{'action':'brand','field':'nick','value':apodo})
    @group.command(name='anual',description='Activa plan anual de servidor / Grant annual plan')
    @app_commands.choices(plan=[app_commands.Choice(name=v[0],value=k) for k,v in ANNUAL.items()])
    async def yearly(i:discord.Interaction,servidor_id:str,plan:str):
        from nexus_owner_panel import command_result
        await command_result(i,bot,{'action':'annual_grant','target':servidor_id,'plan':plan},'Plan anual activado')
    @group.command(name='anual-revocar',description='Revoca un plan anual / Revoke an annual plan')
    async def yearly_revoke(i:discord.Interaction,servidor_id:str):
        from nexus_owner_panel import command_result
        await command_result(i,bot,{'action':'annual_revoke','target':servidor_id},'Plan anual revocado')
    @group.command(name='identidad',description='Edita identidad local del bot / Edit bot guild profile')
    @app_commands.choices(campo=[app_commands.Choice(name=x,value=x) for x in ('nick','bio','avatar','banner')])
    async def identity(i:discord.Interaction,campo:str,texto:str=None,imagen:discord.Attachment=None):
        import base64
        await i.response.defer(ephemeral=True)
        try:
            if i.user.id!=i.guild.owner_id:raise PermissionError()
            st=status(bot,i.guild)
            if not (st['can_nick'] if campo=='nick' else st['can_brand']):raise PermissionError()
            value=texto
            if campo in ('avatar','banner'):
                if imagen:
                    if imagen.size>1048576:raise ValueError('Imagen de máximo 1 MB / Image up to 1 MB')
                    value=base64.b64encode(await imagen.read()).decode('ascii')
                else:value=None
            await manage(bot,i.guild,i.user,{'action':'brand','field':campo,'value':value});body='Identidad actualizada / Identity updated'
        except (ValueError,PermissionError,discord.HTTPException) as e:body=str(e) if isinstance(e,ValueError) else 'Acceso restringido / Access denied'
        await send(i,embed('✦ Nexus Signature',body,language(i)),language(i))
    async def run(i,p):
        await i.response.defer(ephemeral=True)
        try:s=await manage(bot,i.guild,i.user,p);body='Guardado / Saved · '+s['plan']
        except (ValueError,PermissionError,discord.HTTPException) as e:body=str(e) if isinstance(e,ValueError) else 'Acceso restringido o Discord no confirmó la acción / Access denied or Discord action failed'
        await send(i,embed('✦ Nexus Premium Studio',body,language(i)),language(i))
