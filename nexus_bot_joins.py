"""Opt-in Discord bot arrival notices; never interfere with AntiBots enforcement."""
import logging
from datetime import datetime, timezone
import discord
from discord import app_commands
from nexus_ui import NexusEmbed, banner, send_access_denied
from nexus_storage import atomic_json

log = logging.getLogger(__name__)
LOCAL = 'bot_join_channel'
LOCAL_MODE = 'bot_join_mode'
GLOBAL = 'nexus_join_channel'


def can_configure(guild, member):
    return bool(guild and member and (member.id == guild.owner_id or getattr(member.guild_permissions, 'administrator', False)))


def channel_ok(guild, channel, actor=None, *, require_embed=True):
    if not channel or channel.guild.id != guild.id or not guild.me:
        return False
    p = channel.permissions_for(guild.me)
    if not (p.view_channel and p.send_messages and p.attach_files):
        return False
    if require_embed and not p.embed_links:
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


def _plain_embed_text(embed):
    """Convert an embed to a readable Discord message without losing its content."""
    parts = []
    author = getattr(getattr(embed, 'author', None), 'name', None)
    if author:
        parts.append(f"**{author}**")
    if getattr(embed, 'title', None):
        parts.append(f"**{embed.title}**")
    if getattr(embed, 'description', None):
        parts.append(embed.description)
    for field in getattr(embed, 'fields', ()):
        name = getattr(field, 'name', '')
        value = getattr(field, 'value', '')
        if name or value:
            parts.append(f"**{name}:**\n{value}" if name else str(value))
    footer = getattr(getattr(embed, 'footer', None), 'text', None)
    if footer:
        parts.append(f"— {footer}")
    content = "\n\n".join(str(part) for part in parts if part)
    return content[:2000]


def _close_uploads(options):
    for key in ('file',):
        upload = options.get(key)
        if upload is not None:
            try:
                upload.close()
            except Exception:
                pass


def _event_style(embed, bot, guild, event):
    """Styling is optional; a missing/broken style must not suppress the notice."""
    try:
        from nexus_embed_studio import event_style
        event_style(embed, bot, guild, event)
    except Exception:
        log.debug('Bot arrivals: optional event styling unavailable (%s)', event, exc_info=True)
    return embed


def welcome_links_view():
    """Reusable link-only view for the new-server owner welcome DM."""
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label='Abrir dashboard', style=discord.ButtonStyle.link,
                                    url='https://www.nexusforms.lat/dashboard'))
    view.add_item(discord.ui.Button(label='Web oficial', style=discord.ButtonStyle.link,
                                    url='https://www.nexusforms.lat/'))
    view.add_item(discord.ui.Button(label='Soporte', style=discord.ButtonStyle.link,
                                    url='https://discord.gg/PqTxgtysx6'))
    return view


async def send_notice(guild, channel_id, embed, mode="embed", *, view=None):
    if not channel_id:
        return False
    mode = "text" if mode == "text" else "embed"
    try:
        channel = guild.get_channel(int(channel_id))
        if not channel_ok(guild, channel, require_embed=(mode == "embed")):
            log.warning('Bot arrivals: channel unavailable in guild %s', guild.id)
            return False
        # The same welcome GIF is attached in both formats. In text mode Discord
        # renders the uploaded GIF as a normal animated attachment below the text.
        try:
            options = banner(embed, 'welcome')
        except Exception:
            log.warning('Bot arrivals: welcome GIF could not be prepared', exc_info=True)
            options = {}
        kwargs = dict(options)
        kwargs['allowed_mentions'] = discord.AllowedMentions.none()
        if view is not None:
            kwargs['view'] = view
        try:
            if mode == "text":
                await channel.send(content=_plain_embed_text(embed), **kwargs)
            else:
                await channel.send(embed=embed, **kwargs)
        finally:
            _close_uploads(options)
        return True
    except Exception:
        log.warning('Bot arrivals: delivery failed in guild %s', guild.id, exc_info=True)
        return False


