"""Opt-in Discord bot arrival notices; never interfere with AntiBots enforcement."""
import logging
from datetime import datetime, timezone
import discord
from discord import app_commands
from nexus_ui import NexusEmbed, banner, send_access_denied
from nexus_storage import atomic_json

log = logging.getLogger(__name__)
LOCAL = 'bot_join_channel'
GLOBAL = 'nexus_join_channel'


def can_configure(guild, member):
    return bool(guild and member and (member.id == guild.owner_id or getattr(member.guild_permissions, 'administrator', False)))


def channel_ok(guild, channel, actor=None):
    if not channel or channel.guild.id != guild.id or not guild.me:
        return False
    p = channel.permissions_for(guild.me)
    if not (p.view_channel and p.send_messages and p.embed_links and p.attach_files):
        return False
    return actor is None or channel.permissions_for(actor).view_channel


def text(value):
    return discord.utils.escape_markdown(str(value))[:200]


def arrival_embed(member):
    guild = member.guild
    e = NexusEmbed(title='✦ Nuevo bot en la comunidad', description=f'**{text(member.display_name)}** se ha unido a **{text(guild.name)}**.\n> Registro de incorporación · Bot Join Monitor', color=0xD4AF37, timestamp=datetime.now(timezone.utc))
    e.set_author(name='NEXUSGUARD / BOT ARRIVALS')
    e.set_thumbnail(url=member.display_avatar.url)
    e.add_field(name='Aplicación', value=f'{text(member.name)}\n`{member.id}`', inline=True)
    e.add_field(name='Verificación', value='Verificado por Discord' if member.public_flags.verified_bot else 'Sin insignia de verificación', inline=True)
    e.add_field(name='Comunidad', value=f'{text(guild.name)}\n`{guild.id}`', inline=False)
    e.add_field(name='Cuenta creada', value=discord.utils.format_dt(member.created_at,'D'), inline=True)
    e.set_footer(text='Nexus Studios © · Entrada registrada; no implica autorización de AntiBots')
    return e


def nexus_arrival_embed(bot, guild):
    e = NexusEmbed(title='✦ Una nueva comunidad Nexus', description=f'**NexusGuard** se ha unido a **{text(guild.name)}**.\n> Registro de incorporación · Nexus Network', color=0xD4AF37, timestamp=datetime.now(timezone.utc))
    e.set_author(name='NEXUSGUARD / NETWORK ARRIVALS')
    icon = guild.icon or bot.user.display_avatar
    e.set_thumbnail(url=icon.url)
    e.add_field(name='Servidor', value=f'{text(guild.name)}\n`{guild.id}`', inline=False)
    e.add_field(name='Miembros', value=str(guild.member_count) if guild.member_count is not None else 'No disponible', inline=True)
    e.add_field(name='Servidores de NexusGuard', value=str(len(bot.guilds)), inline=True)
    e.set_footer(text='Nexus Studios © · Registro de incorporación')
    return e


async def send_notice(guild, channel_id, embed, mode="embed"):
    if not channel_id:
        return False
    try:
        channel = guild.get_channel(int(channel_id))
        if not channel_ok(guild, channel):
            log.warning('Bot arrivals: channel unavailable in guild %s', guild.id)
            return False
        options = banner(embed, 'welcome')
        try:
            if mode=="text":
                body="\n".join([f"**{embed.title}**",embed.description or "",*(f"**{f.name}:** {f.value}" for f in embed.fields)])
                await channel.send(content=body[:2000],allowed_mentions=discord.AllowedMentions.none(),**options)
            else:await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none(), **options)
        finally:
            if 'file' in options: options['file'].close()
        return True
    except Exception:
        log.warning('Bot arrivals: delivery failed in guild %s', guild.id, exc_info=True)
        return False


async def notify_member(bot, member, channel_id):
    if not channel_id or not member.bot or member.id == bot.user.id:
        return False
    try:
        e=arrival_embed(member)
        from nexus_embed_studio import event_style
        event_style(e,bot,member.guild,"evento llegada bot")
        return await send_notice(member.guild, channel_id, e)
    except Exception:
        log.warning('Bot arrivals: could not format notice', exc_info=True)
        return False


