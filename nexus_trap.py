"""Opt-in, guild-scoped honeypot. A visible warning must exist before enforcement."""
import asyncio
import logging
import time
import os
from collections import defaultdict, OrderedDict
from datetime import datetime, timezone
from urllib.parse import urlsplit

import discord
from discord import app_commands
from nexus_storage import atomic_json
from nexus_ui import NexusEmbed, banner, send_access_denied

log = logging.getLogger(__name__)
CHANNEL = 'trap_channel'
NOTICE = 'trap_notice_id'
_locks = defaultdict(asyncio.Lock)
_recent = OrderedDict()  # suppress duplicate queued messages after a confirmed ban
ORIGIN = 'https://www.nexusforms.lat'


def support_url():
    url = 'https://discord.gg/XmuCeFAKdy'
    try:
        p = urlsplit(url)
        if p.scheme == 'https' and p.hostname and not p.username and not p.password:
            return url
    except ValueError:
        pass
    return None


def links(*, guild=None, support=False):
    view = discord.ui.View(timeout=None)
    if guild is not None:
        view.add_item(discord.ui.Button(label='Abrir dashboard', emoji='🛡️', url=f'{ORIGIN}/server/{guild.id}'))
    if support:
        url = support_url()
        view.add_item(discord.ui.Button(label='Hablar con soporte' if url else 'Web de NexusGuard', emoji='🎫', url=url or ORIGIN))
    return view


def can_configure(guild, actor):
    return bool(guild and actor and (actor.id == guild.owner_id or actor.guild_permissions.administrator))


def check_channel(guild, channel, actor):
    if not isinstance(channel, discord.TextChannel) or channel.guild.id != guild.id or not guild.me:
        raise ValueError('Selecciona un canal de texto de este servidor.')
    if not can_configure(guild, actor):
        raise PermissionError('Solo administradores y el propietario del servidor.')
    bp = channel.permissions_for(guild.me)
    ap = channel.permissions_for(actor)
    if not (bp.view_channel and bp.send_messages and bp.embed_links and bp.attach_files and bp.read_message_history and (getattr(bp, "pin_messages", False) or bp.manage_messages) and guild.me.guild_permissions.ban_members and ap.view_channel):
        raise ValueError('El bot necesita ver el canal, enviar mensajes, adjuntar archivos, leer historial, fijar mensajes y banear miembros.')
    # A honeypot must not silently replace an existing conversation channel.
    if channel.id == getattr(guild.system_channel, 'id', None) or channel.id == getattr(guild.rules_channel, 'id', None):
        raise ValueError('Usa un canal dedicado, no el canal de sistema o reglas.')


def warning_embed():
    e = NexusEmbed(title='⚠ CANAL TRAMPA · NO ESCRIBIR', description='**Este canal es una trampa de seguridad. No envíes mensajes aquí.**\n\nCualquier miembro no exento que escriba será baneado automáticamente de este servidor, incluso si lo hace jugando.\n\n> Esta medida ayuda a detectar spam de cuentas comprometidas, pero escribir aquí no demuestra que una cuenta haya sido hackeada.\n\nSi necesitas ayuda, utiliza el canal de soporte de la comunidad.', color=0xE4B758)
    e.set_author(name='NEXUSGUARD / HONEYPOT DEFENSE')
    e.set_footer(text='Nexus Studios © · NO ESCRIBIR / DO NOT SEND MESSAGES')
    e.add_field(name='English warning', value='Do not send messages here. Non-exempt members will be automatically banned from this server, even as a joke.', inline=False)
    return e


async def send_banner(destination, e, kind, mode='embed', **kwargs):
    opts = banner(e, kind)
    try:
        if mode == 'text':
            image_url = getattr(getattr(e, 'image', None), 'url', None)
            content = f'**{e.title or "CANAL TRAMPA"}**\n{e.description or "No escribas en este canal."}'
            if image_url and not str(image_url).startswith('attachment://'): content += '\n' + str(image_url)
            return await destination.send(content[:2000], allowed_mentions=discord.AllowedMentions.none(), **opts, **kwargs)
        return await destination.send(embed=e, allowed_mentions=discord.AllowedMentions.none(), **opts, **kwargs)
    finally:
        if 'file' in opts:
            opts['file'].close()