async def send_user_notice(user, embed, mode="embed", *, view=None):
    """Send the same branded welcome to a user DM, supporting text and embed."""
    if user is None or not callable(getattr(user, 'send', None)):
        return False
    mode = "text" if mode == "text" else "embed"
    try:
        try:
            options = banner(embed, 'welcome')
        except Exception:
            log.warning('Bot arrivals: welcome GIF could not be prepared for DM', exc_info=True)
            options = {}
        kwargs = dict(options)
        kwargs['allowed_mentions'] = discord.AllowedMentions.none()
        if view is not None:
            kwargs['view'] = view
        try:
            if mode == 'text':
                await user.send(content=_plain_embed_text(embed), **kwargs)
            else:
                await user.send(embed=embed, **kwargs)
        finally:
            _close_uploads(options)
        return True
    except discord.Forbidden:
        log.info('Bot arrivals: owner DM is closed for user %s', getattr(user, 'id', 'unknown'))
        return False
    except discord.HTTPException:
        log.warning('Bot arrivals: owner DM delivery failed for user %s', getattr(user, 'id', 'unknown'), exc_info=True)
        return False
    except Exception:
        log.warning('Bot arrivals: unexpected owner DM failure', exc_info=True)
        return False


def default_member_mode():
    try:
        from nexus_control_center import global_config
        mode = global_config().get('bot_join_mode', 'embed')
    except Exception:
        mode = 'embed'
    return mode if mode in ('embed', 'text') else 'embed'


async def notify_member(bot, member, channel_id, mode=None):
    if not channel_id or not member.bot or member.id == bot.user.id:
        return False
    try:
        selected_mode = mode if mode in ('embed', 'text') else default_member_mode()
        e = arrival_embed(member)
        _event_style(e, bot, member.guild, "evento llegada bot")
        return await send_notice(member.guild, channel_id, e, selected_mode)
    except Exception:
        log.warning('Bot arrivals: could not format notice', exc_info=True)
        return False


def nexus_owner_welcome_embed(bot, guild, owner):
    """Onboarding message delivered privately to the owner of the new guild."""
    display_name = getattr(owner, 'display_name', None) or getattr(owner, 'name', None) or 'propietario'
    e = NexusEmbed(
        title='✦ ¡NexusGuard ya está en tu servidor!',
        description=(
            f'Hola **{text(display_name)}**. Gracias por invitar a **NexusGuard** a '
            f'**{text(guild.name)}**. Tu comunidad ya puede empezar a configurar sus '
            'herramientas de seguridad y administración.'
        ),
        color=0xD4AF37,
        timestamp=datetime.now(timezone.utc),
    )
    e.set_author(name='NEXUSGUARD / WELCOME')
    icon = getattr(guild, 'icon', None) or getattr(getattr(bot, 'user', None), 'display_avatar', None)
    if icon:
        e.set_thumbnail(url=icon.url)
    e.add_field(
        name='Empieza por aquí',
        value=(
            '• **`/centro`** — explora los comandos y herramientas.\n'
            '• **`/dashboard`** — abre el panel de control de tu servidor.\n'
            '• **`/bot unido-en`** — configura avisos cuando entren otros bots.'
        ),
        inline=False,
    )
    e.add_field(
        name='Tu comunidad',
        value=f'**{text(guild.name)}**\nMiembros: {guild.member_count if guild.member_count is not None else "No disponible"}',
        inline=True,
    )
    e.add_field(name='Panel de control', value='[Abrir dashboard](https://www.nexusforms.lat/dashboard)', inline=True)
    e.set_footer(text='Nexus Studios © · Seguridad, control y comunidad')
    return e


async def _joined_guild_owner(bot, guild):
    owner = getattr(guild, 'owner', None) or guild.get_member(guild.owner_id)
    if owner is not None:
        return owner
    try:
        return await bot.fetch_user(guild.owner_id)
    except (discord.HTTPException, AttributeError, TypeError, ValueError):
        return None