async def notify_nexus(bot, guild, configs):
    for gid, cfg in list(configs.items()):
        if not cfg.get(GLOBAL): continue
        target = bot.get_guild(int(gid))
        if target:
            try:
                from nexus_control_center import owner_destination
                ch=target.get_channel(int(cfg[GLOBAL]))
                target_owner=getattr(target,'owner',None) or target.get_member(target.owner_id)
                if not owner_destination(target,ch,target_owner):continue
                e=nexus_arrival_embed(bot,guild)
                owner=guild.owner or guild.get_member(guild.owner_id)
                if owner is None:
                    try:owner=await bot.fetch_user(guild.owner_id)
                    except (discord.HTTPException,AttributeError):pass
                e.add_field(name='Propietario',value=f'{text(owner) if owner else "No disponible"} · `{guild.owner_id}`',inline=False)
                source=configs.get(guild.id,configs.get(str(guild.id),{}))
                from nexus_control_center import global_config
                join_mode=global_config().get('join_mode',source.get('control_join_mode','embed'))
                invite=None
                # Existing opt-in authorizes sharing with the global owner, not everyone who can see a shared destination.
                exclusive=bool(getattr(target,'chunked',False) and not ch.permissions_for(target.default_role).view_channel and all(m.id in (target_owner.id,target.me.id) for m in ch.members) and not any(m.id not in (target_owner.id,target.me.id) and m.guild_permissions.administrator for m in target.members)) if source.get('control_share_invite',False) else False
                if exclusive:
                    try:
                        if guild.me and guild.me.guild_permissions.manage_guild:
                            invitations=await guild.invites()
                            invite=next((i.url for i in invitations if i.channel and i.channel.permissions_for(guild.default_role).view_channel and not i.temporary and not i.max_uses and not i.max_age),None)
                    except discord.HTTPException:pass
                e.add_field(name='Invitación',value=invite or 'No compartida / no disponible',inline=False)
                from nexus_embed_studio import event_style
                event_style(e,bot,target,'evento llegada nexus')
                if await send_notice(target, cfg[GLOBAL], e,join_mode):return True
            except Exception:
                log.warning('Nexus arrivals: could not format notice', exc_info=True)
    return False


def save_channel(configs, get_cfg, filename, gid, channel_id, global_scope=False):
    # Only the global owner may invoke global_scope (checked in command).
    from copy import deepcopy
    old = deepcopy(configs)
    try:
        cfg = get_cfg(gid)
        if global_scope and channel_id is not None:
            for entry in configs.values(): entry.pop(GLOBAL, None)
        cfg[GLOBAL if global_scope else LOCAL] = channel_id
        atomic_json(filename, {str(k): v for k, v in configs.items()})
    except Exception:
        configs.clear(); configs.update(old)
        raise


def install(bot, get_cfg, all_cfg, filename, invalidate, owner_ids):
    group = app_commands.Group(name='bot', description='Configura avisos de llegada de bots', guild_only=True, default_permissions=discord.Permissions(administrator=True))

    async def configure(i, canal, global_scope):
        if not can_configure(i.guild, i.user) or (global_scope and i.user.id not in owner_ids):
            return await send_access_denied(i, 'Solo administradores del servidor; el registro global requiere además ser owner de NexusGuard.')
        if global_scope and canal is not None:
            from nexus_control_center import owner_destination
            if not owner_destination(i.guild,canal,i.user):return await i.response.send_message("Selecciona un canal accesible de tu servidor.",ephemeral=True)
        if canal is not None and not channel_ok(i.guild, canal, i.user):
            return await i.response.send_message('Selecciona un canal visible donde NexusGuard pueda enviar mensajes, embeds y archivos.', ephemeral=True)
        try:
            save_channel(all_cfg(), get_cfg, filename, i.guild.id, canal.id if canal else None, global_scope)
            invalidate(i.guild.id)
        except Exception:
            log.exception('Bot arrivals: unable to save settings')
            return await i.response.send_message('No se pudo guardar la configuración. Intenta nuevamente.', ephemeral=True)
        title = '✦ Avisos de entrada activados' if canal else '✦ Avisos de entrada desactivados'
        subject = 'NexusGuard en nuevos servidores' if global_scope else 'Bots que se incorporen a este servidor'
        e = NexusEmbed(title=title, description=f'**{subject}**\n' + (f'Canal de destino: {canal.mention}\nLos próximos ingresos tendrán una ficha animada.' if canal else 'Ya no se enviarán avisos de este tipo desde esta configuración.'), color=0xD4AF37)
        e.set_author(name='NEXUSGUARD / BOT ARRIVALS')
        e.set_footer(text='Nexus Studios © · Configuración privada')
        options = banner(e,'welcome') if channel_ok(i.guild,i.channel) else {}
        try:
            await i.response.send_message(embed=e, ephemeral=True, allowed_mentions=discord.AllowedMentions.none(), **options)
        finally:
            if 'file' in options: options['file'].close()

    @group.command(name='unido-en', description='Canal de avisos de bots que entran al servidor; vacío para desactivar')
    @app_commands.describe(canal='Canal de texto para los avisos; omite para desactivar')
    async def local(i: discord.Interaction, canal: discord.TextChannel | None = None):
        await configure(i, canal, False)

    @group.command(name='nexus-unido-en', description='Owner global: canal de avisos cuando NexusGuard entra en otro servidor')
    @app_commands.describe(canal='Canal de registro global; omite para desactivar este destino')
    async def global_join(i: discord.Interaction, canal: discord.TextChannel | None = None):
        await configure(i, canal, True)

    bot.tree.add_command(group)
    return group