async def configure(bot, guild, actor, channel, cfg, all_cfg, filename, invalidate):
    """Publish + pin before saving. On any error retain the previous configuration."""
    if not can_configure(guild, actor):
        raise PermissionError('Solo administradores y el propietario del servidor.')
    async with _locks[guild.id]:
        old = (cfg.get(CHANNEL), cfg.get(NOTICE))
        message = None
        if channel is not None:
            check_channel(guild, channel, actor)
            message = await send_banner(channel, warning_embed(), 'trap', mode=cfg.get('trap_mode', 'embed'))
            try:
                await message.pin(reason='NexusGuard: advertencia de canal trampa')
            except discord.HTTPException:
                try: await message.delete()
                except discord.HTTPException: pass
                raise ValueError('No se pudo fijar la advertencia; no se activó el canal trampa.') from None
        cfg[CHANNEL] = channel.id if channel else None
        cfg[NOTICE] = message.id if message else None
        try:
            atomic_json(filename, {str(k): v for k, v in all_cfg().items()})
        except Exception:
            cfg[CHANNEL], cfg[NOTICE] = old
            if message:
                try: await message.delete()
                except discord.HTTPException: pass
            raise
        invalidate(guild.id)
        # Remove only our previous warning, never other users' messages.
        if old[0] and old[1] and old[1] != cfg[NOTICE]:
            try:
                previous = guild.get_channel(int(old[0]))
                if previous:
                    m = await previous.fetch_message(int(old[1]))
                    if m.author.id == bot.user.id:
                        await m.delete()
            except (discord.HTTPException, ValueError, TypeError):
                log.warning('Trap: previous warning could not be removed in guild %s', guild.id)
        return cfg[CHANNEL]


def exempt(guild, member, owner_ids):
    p = getattr(member, "guild_permissions", None)
    if p is None: return True
    return bool(member.bot or member.id == guild.owner_id or member.id in owner_ids or p.administrator or p.manage_guild or p.ban_members or p.manage_messages)


def detected_embed(member, guild):
    e = NexusEmbed(title='✦ DETECTED · Acceso revocado', description=f'Has sido baneado de **{discord.utils.escape_markdown(guild.name)}** por escribir en un canal trampa que estaba señalizado.\n\n**¿Fue un error, una broma o crees que alguien accedió a tu cuenta?** Puedes contactar con soporte y solicitar una revisión. Esta acción no demuestra que tu cuenta esté comprometida.\n\n> Si sospechas de un acceso ajeno, cambia tu contraseña y revisa tus sesiones.', color=0xB93346, timestamp=datetime.now(timezone.utc))
    e.set_author(name='NEXUSGUARD / THREAT DETECTION')
    e.set_thumbnail(url=member.display_avatar.url)
    e.add_field(name='Servidor', value=f'{discord.utils.escape_markdown(guild.name)}\n`{guild.id}`', inline=True)
    e.add_field(name='Acción', value='Ban del servidor', inline=True)
    e.add_field(name='Motivo', value='Mensaje en canal trampa', inline=False)
    e.set_footer(text='Nexus Studios © · Derecho a solicitar revisión')
    return e