async def notify_nexus(bot, guild, configs, *, send_owner_dm=True):
    """Announce a new guild in the global channel and welcome its owner by DM.

    Owner Studio's ``join_mode`` controls both messages. Text mode still attaches
    the same animated welcome GIF. A closed DM never prevents the public notice.
    """
    try:
        from nexus_control_center import global_config
        settings = global_config()
    except Exception:
        settings = {}
    source = configs.get(guild.id, configs.get(str(guild.id), {})) or {}
    join_mode = settings.get('join_mode', source.get('control_join_mode', 'embed'))
    if join_mode not in ('embed', 'text'):
        join_mode = 'embed'

    delivered = False
    owner = None
    if send_owner_dm:
        owner = await _joined_guild_owner(bot, guild)
        if owner is not None:
            try:
                dm_embed = nexus_owner_welcome_embed(bot, guild, owner)
                _event_style(dm_embed, bot, guild, 'evento llegada nexus')
                delivered = await send_user_notice(owner, dm_embed, join_mode, view=welcome_links_view()) or delivered
            except Exception:
                log.warning('Nexus arrivals: could not prepare owner welcome DM', exc_info=True)

    # Public network notice goes to the destination configured by the global owner.
    for gid, cfg in list(configs.items()):
        if not cfg.get(GLOBAL):
            continue
        target = bot.get_guild(int(gid))
        if not target:
            continue
        try:
            from nexus_control_center import owner_destination
            ch = target.get_channel(int(cfg[GLOBAL]))
            target_owner = getattr(target, 'owner', None) or target.get_member(target.owner_id)
            if not owner_destination(target, ch, target_owner):
                continue

            e = nexus_arrival_embed(bot, guild)
            if owner is None:
                owner = await _joined_guild_owner(bot, guild)
            e.add_field(
                name='Propietario',
                value=f'{text(owner) if owner else "No disponible"} · `{guild.owner_id}`',
                inline=False,
            )
            invite = None
            # Sharing an invite is opt-in and only happens in the global owner's private destination.
            exclusive = bool(
                source.get('control_share_invite', False)
                and getattr(target, 'chunked', False)
                and not ch.permissions_for(target.default_role).view_channel
                and all(m.id in (target_owner.id, target.me.id) for m in ch.members)
                and not any(
                    m.id not in (target_owner.id, target.me.id) and m.guild_permissions.administrator
                    for m in target.members
                )
            )
            if exclusive:
                try:
                    if guild.me and guild.me.guild_permissions.manage_guild:
                        invitations = await guild.invites()
                        invite = next((
                            i.url for i in invitations
                            if i.channel and i.channel.permissions_for(guild.default_role).view_channel
                            and not i.temporary and not i.max_uses and not i.max_age
                        ), None)
                except discord.HTTPException:
                    pass
            e.add_field(name='Invitación', value=invite or 'No compartida / no disponible', inline=False)
            _event_style(e, bot, target, 'evento llegada nexus')
            if await send_notice(target, cfg[GLOBAL], e, join_mode, view=welcome_links_view()):
                delivered = True
                break
        except Exception:
            log.warning('Nexus arrivals: could not format public notice', exc_info=True)
    return delivered


def save_channel(configs, get_cfg, filename, gid, channel_id, global_scope=False, *, mode=None, preserve_channel=False):
    # Only the global owner may invoke global_scope (checked in command).
    from copy import deepcopy
    old = deepcopy(configs)
    try:
        cfg = get_cfg(gid)
        if global_scope and channel_id is not None:
            for entry in configs.values():
                entry.pop(GLOBAL, None)
        if not preserve_channel:
            cfg[GLOBAL if global_scope else LOCAL] = channel_id
        if not global_scope and mode is not None:
            if mode == 'global':
                cfg.pop(LOCAL_MODE, None)
            elif mode in ('embed', 'text'):
                cfg[LOCAL_MODE] = mode
            else:
                raise ValueError('Formato de aviso inválido.')
        atomic_json(filename, {str(k): v for k, v in configs.items()})
    except Exception:
        configs.clear()
        configs.update(old)
        raise


