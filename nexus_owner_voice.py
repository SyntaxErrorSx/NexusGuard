"""Owner-managed, read-only voice status channels for NexusGuard."""
import re, time
from nexus_storage import atomic_json, read_json

FILE = 'ng_owner_voice_channels.json'


def _rows():
    rows = read_json(FILE, [])
    return rows if isinstance(rows, list) else []


def list_channels():
    return _rows()


async def create_channel(bot, uid, guild_id, label):
    import config, discord
    if int(uid) not in config.OWNER_IDS:
        raise PermissionError('Solo el propietario del bot puede crear canales globales.')
    gid = str(guild_id or '').strip()
    if not re.fullmatch(r'\d{15,22}', gid):
        raise ValueError('ID de servidor inválido.')
    label = re.sub(r'[^\w .·_-]', '', str(label or ''), flags=re.UNICODE).strip()[:38]
    if len(label) < 3:
        raise ValueError('El nombre debe tener al menos 3 caracteres.')
    guild = bot.get_guild(int(gid))
    if guild is None:
        raise LookupError('El bot no está en ese servidor.')
    me = guild.me
    if me is None or not me.guild_permissions.manage_channels:
        raise PermissionError('NexusGuard necesita Gestionar canales en ese servidor.')
    # Members can see the channel but cannot connect. The bot itself is allowed
    # to connect, should a future status integration need an actual voice session.
    if len(guild.roles) + 1 > 100:
        raise ValueError('El servidor tiene demasiados roles para aplicar un bloqueo individual seguro (límite de 100 permisos por canal).')
    overwrites = {role: discord.PermissionOverwrite(view_channel=True, connect=False, speak=False)
                  for role in guild.roles}
    overwrites[me] = discord.PermissionOverwrite(view_channel=True, connect=True, speak=True)
    channel = await guild.create_voice_channel(
        name=f'🟢・{label} · Online', overwrites=overwrites,
        reason=f'NexusGuard Owner Studio · status channel · owner {uid}')
    rows = _rows()
    rows = [r for r in rows if not (str(r.get('guild_id')) == gid and str(r.get('channel_id')) == str(channel.id))]
    rows.append({'guild_id': gid, 'guild_name': guild.name[:100], 'channel_id': str(channel.id),
                 'label': label, 'created_at': int(time.time())})
    atomic_json(FILE, rows[-100:])
    return rows[-1]


async def refresh(bot):
    """Update configured channel names with current gateway state and ping."""
    rows = _rows()
    if not rows:
        return
    online = bool(bot.is_ready())
    latency = getattr(bot, 'latency', float('nan'))
    ai = getattr(bot, 'nexus_ai', None)
    ai_available = bool(ai and getattr(ai, 'enabled', False) and any(getattr(p, 'key', '') and getattr(p, 'model', '') for p in getattr(ai, 'providers', {}).values()))
    ping = round(latency * 1000) if latency == latency and latency >= 0 else None
    live_rows = []
    for row in rows:
        try:
            guild = bot.get_guild(int(row['guild_id']))
            channel = guild.get_channel(int(row['channel_id'])) if guild else None
            if channel is None:
                # Keep entries only while the bot is temporarily disconnected from
                # a guild; if the guild is cached, a missing channel means deleted.
                if guild is None:
                    live_rows.append(row)
                continue
            live_rows.append(row)
            if online:
                suffix = f'Online · {ping}ms' if ping is not None else 'Online'
                prefix = '🟢'
            else:
                suffix, prefix = 'Reconectando', '🟠'
            ai_suffix = ' · IA disponible' if ai_available else ' · IA no disponible'
            name = f'{prefix}・{row.get("label", "NexusGuard")} · {suffix}{ai_suffix}'[:100]
            if channel.name != name:
                await channel.edit(name=name, reason='NexusGuard: actualizar indicador de estado')
        except Exception:
            # A transient Discord error must never stop bot workers.
            live_rows.append(row)
            continue
    if len(live_rows) != len(rows):
        atomic_json(FILE, live_rows)