async def handle_message(bot, message, cfg, owner_ids, audit=None):
    """Return True if consumed. Never ban a protected member or without a live warning."""
    guild, member = message.guild, message.author
    if not guild or message.webhook_id or member.bot or message.type not in (discord.MessageType.default, discord.MessageType.reply) or cfg.get(CHANNEL) != message.channel.id:
        return False
    from nexus_control_center import exempt as guild_exempt
    if exempt(guild, member, owner_ids) or guild_exempt(member,cfg):
        return False
    async with _locks[guild.id]:
        if cfg.get(CHANNEL) != message.channel.id:
            return False
        key = (guild.id, member.id)
        now = time.monotonic()
        while _recent and next(iter(_recent.values())) <= now - 20:
            _recent.popitem(last=False)
        if key in _recent: return True
        notice = cfg.get(NOTICE)
        if not notice or message.id <= int(notice) or not guild.me or not guild.me.guild_permissions.ban_members or guild.me.top_role <= member.top_role:
            return False
        try:
            warning = await message.channel.fetch_message(int(notice))
            if warning.author.id != bot.user.id or not warning.pinned or not (('CANAL TRAMPA' in (warning.embeds[0].title or '')) if warning.embeds else ('CANAL TRAMPA' in (warning.content or ''))):
                return False
            # Do not punish members unable to read the warning.
            p = message.channel.permissions_for(member)
            if not p.view_channel or not p.read_message_history:
                return False
            await guild.ban(member, reason='NexusGuard: mensaje en canal trampa señalizado', delete_message_seconds=0)
            _recent[key] = time.monotonic()
            if len(_recent) > 4096: _recent.popitem(last=False)
        except discord.HTTPException:
            log.warning('Trap: warning unavailable or ban rejected in guild %s', guild.id)
            return False
    # Discord confirmed the ban. DMs and logging are best effort, never alter the result.
    try:
        e=detected_embed(member,guild)
        if cfg.get('trap_dm_title'):e.title=cfg['trap_dm_title'][:100]
        if cfg.get('trap_dm_body'):e.description=(e.description+'\n\n'+cfg['trap_dm_body'])[:4096]
        from nexus_event_studio import apply
        apply(e,guild,'notice_trap',bot=bot)
        if cfg.get('trap_dm_upload'):
            from nexus_embed_studio import uploaded_banner
            await member.send(embed=e,view=links(support=True),allowed_mentions=discord.AllowedMentions.none(),**uploaded_banner(e,cfg['trap_dm_upload']))
        elif cfg.get('trap_dm_banner'):
            e.set_image(url=cfg['trap_dm_banner']);await member.send(embed=e,view=links(support=True),allowed_mentions=discord.AllowedMentions.none())
        else:await send_banner(member,e,'detected',view=links(support=True))
    except discord.HTTPException:
        log.info('Trap: DM unavailable for member %s in guild %s', member.id, guild.id)
    if audit:
        try:
            await audit(bot, guild, 'Canal trampa · Ban', f'Usuario: `{member.id}` · Canal: `{message.channel.id}`\nMotivo: mensaje en canal trampa señalizado.', color=0xB93346, miembro=member)
        except Exception:
            log.exception('Trap: audit failed in guild %s', guild.id)
    return True


def install(bot, get_cfg, all_cfg, filename, invalidate):
    group = bot.tree.get_command('bot')
    @group.command(name='canal-trampa', description='Configura el canal trampa; omite el canal para desactivar')
    @app_commands.describe(canal='Canal dedicado con aviso de ban; omite para desactivar', confirmar='Confirma que los miembros serán baneados automáticamente')
    async def trap(i: discord.Interaction, canal: discord.TextChannel | None = None, confirmar: bool = False):
        if not can_configure(i.guild, i.user):
            return await send_access_denied(i)
        if canal is not None and not confirmar:
            return await i.response.send_message('Para activar, selecciona un canal dedicado y confirmar:True. Se baneará a miembros no exentos que escriban allí.', ephemeral=True)
        await i.response.defer(ephemeral=True)
        try:
            await configure(bot, i.guild, i.user, canal, get_cfg(i.guild.id), all_cfg, filename, invalidate)
        except (ValueError, PermissionError) as exc:
            return await i.followup.send(str(exc), ephemeral=True)
        except (discord.HTTPException, OSError):
            return await i.followup.send('No se pudo configurar el canal. Revisa los permisos del bot y vuelve a intentar.', ephemeral=True)
        e = NexusEmbed(title='✦ Canal trampa activado' if canal else '✦ Canal trampa desactivado', description=(f'Advertencia publicada y fijada en {canal.mention}.\nLos miembros no exentos que escriban serán baneados.' if canal else 'El canal ya no aplica sanciones de esta función.'),color=0xD4AF37)
        await send_banner(i.followup, e, 'trap', ephemeral=True, view=links(guild=i.guild))
    return trap
