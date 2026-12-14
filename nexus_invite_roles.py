"""Invite attribution and opt-in self roles, isolated from moderation and AI."""
import asyncio
import logging
import re
import string
from collections import defaultdict

LOG = logging.getLogger(__name__)
DEFAULTS = {
    'invite_notice_enabled': False, 'invite_notice_channel': None,
    'invite_notice_message': '✦ {inviter} invitó a {member} a **{server}**. ¡Gracias por hacer crecer nuestra comunidad!',
    'selfroles_enabled': False, 'selfroles_channel': None, 'selfroles_ids': [], 'selfroles_custom_buttons':False, 'selfroles_button_style':'', 'selfroles_use_stickers':False, 'selfroles_sticker_ids':[],
    'selfroles_title': 'Elige tus roles', 'selfroles_description': 'Pulsa un botón para añadir o quitar un rol. También puedes escribir Nexx dame este rol seguido del nombre.',
    'captcha_display_mode': 'embed',
}
ROLE_PREFIX = 'ng:selfrole:'


def validate_invite_template(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 1000:
        raise ValueError('Mensaje de invitaciones inválido (1–1000 caracteres).')
    for _, field, spec, conv in string.Formatter().parse(value):
        if field is not None and (field not in {'inviter','member','server','uses'} or spec or conv):
            raise ValueError('Variables permitidas: {inviter}, {member}, {server}, {uses}.')
    return value.strip()


def infer_invite(before, after):
    """Only attribute an unambiguous +1 on a known invite. Never guess deleted invites."""
    if before is None or set(before) != set(after):
        return None
    changed = [(code, item) for code, item in after.items() if item != before[code]]
    if len(changed) != 1:
        return None
    code, (uses, inviter) = changed[0]
    previous, old_inviter = before[code]
    return (inviter, uses) if inviter and inviter == old_inviter and uses == previous + 1 else None


def role_request(body):
    match = re.fullmatch(r'\s*nexx\b[\s,:]+(poner\s+rol|dame\s+(?:este\s+)?rol)\s+(.{1,100})\s*', body or '', re.I)
    if not match:return None
    return ('register' if match[1].casefold().startswith('poner') else 'toggle', match[2].strip())


def safe_self_role(guild, role, cfg):
    from nexus_premium_features import safe_role
    if not safe_role(guild, role) or not guild.me.guild_permissions.manage_roles:return False
    # A verification role must never be obtainable via a self-service panel.
    blocked = {str(cfg.get(k) or '') for k in ('captcha_pending_role','captcha_verified_role','muted_role','mute_role','muted_role_id')}
    if str(role.id) in blocked or role.name.casefold() in {str(cfg.get('rol_verificacion') or '').casefold(), 'muted', 'mute', 'no verificado', 'unverified'}:return False
    # Do not grant roles used by the bot as trust/whitelist/security exemptions.
    sensitive=('trust','whitelist','exempt','admin','bypass','staff','ignore','excluded','exclu','permitid','privileg','premium','reward','verification','captcha','muted','verified','antiraid','antinuke','anti_','raid_','nuke_','rol_')
    def references(value):
        if isinstance(value,dict):return any(references(v) for v in value.values())
        if isinstance(value,(list,tuple,set)):return any(references(v) for v in value)
        return str(value)==str(role.id)
    def privileged(value):
        if isinstance(value,dict):
            return any((any(w in k.casefold() for w in sensitive) and references(v)) or privileged(v) for k,v in value.items() if isinstance(k,str))
        if isinstance(value,(list,tuple)):return any(privileged(v) for v in value)
        return False
    return not privileged(cfg)


def self_manage_reason(guild, member, cfg, pending):
    if member.bot:return 'Los bots no pueden solicitar autoroles.'
    if getattr(member,'is_timed_out',lambda:False)():return 'Tu cuenta tiene un timeout activo. Espera a que termine.'
    if any(cfg.get(k) for k in ('raid_mode','emergency_mode','lockdown_mode')):return 'El servidor está en modo de protección. Inténtalo cuando termine.'
    if not cfg.get('captcha'):
        return 'Tienes una verificación pendiente. Contacta al staff.' if (guild.id,member.id) in pending and cfg.get('captcha') is not False else None
    pending_role=guild.get_role(int(cfg.get('captcha_pending_role') or 0))
    verified=guild.get_role(int(cfg.get('captcha_verified_role') or 0))
    if not verified and not cfg.get('captcha_verified_role'):
        verified=next((r for r in guild.roles if r.name==cfg.get('rol_verificacion')),None)
    if pending_role and pending_role in member.roles:return 'Completa primero la verificación del servidor.'
    # Discord roles are authoritative; an old in-memory challenge must not block a verified member.
    if verified and verified in member.roles:return None
    if (guild.id,member.id) in pending:return 'Tienes una verificación pendiente. Complétala primero.'
    if not verified:return 'El staff debe configurar el rol de verificación antes de usar autoroles.'
    return 'Necesitas el rol de miembro verificado para usar autoroles. Contacta al staff si ya te verificaste.'


def can_self_manage(guild, member, cfg, pending):
    return self_manage_reason(guild,member,cfg,pending) is None


def find_role(guild, text):
    raw=text.strip(); mention=re.fullmatch(r'<@&(\d+)>',raw)
    if mention:raw=mention[1]
    if raw.isascii() and raw.isdigit():return guild.get_role(int(raw))
    matches=[r for r in guild.roles if r.name.casefold()==raw.casefold()]
    if len(matches)>1:raise ValueError('Hay varios roles con ese nombre. Usa su ID.')
    return matches[0] if matches else None


class CommunityAccess:
    def __init__(self,bot,get_cfg,save,pending,maintenance):
        self.bot=bot;self.get_cfg=get_cfg;self.save=save;self.pending=pending;self.maintenance=maintenance
        self.snapshots={};self.locks=defaultdict(asyncio.Lock);self.batches={};self.role_locks={};self.generation=0;self.invite_epochs=defaultdict(int)

    async def snapshot(self,guild):
        import discord
        if not guild.me or not guild.me.guild_permissions.manage_guild:return None
        try:
            from nexus_rate_limits import DISCORD_COOLDOWN
            if DISCORD_COOLDOWN.remaining():return None
            invites=await asyncio.wait_for(guild.invites(),timeout=10)
            if any(i.uses is None for i in invites):return None
            return {i.code:(i.uses,getattr(i.inviter,'id',None)) for i in invites}
        except (discord.HTTPException, asyncio.TimeoutError):return None

    async def prime(self,guild):
        async with self.locks[guild.id]:
            if self.get_cfg(guild.id).get('invite_notice_enabled'):
                self.snapshots[guild.id]=await self.snapshot(guild)
            else:self.snapshots.pop(guild.id,None)

    async def prime_all(self):
        for guild in tuple(self.bot.guilds):
            if not self.bot.is_ready():break
            if self.get_cfg(guild.id).get('invite_notice_enabled'):
                await self.prime(guild);await asyncio.sleep(.6)

    async def joined(self, member):
        # Batch concurrent arrivals; a delta cannot safely identify individual members then.
        g=member.guild
        if not self.get_cfg(g.id).get('invite_notice_enabled'):return
        batch=self.batches.setdefault(g.id,[]);batch.append(member)
        if len(batch)>1:return
        generation=self.generation;epoch=self.invite_epochs[g.id]
        try:
            await asyncio.sleep(1.5)
            async with self.locks[g.id]:
                before=self.snapshots.get(g.id);after=await self.snapshot(g)
                self.snapshots[g.id]=after
                result=infer_invite(before,after) if after is not None and len(batch)==1 and generation==self.generation and epoch==self.invite_epochs[g.id] else None
            if self.batches.get(g.id) is batch:self.batches.pop(g.id,None)
            if not result or member.bot:return
            cfg=self.get_cfg(g.id)
            if not cfg.get('invite_notice_enabled'):return
            c=g.get_channel(int(cfg.get('invite_notice_channel') or 0))
            if not c or not g.me or not c.permissions_for(g.me).view_channel or not c.permissions_for(g.me).send_messages:return
            import discord
            inviter,uses=result
            text=validate_invite_template(cfg.get('invite_notice_message') or DEFAULTS['invite_notice_message']).format(inviter=f'<@{inviter}>',member=member.mention,server=discord.utils.escape_markdown(discord.utils.escape_mentions(g.name)),uses=uses)
            await c.send(text[:1900],allowed_mentions=discord.AllowedMentions(everyone=False,roles=False,users=[discord.Object(id=inviter),member],replied_user=False))
        except Exception as exc:LOG.warning('Invite notice guild=%s error=%s',g.id,type(exc).__name__)
        finally:
            if self.batches.get(g.id) is batch:self.batches.pop(g.id,None)

    async def change_role(self,member,role_id,channel_id=None):
        import discord
        g=member.guild;key=(g.id,member.id)
        if key in self.role_locks:raise ValueError('Ya hay una solicitud de rol en curso.')
        self.role_locks[key]=True
        try:
            member=await g.fetch_member(member.id);cfg=self.get_cfg(g.id)
            if self.maintenance():raise ValueError('NexusGuard está en mantenimiento.')
            if not cfg.get('selfroles_enabled'):raise ValueError('El staff debe activar Autoroles en el dashboard.')
            reason=self_manage_reason(g,member,cfg,self.pending)
            if reason:raise ValueError(reason)
            role=g.get_role(int(role_id))
            if str(role_id) not in cfg.get('selfroles_ids',[]) or not safe_self_role(g,role,cfg):raise ValueError('Ese rol no está autorizado o ya no es seguro.')
            if role in member.roles:
                await member.remove_roles(role,reason='NexusGuard · autorol solicitado');return f'✦ Rol **{discord.utils.escape_markdown(role.name)}** retirado.'
            await member.add_roles(role,reason='NexusGuard · autorol solicitado');return f'✦ Ahora tienes el rol **{discord.utils.escape_markdown(role.name)}**. ¡Disfrútalo!'
        finally:self.role_locks.pop(key,None)

    async def message(self,m):
        request=role_request(m.content)
        if not request:return False
        import discord
        g=m.guild;cfg=self.get_cfg(g.id);op,raw=request
        try:
            if self.maintenance():raise ValueError('NexusGuard está en mantenimiento.')
            if any(cfg.get(k) for k in ('raid_mode','emergency_mode','lockdown_mode')):raise ValueError('El servidor está en modo de protección.')
            if op!='register':
                reason=self_manage_reason(g,m.author,cfg,self.pending)
                if reason:raise ValueError(reason)
            if op=='register' and m.author.id!=g.owner_id:raise ValueError('Solo el propietario del servidor puede autorizar roles con Nexx.')
            role=find_role(g,raw)
            if not role or not safe_self_role(g,role,cfg):raise ValueError('Selecciona un rol de este servidor sin permisos ni accesos especiales, debajo del bot.')
            if op=='register':
                if not cfg.get('selfroles_enabled'):raise ValueError('Activa Autoroles en el dashboard primero.')
                ids=list(cfg.get('selfroles_ids') or [])
                if str(role.id) not in ids:
                    if len(ids)>=25:raise ValueError('Máximo 25 roles autorizados.')
                    old=cfg.get('selfroles_ids');cfg['selfroles_ids']=ids+[str(role.id)]
                    try:self.save()
                    except OSError:cfg['selfroles_ids']=old or [];raise
                result=f'✦ Rol **{discord.utils.escape_markdown(role.name)}** autorizado. Los miembros pueden pedirlo con Nexx dame este rol. Puedes volver a publicar el panel desde el dashboard.'
            else:result=await self.change_role(m.author,role.id)
        except ValueError as exc:result=str(exc)
        except (discord.HTTPException,OSError):result='No pude completar el cambio. Revisa permisos y jerarquía del bot.'
        try:await m.reply(result,mention_author=False,allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:pass
        return True

    async def publish(self,g,actor):
        import discord
        from nexus_privacy import staff_allowed
        if not staff_allowed(actor,g):raise PermissionError('Solo administradores y propietarios.')
        cfg=self.get_cfg(g.id);c=g.get_channel(int(cfg.get('selfroles_channel') or 0))
        if not cfg.get('selfroles_enabled') or not c or c not in g.text_channels:raise ValueError('Activa autoroles y selecciona un canal primero.')
        if not c.permissions_for(actor).view_channel or not c.permissions_for(g.me).send_messages or not c.permissions_for(g.me).view_channel:raise ValueError('Canal sin acceso.')
        roles=[g.get_role(int(x)) for x in cfg.get('selfroles_ids',[])];roles=[r for r in roles if safe_self_role(g,r,cfg) and (actor.id==g.owner_id or r<actor.top_role)]
        if not roles:raise ValueError('Selecciona al menos un rol seguro.')
        view=discord.ui.View(timeout=None)
        from nexus_v12 import rank
        custom=cfg.get('selfroles_custom_buttons') and rank(self.bot,g)>=1
        styles={}
        if custom:
            for line in cfg.get('selfroles_button_style','').splitlines():
                parts=line.split('|',2)
                if len(parts)>=2 and parts[0].strip().isdigit():styles[parts[0].strip()]=(parts[1].strip(),parts[2].strip() if len(parts)>2 else '')
        for r in roles[:25]:
            label,raw=styles.get(str(r.id),(r.name,''));emoji=None
            if raw:
                parsed=discord.PartialEmoji.from_str(raw)
                if parsed.id:
                    emoji=next((x for x in g.emojis if x.id==parsed.id and x.available and x.is_usable()),None)
                elif len(raw)<=16 and any(ord(c)>127 for c in raw) and not any(c.isascii() and c.isalpha() for c in raw):emoji=raw
            view.add_item(discord.ui.Button(label=(label or r.name)[:80],emoji=emoji,style=discord.ButtonStyle.primary,custom_id=ROLE_PREFIX+str(r.id)))
        e=discord.Embed(title=cfg.get('selfroles_title') or DEFAULTS['selfroles_title'],description=cfg.get('selfroles_description') or DEFAULTS['selfroles_description'],color=0x278BDA)
        e.set_author(name='NEXUSGUARD / COMMUNITY ROLES',icon_url=g.me.display_avatar.url)
        e.add_field(name='Roles disponibles',value='  ·  '.join(discord.utils.escape_markdown(r.name) for r in roles)[:1000],inline=False)
        e.set_footer(text=f'{len(roles)} roles disponibles · Pulsa de nuevo para quitar un rol')
        if cfg.get('selfroles_use_stickers') and rank(self.bot,g)>=1:
            ids=set(cfg.get('selfroles_sticker_ids',[]))
            # Stickers cannot be buttons. Use a compact thumbnail, not giant sticker messages.
            stickers=[st for st in g.stickers if st.available and str(st.id) in ids and st.format in (discord.StickerFormatType.png,discord.StickerFormatType.apng,discord.StickerFormatType.gif)]
            if stickers:e.set_thumbnail(url=str(stickers[0].url))
        opts={'view':view,'allowed_mentions':discord.AllowedMentions.none()}
        if c.permissions_for(g.me).embed_links:opts['embed']=e
        else:opts['content']=f'**{e.title}**\n{e.description}'
        msg=await c.send(**opts)
        old=cfg.get('selfroles_panel_id');cfg['selfroles_panel_id']=str(msg.id)
        try:self.save()
        except OSError:
            cfg['selfroles_panel_id']=old;await msg.delete();raise
        return {'url':msg.jump_url}


def install(bot,get_cfg,save,pending,maintenance):
    import discord
    svc=bot.nexus_community_access=CommunityAccess(bot,get_cfg,save,pending,maintenance)
    @bot.listen('on_ready')
    async def ready():
        # Main on_ready restores Supabase first. Wait for that existing initialization.
        for _ in range(120):
            if getattr(bot,'nexus_initialized',False):break
            await asyncio.sleep(1)
        if getattr(bot,'nexus_initialized',False):await svc.prime_all()
    @bot.listen('on_disconnect')
    async def disconnect():
        svc.generation+=1;svc.snapshots.clear()
    @bot.listen('on_guild_join')
    async def guild_join(g):
        if getattr(bot,'nexus_initialized',False):await svc.prime(g)
    @bot.listen('on_guild_remove')
    async def guild_remove(g):svc.snapshots.pop(g.id,None);svc.locks.pop(g.id,None)
    @bot.listen('on_invite_create')
    @bot.listen('on_invite_delete')
    async def changed(invite):
        # Invalidate instead of guessing whether a deleted invite was consumed.
        if getattr(bot,'nexus_initialized',False) and invite.guild and get_cfg(invite.guild.id).get('invite_notice_enabled'):
            svc.invite_epochs[invite.guild.id]+=1;svc.snapshots.pop(invite.guild.id,None)
            g=bot.get_guild(invite.guild.id)
            if g:await svc.prime(g)
    @bot.listen('on_member_join')
    async def joined(m):
        if getattr(bot,'nexus_initialized',False):await svc.joined(m)
    @bot.listen('on_interaction')
    async def button(i):
        cid=(i.data or {}).get('custom_id','')
        if not isinstance(cid,str) or not cid.startswith(ROLE_PREFIX):return
        if not i.guild or not isinstance(i.user,discord.Member) or not i.message or i.message.author.id!=bot.user.id:return
        cfg=get_cfg(i.guild.id)
        if str(i.message.id)!=cfg.get('selfroles_panel_id') or str(i.channel_id)!=str(cfg.get('selfroles_channel')):
            return await i.response.send_message('Este panel ya no está activo. Usa el nuevo panel.',ephemeral=True)
        await i.response.defer(ephemeral=True)
        try:result=await svc.change_role(i.user,int(cid[len(ROLE_PREFIX):]))
        except ValueError as exc:result=str(exc)
        except discord.HTTPException:result='No pude modificar el rol. Revisa los permisos del bot.'
        await i.followup.send(result,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
    group=bot.tree.get_command('comunidad')
    if group and group.get_command('autoroles') is None and len(group.commands)<25:
        @group.command(name='autoroles',description='Abre la configuración de paneles de autoroles')
        async def autoroles(i:discord.Interaction):
            from nexus_privacy import staff_allowed
            if not i.guild or not staff_allowed(i.user,i.guild):return await i.response.send_message('✦ Pide al equipo del servidor que publique el panel de autoroles.',ephemeral=True)
            await i.response.send_message(f'✦ Los paneles de autoroles se publican desde el dashboard. [Abrir configuración](https://www.nexusforms.lat/server/{i.guild.id}#selfroles)',ephemeral=True)
    return svc
