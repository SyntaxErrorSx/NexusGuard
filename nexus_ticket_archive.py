"""V12 ticket archive: persist channel IDs, archive before deletion, restart-safe inactivity."""
import asyncio
import io
import logging
import re
from datetime import datetime, timezone

LOG = logging.getLogger(__name__)
MAX_MESSAGES = 3000
MAX_BYTES = 7 * 1024 * 1024
TOPIC = re.compile(r'Nexus Ticket:(\d+)')


def owner_id(channel):
    m = TOPIC.fullmatch(getattr(channel, 'topic', '') or '')
    return int(m.group(1)) if m else None


def settings(raw):
    try: minutes = int(raw.get('auto_close_minutes', 0))
    except (ValueError, TypeError): minutes = 0
    return {'transcripts': raw.get('transcripts') or '', 'auto_close_minutes': minutes if minutes == 0 or 5 <= minutes <= 10080 else 0}


def validate_minutes(value):
    if isinstance(value, bool) or not str(value).isdigit(): raise ValueError('Minutos inválidos.')
    n = int(value)
    if n != 0 and not 5 <= n <= 10080: raise ValueError('Usa 0 (desactivado) o entre 5 y 10080 minutos.')
    return n


def is_ticket(channel, guild):
    import discord
    return (isinstance(channel, discord.TextChannel) and channel.guild.id == guild.id and owner_id(channel) is not None
            and not channel.permissions_for(guild.default_role).view_channel)


def archive_destination(guild, cid, actor=None):
    from nexus_audit_logs import staff_channel
    try: c = guild.get_channel(int(cid))
    except (ValueError, TypeError): return None
    return c if staff_channel(guild,c,actor) and not owner_id(c) else None


async def transcript(channel):
    # Plain text, chronological order, no downloading attachments or resolving URLs.
    lines = [f'NEXUSGUARD / TICKET ARCHIVE\nServidor: {channel.guild.name} ({channel.guild.id})\nCanal: {channel.name} ({channel.id})\nSolicitante: {owner_id(channel)}\nExportado UTC: {datetime.now(timezone.utc).isoformat()}\n']
    count = 0
    async for m in channel.history(limit=MAX_MESSAGES+1, oldest_first=True):
        count += 1
        if count > MAX_MESSAGES: raise ValueError('Ticket supera 3000 mensajes; exporta manualmente antes de cerrar.')
        lines.append(f'[{m.created_at.isoformat()}] {m.author} ({m.author.id}) · mensaje {m.id}\n{m.content or "[Sin texto]"}')
        for a in m.attachments: lines.append(f'  Adjunto: {a.filename} ({a.size} bytes) · {a.url}')
        for e in m.embeds:
            lines.append(f'  Embed: {e.title or ""}\n{e.description or ""}')
            lines.extend(f'    {f.name}: {f.value}' for f in e.fields)
        for s in getattr(m,'stickers',[]):lines.append(f'  Sticker: {s.name} ({s.id})')
    data='\n'.join(lines).encode('utf-8')
    if len(data)>MAX_BYTES: raise ValueError('Transcripción demasiado grande; exporta manualmente antes de cerrar.')
    return data


async def latest_message_id(channel):
    async for m in channel.history(limit=1): return m.id
    return None


async def last_activity(channel):
    # Count human messages only. Query Discord, not an in-memory timestamp.
    async for m in channel.history(limit=100):
        if not m.author.bot: return m.created_at
    # Conservatively use the newest message if all recent messages are automated.
    async for m in channel.history(limit=1): return m.created_at
    return channel.created_at


def expired(last, minutes, now=None):
    return bool(minutes and ((now or datetime.now(timezone.utc))-last).total_seconds() >= minutes*60)


def remember(bot, guild, channel):
    from nexus_v12 import save_cfg
    cfg=bot.v12_get_cfg(guild.id); ids=cfg.setdefault('v12_open_tickets',{})
    ids[str(channel.id)]=str(owner_id(channel));save_cfg(bot,guild,cfg)


