"""V14.7 custom commands: shared slash/prefix execution, no executable templates."""
import re
import time
import logging

LOG = logging.getLogger(__name__)
DEFAULT_PREFIX = {'enabled': False, 'prefix': '!'}
ACTIONS = ('reply', 'announcement', 'stats', 'timeout', 'untimeout', 'kick')
MOD_ACTIONS = ('timeout', 'untimeout', 'kick')
PREFIX_RE = re.compile(r'[A-Za-z0-9!?$%&+.,:;~^=_-]{1,12}\Z')
NAME_RE = re.compile(r'[a-z0-9_-]{1,32}\Z')
TARGET_RE = re.compile(r'(?:<@!?(\d{15,22})>|(\d{15,22}))(?:\s+(.*))?\Z', re.S)
VARIABLE_RE = re.compile(r'\{([a-z_]+)\}')


def validate_prefix(value):
    if not isinstance(value, dict):
        raise ValueError('Configuración de prefijo inválida.')
    prefix = value.get('prefix', '!')
    enabled = value.get('enabled', False)
    if type(enabled) is not bool or not isinstance(prefix, str) or not PREFIX_RE.fullmatch(prefix) or prefix.isalnum():
        raise ValueError('Prefijo de 1 a 12 caracteres, sin espacios, con al menos un símbolo. Ejemplos: !, ?, ng!, ++')
    return {'prefix': prefix, 'enabled': enabled}


def parse(content, prefix):
    if not prefix or not content.startswith(prefix):
        return None
    parts = content[len(prefix):].strip().split(maxsplit=1)
    if not parts or not NAME_RE.fullmatch(parts[0].lower()):
        return None
    return parts[0].lower(), parts[1] if len(parts) > 1 else ''


def permitted(rule, actor, channel):
    # A thread inherits its parent's policy. Deny always wins, even for administrators.
    channels = {str(channel.id)}
    if getattr(channel, 'parent_id', None):
        channels.add(str(channel.parent_id))
    roles = {str(r.id) for r in getattr(actor, 'roles', ())}
    allowed_channels = set(rule.get('channels', []))
    allowed_roles = set(rule.get('roles', []))
    return (not channels.intersection(rule.get('ignored_channels', []))
            and not roles.intersection(rule.get('ignored_roles', []))
            and (not allowed_channels or bool(channels.intersection(allowed_channels)))
            and (not allowed_roles or bool(roles.intersection(allowed_roles))))


def render(template, guild, actor, channel, args, target=None):
    members = list(getattr(guild, 'members', ()))
    bots = sum(bool(m.bot) for m in members)
    total = getattr(guild, 'member_count', None)
    total = len(members) if total is None else total
    complete = bool(getattr(guild, 'chunked', False)) or total == len(members)
    vals = {'server': guild.name, 'user': actor.display_name, 'username': actor.name,
            'user_id': str(actor.id), 'channel': getattr(channel, 'name', 'Discord'),
            'members': str(total), 'humans': str(total-bots) if complete else f'{len(members)-bots} (caché parcial)',
            'bots': str(bots) if complete else f'{bots} (caché parcial)',
            'channels': str(len(guild.channels)), 'roles': str(max(0, len(guild.roles)-1)),
            'args': args[:1000], 'target': getattr(target, 'display_name', '')}
    return VARIABLE_RE.sub(lambda m: vals.get(m[1], m[0]), template)


def take_cooldown(bot, guild, actor, rule, now=None):
    now = time.monotonic() if now is None else now
    cool = getattr(bot, 'v142_custom_cooldowns', {})
    bot.v142_custom_cooldowns = cool
    for key, expiry in list(cool.items()):
        if expiry <= now:
            cool.pop(key, None)
    keys = [((guild.id, rule['id'], 0), rule.get('guild_cooldown', 0)),
            ((guild.id, rule['id'], actor.id), rule.get('user_cooldown', 0))]
    if any(cool.get(k, 0) > now for k, _ in keys):
        return False
    for key, seconds in keys:
        if seconds:
            cool[key] = now + seconds
    return True


def target_args(args):
    match = TARGET_RE.fullmatch(args.strip())
    if not match:
        raise ValueError('Indica un miembro: @usuario o ID, seguido del motivo opcional.')
    return int(match[1] or match[2]), (match[3] or '').strip()