def install(bot, get_cfg, all_cfg, filename, invalidate, owner_ids):
    group = app_commands.Group(name='bot', description='Información y avisos de NexusGuard', guild_only=True, default_permissions=discord.Permissions(administrator=True))
    import time
    if not hasattr(bot, '_nexus_started_monotonic'):
        bot._nexus_started_monotonic = time.monotonic()

    @group.command(name='info', description='Muestra el estado, protección, uso, novedades y soporte de NexusGuard')
    async def bot_info(i: discord.Interaction):
        await i.response.defer(ephemeral=False, thinking=True)
        guilds = list(getattr(bot, 'guilds', []))
        members = sum(int(getattr(g, 'member_count', 0) or 0) for g in guilds)
        latency = getattr(bot, 'latency', None)
        latency_ms = round(latency * 1000) if isinstance(latency, (int, float)) and latency == latency and latency >= 0 else None
        uptime = max(0, int(time.monotonic() - bot._nexus_started_monotonic))
        days, rem = divmod(uptime, 86400)
        hours, rem = divmod(rem, 3600)
        mins, secs = divmod(rem, 60)
        uptime_text = (f'{days}d ' if days else '') + f'{hours:02}h {mins:02}m {secs:02}s'
        commands_count = len(bot.tree.get_commands())
        shards = len(getattr(bot, 'shards', {}) or {}) or 1
        protection = 'Activa' if bot.is_ready() else 'Conectando'
        e = NexusEmbed(title='✦ NexusGuard · Centro de información', description='Protección, actividad y enlaces oficiales de NexusGuard.', color=0x168DE2)
        e.add_field(name='🟢 Estado', value=f'**{protection}**\nLatencia: `{latency_ms if latency_ms is not None else "N/D"} ms`\nDisponibilidad: `{uptime_text}`', inline=True)
        e.add_field(name='🛡️ Protección', value=f'**{len(guilds):,}** servidores protegidos\n**{members:,}** miembros aproximados\n**{shards}** shard(s)', inline=True)
        e.add_field(name='📊 Uso', value=f'**{commands_count}** comandos registrados\n**{len(guilds):,}** comunidades conectadas', inline=True)
        e.add_field(name='📰 Novedades', value='Consulta las últimas novedades y avisos desde la web oficial de NexusGuard.', inline=False)
        e.add_field(name='🎫 Soporte', value='Abre un ticket web o contacta con el equipo de soporte.', inline=False)
        e.set_footer(text='NexusGuard · Nexus Studios ©')
        view = discord.ui.View(timeout=180)
        view.add_item(discord.ui.Button(label='Soporte / Tickets', url='https://www.nexusforms.lat/pagos-soporte', emoji='🎫'))
        view.add_item(discord.ui.Button(label='Web oficial', url='https://www.nexusforms.lat/', emoji='🌐'))
        view.add_item(discord.ui.Button(label='Votar por Nexus', url='https://dishublist.com/bots/cmwy3e96w000162vxof6ycvny', emoji='⭐'))
        await i.followup.send(embed=e, view=view, allowed_mentions=discord.AllowedMentions.none())

    async def configure(i, canal, global_scope, mode=None):
        if not can_configure(i.guild, i.user) or (global_scope and i.user.id not in owner_ids):
            return await send_access_denied(i, 'Solo administradores del servidor; el registro global requiere además ser owner de NexusGuard.')
        cfg = get_cfg(i.guild.id)
        preserve_channel = bool(not global_scope and canal is None and mode is not None)
        channel_id = cfg.get(GLOBAL if global_scope else LOCAL) if preserve_channel else (canal.id if canal else None)
        if global_scope and canal is not None:
            from nexus_control_center import owner_destination
            if not owner_destination(i.guild, canal, i.user):
                return await i.response.send_message("Selecciona un canal accesible de tu servidor.", ephemeral=True)
        effective_mode = 'embed'
        if not global_scope:
            if mode in ('embed', 'text'):
                effective_mode = mode
            elif mode == 'global':
                effective_mode = default_member_mode()
            elif mode is None:
                stored_mode = cfg.get(LOCAL_MODE)
                effective_mode = stored_mode if stored_mode in ('embed', 'text') else default_member_mode()
        target_channel = canal
        if target_channel is None and channel_id:
            try:
                target_channel = i.guild.get_channel(int(channel_id))
            except (TypeError, ValueError):
                target_channel = None
            if preserve_channel and target_channel is None:
                return await i.response.send_message('El canal guardado ya no está disponible. Selecciona uno nuevo para mantener activos los avisos.', ephemeral=True)
        if target_channel is not None and not channel_ok(i.guild, target_channel, i.user, require_embed=(effective_mode == 'embed')):
            needed = 'mensajes, archivos y embeds' if effective_mode == 'embed' else 'mensajes y archivos'
            return await i.response.send_message(f'El canal debe ser visible y permitir enviar {needed}.', ephemeral=True)
        try:
            save_channel(all_cfg(), get_cfg, filename, i.guild.id, channel_id, global_scope,
                         mode=mode if not global_scope else None, preserve_channel=preserve_channel)
            invalidate(i.guild.id)
        except Exception:
            log.exception('Bot arrivals: unable to save settings')
            return await i.response.send_message('No se pudo guardar la configuración. Intenta nuevamente.', ephemeral=True)
        if global_scope:
            title = '✦ Avisos de entrada activados' if canal else '✦ Avisos de entrada desactivados'
            subject = 'NexusGuard en nuevos servidores'
            detail = f'Canal de destino: {canal.mention}\nLos próximos ingresos tendrán una ficha animada.' if canal else 'Ya no se enviarán avisos de este tipo desde esta configuración.'
        elif preserve_channel and not channel_id:
            title = '✦ Formato guardado'
            subject = 'Avisos de bots que se incorporen a este servidor'
            detail = 'La preferencia quedó guardada. Configura un canal para empezar a recibir avisos.'
        elif channel_id:
            title = '✦ Avisos de entrada configurados'
            subject = 'Bots que se incorporen a este servidor'
            selected = 'Heredar Owner Studio' if mode == 'global' else ('Texto normal' if effective_mode == 'text' else 'Embed')
            detail = f'Canal de destino: <#{channel_id}>\nFormato: **{selected}**\nEl GIF animado se conserva en ambos formatos.'
        else:
            title = '✦ Avisos de entrada desactivados'
            subject = 'Bots que se incorporen a este servidor'
            detail = 'Ya no se enviarán avisos de este tipo desde esta configuración.'
        e = NexusEmbed(title=title, description=f'**{subject}**\n{detail}', color=0xD4AF37)
        e.set_author(name='NEXUSGUARD / BOT ARRIVALS')
        e.set_footer(text='Nexus Studios © · Configuración privada')
        options = {}
        if channel_ok(i.guild, i.channel):
            try:
                options = banner(e, 'welcome')
            except Exception:
                log.warning('Bot arrivals: setup confirmation GIF unavailable', exc_info=True)
        try:
            await i.response.send_message(embed=e, ephemeral=True, allowed_mentions=discord.AllowedMentions.none(), **options)
        finally:
            _close_uploads(options)

    @group.command(name='unido-en', description='Configura el canal y formato de avisos cuando entra un bot')
    @app_commands.describe(
        canal='Canal de avisos. Si solo cambias formato, deja este campo vacío; omite ambos para desactivar.',
        formato='Embed, texto normal o heredar el formato predeterminado de Owner Studio.'
    )
    @app_commands.choices(formato=[
        app_commands.Choice(name='Heredar Owner Studio', value='global'),
        app_commands.Choice(name='Embed', value='embed'),
        app_commands.Choice(name='Texto normal', value='text'),
    ])
    async def local(i: discord.Interaction, canal: discord.TextChannel | None = None,
                    formato: app_commands.Choice[str] | None = None):
        await configure(i, canal, False, formato.value if formato else None)

    @group.command(name='nexus-unido-en', description='Owner global: canal de avisos cuando NexusGuard entra en otro servidor')
    @app_commands.describe(canal='Canal de registro global; omite para desactivar este destino')
    async def global_join(i: discord.Interaction, canal: discord.TextChannel | None = None):
        await configure(i, canal, True)

    bot.tree.add_command(group)
    return group
