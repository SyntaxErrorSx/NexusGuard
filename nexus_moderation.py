"""Shared moderation for Discord and the authenticated web dashboard."""
from datetime import datetime, timezone, timedelta
import discord
import config
from nexus_privacy import staff_allowed

ACTIONS={'ban':'ban_members','unban':'ban_members','kick':'kick_members','mute':'moderate_members','timeout':'moderate_members','unmute':'moderate_members','untimeout':'moderate_members'}
LABELS={'ban':'Acceso revocado','unban':'Acceso restaurado','kick':'Miembro expulsado','mute':'Silencio aplicado','timeout':'Timeout aplicado','unmute':'Silencio retirado','untimeout':'Timeout retirado'}
KINDS={'ban':'ban','kick':'kick','mute':'mute','timeout':'mute','unban':'restore','unmute':'restore','untimeout':'restore'}

def bot_blocked(cfg,user):
    if not user.bot or not cfg.get('anti_bots_externos',True): return False
    verified=bool(getattr(getattr(user,'public_flags',None),'verified_bot',False))
    return bool(cfg.get('anti_bots_verified' if verified else 'anti_bots_unverified',True))

def allowed_bot(cfg,legacy,gid,uid):
    allow=cfg.get('anti_bots_allowlist')
    return str(uid) in allow if allow is not None else uid in legacy.get(gid,set())

def check_actor(guild,actor,action):
    if not isinstance(action,str) or action not in ACTIONS: raise ValueError('Acción no válida.')
    if not staff_allowed(actor,guild): raise PermissionError('Solo administradores y propietarios.')
    if not guild.me or not getattr(guild.me.guild_permissions,ACTIONS[action],False): raise ValueError('El bot no tiene permiso para esta acción.')
    if not getattr(actor.guild_permissions,ACTIONS[action],False): raise PermissionError('No tienes el permiso de Discord requerido.')

def check_target(guild,actor,target):
    if target.id in {actor.id,guild.owner_id,guild.me.id,*config.OWNER_IDS}: raise PermissionError('Usuario protegido.')
    if guild.me.top_role<=target.top_role or (actor.id!=guild.owner_id and actor.top_role<=target.top_role): raise PermissionError('La jerarquía de roles impide la acción.')

def muted_roles(member):
    return [r for r in member.roles if r.name=='Muted']

def row(user,**kw):
    return dict(id=str(user.id),name=str(user),display_name=getattr(user,'display_name',str(user)),avatar=str(user.display_avatar.url),**kw)

async def list_members(guild,actor,mode,query='',after=None):
    if not staff_allowed(actor,guild): raise PermissionError()
    query=str(query).strip()[:100]
    if query.isdigit() and not 15<=len(query)<=22: raise ValueError('ID inválido.')
    if after and (not str(after).isdigit() or not 15<=len(str(after))<=22): raise ValueError('Cursor inválido.')
    after=int(after) if after else None
    if mode=='banned':
        check_actor(guild,actor,'unban')
        if query.isdigit():
            try: e=await guild.fetch_ban(discord.Object(id=int(query)))
            except discord.NotFound: return {'rows':[],'next':None}
            return {'rows':[row(e.user,reason=e.reason or 'Sin motivo')],'next':None}
        entries=[e async for e in guild.bans(limit=100,after=discord.Object(id=after) if after else None)]
        rows=[row(e.user,reason=e.reason or 'Sin motivo') for e in entries if query.casefold() in str(e.user).casefold()]
        return {'rows':rows,'next':str(entries[-1].user.id) if len(entries)==100 else None}
    if mode not in ('members','muted'): raise ValueError('Filtro inválido.')
    if query.isdigit():
        try: members=[await guild.fetch_member(int(query))]
        except discord.NotFound: members=[]
    elif mode=='members' and query:
        members=await guild.query_members(query=query,limit=50,cache=False)
    else: members=sorted(guild.members,key=lambda m:m.id)
    if mode=='muted': members=[m for m in members if m.is_timed_out() or muted_roles(m)]
    if query and not query.isdigit(): members=[m for m in members if query.casefold() in (str(m)+' '+m.display_name).casefold()]
    members=[m for m in sorted(members,key=lambda m:m.id) if after is None or m.id>after]
    return {'rows':[row(m,muted=bool(m.is_timed_out() or muted_roles(m)),until=m.timed_out_until.isoformat() if m.is_timed_out() else None) for m in members[:50]],'next':str(members[49].id) if len(members)>50 else None,'cache_partial':not guild.chunked and not query}

