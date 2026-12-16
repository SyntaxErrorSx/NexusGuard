"""V12 ticket archive: persist channel IDs, archive before deletion, restart-safe inactivity."""
import asyncio
import io
import logging
import re
from datetime import datetime, timezone

LOG = logging.getLogger(__name__)
MAX_MESSAGES = 3000
MAX_BYTES = 7 * 1024 * 1024
TOPIC = re.compile(r'^Nexus Ticket:(?P<owner>\d+)(?:;case=(?P<case>\d+))?(?:;claimed=(?P<claimed>\d+))?$')


def ticket_meta(channel):
    m = TOPIC.fullmatch(getattr(channel, 'topic', '') or '')
    if not m:
        return None
    return {
        'owner_id': int(m.group('owner')),
        'case': int(m.group('case')) if m.group('case') else None,
        'claimed_by': int(m.group('claimed')) if m.group('claimed') else None,
    }


def owner_id(channel):
    meta = ticket_meta(channel)
    return meta['owner_id'] if meta else None


def case_number(channel):
    meta = ticket_meta(channel)
    return meta['case'] if meta else None


def claimed_by(channel):
    meta = ticket_meta(channel)
    return meta['claimed_by'] if meta else None


def build_topic(owner, case=None, claimed=None):
    topic = f'Nexus Ticket:{int(owner)}'
    if case is not None:
        topic += f';case={int(case)}'
    if claimed is not None:
        topic += f';claimed={int(claimed)}'
    return topic


def ticket_staff(actor, guild, cfg=None):
    if actor is None or guild is None:
        return False
    from nexus_privacy import staff_allowed
    if staff_allowed(actor, guild):
        return True
    raw = (cfg or {}).get('v12_tickets', {})
    role_id = str(raw.get('role') or '')
    return bool(role_id and any(str(getattr(role, 'id', '')) == role_id for role in getattr(actor, 'roles', ())))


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
    lines = [f'NEXUSGUARD / TICKET ARCHIVE\nServidor: {channel.guild.name} ({channel.guild.id})\nCanal: {channel.name} ({channel.id})\nCaso: {case_number(channel) or "anterior"}\nSolicitante: {owner_id(channel)}\nAtendido por: {claimed_by(channel) or "Sin asignar"}\nExportado UTC: {datetime.now(timezone.utc).isoformat()}\n']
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


async def _send_review(bot, guild, channel, cfg, review):
    import discord
    raw = cfg.get('v12_tickets', {})
    cid = str(raw.get('reviews_channel') or '')
    if not cid:
        return False
    sent_rows = cfg.setdefault('v12_ticket_reviews_sent', {})
    key = str(channel.id)
    if key in sent_rows:
        return True
    try:
        target = guild.get_channel(int(cid))
    except (TypeError, ValueError):
        return False
    if not isinstance(target, discord.TextChannel) or not guild.me:
        return False
    perms = target.permissions_for(guild.me)
    if not perms.view_channel or not perms.send_messages:
        return False

    rating = int(review.get('rating', 0))
    if rating not in range(1, 6):
        raise ValueError('La valoración debe ser de 1 a 5 estrellas.')
    comment = str(review.get('comment') or '').strip()[:1000]
    case = case_number(channel)
    assigned = claimed_by(channel)
    owner = owner_id(channel)
    fmt = raw.get('reviews_format', 'embed')
    if fmt not in ('embed', 'text'):
        fmt = 'embed'
    stars = '⭐' * rating + '☆' * (5 - rating)
    safe_comment = discord.utils.escape_markdown(comment) if comment else 'Sin comentario.'
    if fmt == 'text':
        attended = f'<@{assigned}>' if assigned else 'Sin asignar'
        safe_guild = discord.utils.escape_markdown(guild.name)
        safe_channel = discord.utils.escape_markdown(channel.name)
        content = '\n'.join((
            '✦  NEXUSGUARD · EXPERIENCIA DE SOPORTE',
            '━━━━━━━━━━━━━━━━━━━━━━━━━━━━',
            f'🏠 Servidor  ·  {safe_guild}',
            f'🎫 Caso  ·  #{case or "—"}  /  #{safe_channel}',
            f'👤 Usuario  ·  <@{owner}>',
            f'🛠️ Atendió  ·  {attended}',
            f'⭐ Calificación  ·  {stars}  **{rating}/5**',
            '',
            '💬 COMENTARIO',
            safe_comment,
            '',
            '— NexusGuard · Nexus Studios ©',
        ))
        await target.send(content=content[:1900], allowed_mentions=discord.AllowedMentions.none())
    else:
        if not perms.embed_links:
            return False
        e = discord.Embed(
            title='⭐ Valoración de atención',
            description=f'{stars} **{rating}/5**',
            color=0xD4AF37,
            timestamp=datetime.now(timezone.utc),
        )
        e.add_field(name='Servidor', value=guild.name[:256], inline=True)
        e.add_field(name='Caso', value=f'#{case or "—"} · {channel.name}'[:256], inline=True)
        e.add_field(name='Usuario', value=f'<@{owner}>', inline=True)
        e.add_field(name='Atendió', value=f'<@{assigned}>' if assigned else 'Sin asignar', inline=True)
        e.add_field(name='Comentario', value=safe_comment[:1024], inline=False)
        e.set_footer(text='NexusGuard · Experiencia de soporte')
        await target.send(embed=e, allowed_mentions=discord.AllowedMentions.none())

    sent_rows[key] = int(datetime.now(timezone.utc).timestamp())
    if len(sent_rows) > 500:
        for old_key, _ in sorted(sent_rows.items(), key=lambda item: item[1])[:-400]:
            sent_rows.pop(old_key, None)
    from nexus_v12 import save_cfg
    try:
        save_cfg(bot, guild, cfg)
    except OSError:
        LOG.warning('Review delivered but deduplication state could not be saved guild=%s channel=%s', guild.id, channel.id)
    return True