async def execute(bot, guild, actor, channel, rule, args, send, *, defer=None):
    """send(content=None, embed=None, private=False) is supplied by each transport."""
    import discord
    from nexus_v14 import disabled
    from nexus_moderation import perform, check_actor
    import config
    async def fail(message):
        await send(content=message, private=True)
    if not guild or not channel or not getattr(actor, 'guild_permissions', None):
        return await fail('Solo disponible en un servidor.')
    if getattr(bot, 'maintenance_check', lambda: False)() and actor.id not in config.OWNER_IDS:
        return await fail('NexusGuard está en mantenimiento.')
    if disabled(bot, guild, 'comunidad personalizado') or not rule.get('enabled', True):
        return await fail('Comando personalizado desactivado.')
    if not permitted(rule, actor, channel):
        return await fail('No permitido en este canal o rol.')
    if len(args.split()) < rule.get('min_args', 0):
        return await fail('Faltan argumentos.')
    action = rule.get('action', 'reply')
    if action not in ACTIONS:
        return await fail('Acción personalizada inválida.')
    dest = channel
    target_id = None
    reason = ''
    try:
        if action == 'announcement':
            if not actor.guild_permissions.manage_messages or not channel.permissions_for(actor).manage_messages:
                raise PermissionError('Necesitas Gestionar mensajes para publicar avisos.')
            dest = guild.get_channel(int(rule['destination'])) if rule.get('destination') else channel
            if not dest or not dest.permissions_for(actor).view_channel or not dest.permissions_for(actor).send_messages or not dest.permissions_for(actor).manage_messages:
                raise PermissionError('No puedes publicar avisos en ese canal.')
            if not dest.permissions_for(guild.me).view_channel or not dest.permissions_for(guild.me).send_messages:
                raise PermissionError('El bot no puede publicar en ese canal.')
            if (rule.get('title') or rule.get('image')) and not dest.permissions_for(guild.me).embed_links:
                raise PermissionError('El bot necesita Insertar enlaces en el canal de destino.')
        if action in MOD_ACTIONS:
            check_actor(guild, actor, action)
            target_id, supplied = target_args(args)
            from nexus_v142_guard import redact
            reason = redact((supplied or rule.get('reason') or 'Comando personalizado')[:350])[:350]
    except (ValueError, PermissionError) as exc:
        return await fail(str(exc))
    if not take_cooldown(bot, guild, actor, rule):
        return await fail('Comando en tiempo de espera.')
    target = None
    if action in MOD_ACTIONS:
        if defer:
            await defer()
        try:
            target = await perform(guild, actor, action, target_id, reason, rule.get('minutes', 10))
        except (ValueError, PermissionError, RuntimeError) as exc:
            return await fail(str(exc))
        # The existing moderation service records the case and enforces both role hierarchies.
        try:
            from nexus_audit_logs import effective, staff_channel, embed, clean, send as send_log
            settings = bot.v12_get_cfg(guild.id)
            cid = effective(settings, 'staff') or effective(settings, 'general', getattr(bot, 'audit_legacy_channel', lambda _: None)(guild.id))
            log = guild.get_channel(int(cid)) if cid else None
            if staff_channel(guild, log):
                e = embed('staff', 'Moderación · comando personalizado', f'Acción confirmada: {action}\nUsuario: {target.id}\nResponsable: {actor.id}', actor)
                e.add_field(name='Motivo', value=clean(reason))
                await send_log(log, e, 'staff')
        except Exception:
            LOG.warning('Custom moderation audit delivery failed guild=%s', guild.id)
        return await send(content=f'✓ Acción {action} confirmada por Discord · usuario {target.id}.', private=True)
    body = render(rule.get('body', ''), guild, actor, channel, args)
    if action == 'stats' and not body:
        body = render('**{server}**\nMiembros: {members}\nHumanos: {humans}\nBots: {bots}\nCanales: {channels}\nRoles: {roles}', guild, actor, channel, args)
    title = render(rule.get('title', ''), guild, actor, channel, args)[:256]
    options = {'content': body[:2000]}
    if title or rule.get('image') or action == 'stats':
        e = discord.Embed(title=title or ('Estadísticas del servidor' if action == 'stats' else None), description=body[:4096] or None, color=0xD4AF37)
        if rule.get('image'):
            e.set_image(url=rule['image'])
        e.set_footer(text='NexusGuard · Community Studio')
        options = {'embed': e}
    if not body and 'embed' not in options:
        return await fail('La respuesta configurada está vacía.')
    if action == 'announcement' and dest.id != channel.id:
        if defer:
            await defer()
        try:
            await dest.send(**options, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            return await fail('Discord no pudo publicar el aviso. Revisa los permisos del canal.')
        return await send(content='✓ Aviso publicado.', private=True)
    await send(**options)


async def on_prefix(bot, message):
    from nexus_v14 import cfg, records
    import config
    import discord
    if not message.guild or message.author.bot or getattr(message, 'webhook_id', None):
        return False
    try:
        settings = validate_prefix(cfg(bot, message.guild).get('custom_prefix', DEFAULT_PREFIX))
    except ValueError:
        LOG.warning('Invalid custom prefix config guild=%s', message.guild.id)
        return False
    if not settings.get('enabled'):
        return False
    parsed = parse(message.content or '', settings.get('prefix', '!'))
    if not parsed:
        return False
    name, args = parsed
    # Do not shadow any existing command when the legacy prefix is active.
    if config.LEGACY_PREFIX and (message.content or '').startswith(config.PREFIX):
        ctx = await bot.get_context(message)
        if ctx.command:
            return False
    rule = next((r for r in records(bot, message.guild, 'custom') if r.get('name') == name), None)
    if not rule:
        return False
    async def send(private=False, **options):
        await message.channel.send(**options, allowed_mentions=discord.AllowedMentions.none(), **({'delete_after': 10} if private else {}))
    try:
        await execute(bot, message.guild, message.author, message.channel, rule, args, send)
    except discord.HTTPException:
        LOG.warning('Custom prefix response failed guild=%s', message.guild.id)
    return True