async def perform(guild,actor,action,uid,reason='Sin motivo',minutes=10):
    check_actor(guild,actor,action)
    if not str(uid).isdigit() or not 15<=len(str(uid))<=22: raise ValueError('ID inválido.')
    uid=int(uid)
    if uid in {actor.id,guild.owner_id,guild.me.id,*config.OWNER_IDS}: raise PermissionError('Usuario protegido.')
    if not isinstance(reason,str) or not 1<=len(reason.strip())<=350: raise ValueError('Motivo de 1 a 350 caracteres.')
    if action in ('mute','timeout') and (type(minutes) is not int or not 1<=minutes<=40320): raise ValueError('Duración de 1 a 40320 minutos.')
    audit=f'NexusGuard | {actor.id} | {reason.strip()}'[:500]
    try:
        if action=='unban':
            entry=await guild.fetch_ban(discord.Object(id=uid)); target=entry.user
            await guild.unban(target,reason=audit)
        else:
            target=await guild.fetch_member(uid); check_target(guild,actor,target)
            if action=='ban': await target.ban(reason=audit,delete_message_seconds=0)
            elif action=='kick': await target.kick(reason=audit)
            elif action in ('mute','timeout'):
                if target.guild_permissions.administrator or target.bot: raise PermissionError('Discord no permite timeout a este miembro.')
                await target.timeout(timedelta(minutes=minutes),reason=audit)
            else:
                roles=muted_roles(target) if action=='unmute' else []
                if roles:
                    if not guild.me.guild_permissions.manage_roles or not actor.guild_permissions.manage_roles or any(r.managed or r>=guild.me.top_role or (actor.id!=guild.owner_id and r>=actor.top_role) for r in roles): raise PermissionError('No puedes retirar el rol Muted.')
                    await target.remove_roles(*roles,reason=audit)
                if target.is_timed_out(): await target.timeout(None,reason=audit)
    except discord.NotFound: raise ValueError('El usuario ya no está en esa lista.') from None
    except discord.Forbidden: raise PermissionError('Discord rechazó la acción por permisos o jerarquía.') from None
    except discord.HTTPException: raise RuntimeError('Discord no confirmó la acción; actualiza la lista antes de repetir.') from None
    try:
        from nexus_v14 import record_case
        record_case(guild.id,action,target.id,actor.id,reason)
    except Exception:
        import logging
        logging.getLogger(__name__).exception('V14 case logging failed')
    return target

def sanction_embed(guild,actor,target,action,reason,minutes=10):
    from nexus_ui import NexusEmbed,emoji
    color={'ban':0xB93346,'kick':0xCE8544,'mute':0xD5A34F,'restore':0x42AE83}[KINDS[action]]
    esc=discord.utils.escape_markdown
    e=NexusEmbed(title=f'{emoji("staff")}  {LABELS[action]}',description='> Registro de moderación · Acción confirmada por Discord.',color=color)
    e.set_author(name='NEXUSGUARD  /  STAFF OPERATIONS',icon_url=guild.me.display_avatar.url)
    e.set_thumbnail(url=target.display_avatar.url)
    e.add_field(name='Usuario',value=f'**{esc(str(target))}**\n`{target.id}`',inline=True)
    e.add_field(name='Responsable',value=f'**{esc(str(actor))}**\n`{actor.id}`',inline=True)
    e.add_field(name='Motivo',value=esc(reason),inline=False)
    if action in ('mute','timeout'): e.add_field(name='Duración',value=f'{minutes} minutos',inline=True)
    e.set_footer(text=f'NexusGuard · {guild.name} · Registro privado')
    return e

def dashboard_card(guild,restricted=False):
    from nexus_ui import NexusEmbed,emoji
    e=NexusEmbed(title=f'{emoji("shield")}  '+('Configuración desde la web' if restricted else 'NexusGuard · Dashboard'),description='> Administra tu comunidad en el centro de control.\n\n'+('AntiBots se configura exclusivamente desde el dashboard para proteger tu servidor.' if restricted else 'Seguridad, moderación, Embed Studio e integraciones en un solo lugar.'),color=0xD4AF60)
    e.set_footer(text='Nexus Studios · Acceso mediante Discord')
    v=discord.ui.View(timeout=None)
    url='https://crimsonguard.onrender.com'+(f'/server/{guild.id}#antibots' if restricted and guild else '/dashboard')
    v.add_item(discord.ui.Button(label='Abrir dashboard',url=url,emoji='↗️'))
    return e,v