async def close_ticket(bot, channel, actor=None, automatic=False, review=None):
    import discord
    from nexus_v12 import save_cfg
    guild = channel.guild
    async with bot.v12_ticket_lock:
        if not is_ticket(channel, guild):
            raise ValueError('No es un ticket privado de NexusGuard.')
        uid = owner_id(channel)
        cfg = bot.v12_get_cfg(guild.id)
        if not automatic and (actor is None or not (actor.id == uid or ticket_staff(actor, guild, cfg))):
            raise PermissionError('No autorizado.')
        if review is not None and (automatic or actor is None or actor.id != uid):
            raise PermissionError('Solo el solicitante puede enviar la valoración.')
        if review is not None:
            if not isinstance(review, dict) or type(review.get('rating')) is not int or review['rating'] not in range(1, 6):
                raise ValueError('La valoración debe ser de 1 a 5 estrellas.')
            if not isinstance(review.get('comment', ''), str) or len(review.get('comment', '')) > 1000:
                raise ValueError('El comentario supera el límite permitido.')

        s = settings(cfg.get('v12_tickets', {}))
        ids = cfg.setdefault('v12_open_tickets', {})
        if automatic:
            if ids.get(str(channel.id)) != str(uid) or not expired(await last_activity(channel), s['auto_close_minutes']):
                return False
        dest = archive_destination(guild, s['transcripts'])
        if not dest or dest.id == channel.id:
            raise ValueError('Configura un canal privado de transcripciones en Ticket Studio. El ticket sigue abierto.')
        # Archive before deletion; a newer message aborts the operation.
        before = channel.last_message_id
        latest = await latest_message_id(channel)
        data = await transcript(channel)
        if not is_ticket(channel, guild) or not archive_destination(guild, dest.id):
            raise ValueError('Los permisos cambiaron; no se cerró el ticket.')
        if channel.last_message_id != before or await latest_message_id(channel) != latest:
            raise ValueError('Llegaron mensajes nuevos; vuelve a intentar el cierre.')
        case = case_number(channel)
        assigned = claimed_by(channel)
        e = discord.Embed(
            title='✦ Ticket archivado',
            description=f'Canal: `{channel.name}`\nCaso: `#{case or "—"}`\nSolicitante: `{uid}`\nAtendió: `{assigned or "Sin asignar"}`\nCierre: ' + ('Por inactividad' if automatic else f'Manual · {actor.id}'),
            color=0xD4AF37,
            timestamp=datetime.now(timezone.utc),
        )
        e.set_footer(text='Nexus Studios © · Archivo privado de soporte')
        e.set_image(url='https://www.nexusforms.lat/studio/banner/tickets_v12')
        f = discord.File(io.BytesIO(data), filename=f'ticket-{case or channel.id}.txt')
        try:
            await dest.send(embed=e, file=f, allowed_mentions=discord.AllowedMentions.none())
        finally:
            f.close()
        if channel.last_message_id != before or await latest_message_id(channel) != latest:
            raise ValueError('Se archivó una copia, pero hubo mensajes nuevos. El canal sigue abierto.')

        review_sent = None
        if review is not None:
            try:
                review_sent = await _send_review(bot, guild, channel, cfg, review)
            except discord.HTTPException:
                LOG.warning('Ticket review delivery failed guild=%s channel=%s', guild.id, channel.id)
                raise ValueError('No se pudo publicar la valoración. El ticket sigue abierto; revisa el canal y los permisos.') from None
            if not review_sent:
                raise ValueError('No se pudo publicar la valoración. El ticket sigue abierto; revisa el canal y los permisos.')
            # Sending a review can take time; protect messages arriving meanwhile.
            if channel.last_message_id != before or await latest_message_id(channel) != latest:
                raise ValueError('Llegaron mensajes nuevos; la transcripción está guardada y la reseña publicada, pero el ticket sigue abierto.')

        await channel.delete(reason='NexusGuard: transcript archived; ' + ('inactivity' if automatic else f'closed by {actor.id}'))
        ids.pop(str(channel.id), None)
        try:
            save_cfg(bot, guild, cfg)
        except OSError:
            LOG.warning('Ticket closed but open-ticket registry could not be saved guild=%s channel=%s', guild.id, channel.id)
        return {'closed': True, 'review_sent': review_sent, 'review_requested': review is not None}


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