async def close_ticket(bot, channel, actor=None, automatic=False):
    import discord
    from nexus_privacy import staff_allowed
    from nexus_v12 import save_cfg
    guild=channel.guild
    async with bot.v12_ticket_lock:
        if not is_ticket(channel,guild): raise ValueError('No es un ticket privado de NexusGuard.')
        uid=owner_id(channel)
        if not automatic and (actor is None or not (actor.id==uid or staff_allowed(actor,guild))): raise PermissionError('No autorizado.')
        cfg=bot.v12_get_cfg(guild.id); s=settings(cfg.get('v12_tickets',{})); ids=cfg.setdefault('v12_open_tickets',{})
        if automatic:
            if ids.get(str(channel.id))!=str(uid) or not expired(await last_activity(channel),s['auto_close_minutes']): return False
        dest=archive_destination(guild,s['transcripts'])
        if not dest or dest.id==channel.id: raise ValueError('Configura un canal privado de transcripciones en Ticket Studio. El ticket sigue abierto.')
        # Do not overwrite permissions. Check the cached last message before and after archive;
        # new traffic aborts the deletion instead of discarding a known newer message.
        before=channel.last_message_id; latest=await latest_message_id(channel)
        data=await transcript(channel)
        if not is_ticket(channel,guild) or not archive_destination(guild,dest.id): raise ValueError('Los permisos cambiaron; no se cerró el ticket.')
        if channel.last_message_id!=before or await latest_message_id(channel)!=latest: raise ValueError('Llegaron mensajes nuevos; vuelve a intentar el cierre.')
        e=discord.Embed(title='✦ Ticket archivado',description=f'Canal: `{channel.name}`\nSolicitante: `{uid}`\nCierre: '+('Por inactividad' if automatic else f'Manual · {actor.id}'),color=0xD4AF37,timestamp=datetime.now(timezone.utc))
        e.set_footer(text='Nexus Studios © · Archivo privado de soporte');e.set_image(url='https://crimsonguard.onrender.com/studio/banner/tickets_v12')
        f=discord.File(io.BytesIO(data),filename=f'ticket-{channel.id}.txt')
        try: await dest.send(embed=e,file=f,allowed_mentions=discord.AllowedMentions.none())
        finally:f.close()
        if channel.last_message_id!=before or await latest_message_id(channel)!=latest: raise ValueError('Se archivó una copia, pero hubo mensajes nuevos. El canal sigue abierto.')
        await channel.delete(reason='NexusGuard: transcript archived; '+('inactivity' if automatic else f'closed by {actor.id}'))
        ids.pop(str(channel.id),None);save_cfg(bot,guild,cfg)
        return True


async def monitor(bot):
    await bot.wait_until_ready()
    while not bot.is_closed():
        if getattr(bot,'nexus_initialized',False):
            for guild in list(bot.guilds):
                cfg=bot.v12_get_cfg(guild.id);s=settings(cfg.get('v12_tickets',{}))
                if not s['auto_close_minutes'] or not archive_destination(guild,s['transcripts']):continue
                # Only tickets explicitly registered when created; never guess from channel names.
                for cid,uid in list(cfg.get('v12_open_tickets',{}).items()):
                    try:
                        c=guild.get_channel(int(cid))
                        if c and is_ticket(c,guild) and str(owner_id(c))==str(uid):await close_ticket(bot,c,automatic=True)
                        elif not c:
                            from nexus_v12 import save_cfg
                            cfg['v12_open_tickets'].pop(cid,None);save_cfg(bot,guild,cfg)
                    except Exception as exc:LOG.warning('Ticket autocierre no completado guild=%s channel=%s (%s)',guild.id,cid,type(exc).__name__)
                    await asyncio.sleep(.2)
        await asyncio.sleep(60)
