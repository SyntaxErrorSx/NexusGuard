"""Public, read-only Gateway snapshot; no Discord REST calls or private identifiers."""
import math
import time
from datetime import datetime, timezone


def unavailable():
    return {'online': False, 'updated': datetime.now(timezone.utc).isoformat(),
            'servers': None, 'members': None, 'guilds': [], 'shards': [],
            'services': [{'name':'Discord Gateway','state':'unavailable'},{'name':'Dashboard web','state':'online'}]}


def latency_ms(value):
    try:
        return round(value * 1000) if math.isfinite(value) and value >= 0 else None
    except (TypeError, ValueError):
        return None


def overview(bot, configs, started):
    if not bot.is_ready():
        return unavailable()
    guilds = list(bot.guilds)
    public = []
    for guild in guilds:
        cfg = configs.get(guild.id, configs.get(str(guild.id), {})) or {}
        visible = cfg.get('web_showcase_public', 'DISCOVERABLE' in getattr(guild, 'features', ()))
        if visible is not True:
            continue
        public.append({'name': guild.name, 'icon': str(guild.icon.url) if guild.icon else None,
                       'members': guild.member_count})
    public.sort(key=lambda row: row['name'].casefold())
    # For a non-sharded client there is exactly one real gateway connection.
    shard_map = getattr(bot, 'shards', None)
    shards = []
    if shard_map:
        for sid, shard in sorted(shard_map.items()):
            group = [g for g in guilds if g.shard_id == sid]
            shards.append({'id': sid, 'online': not shard.is_closed(),
                           'latency_ms': latency_ms(shard.latency), 'servers': len(group),
                           'members': sum(g.member_count or 0 for g in group),
                           'members_complete': all(g.member_count is not None for g in group)})
    else:
        shards.append({'id': getattr(bot,'shard_id',None) or 0, 'online': not bot.is_closed(),
                       'latency_ms': latency_ms(bot.latency), 'servers': len(guilds),
                       'members': sum(g.member_count or 0 for g in guilds),
                       'members_complete': all(g.member_count is not None for g in guilds)})
    store = getattr(bot, 'storage', None)
    storage_state = ('local' if store and not store.enabled else 'configured' if store and store.ready and not store.last_error else 'limited' if store else 'unknown')
    ai = getattr(bot, 'nexus_ai', None)
    ai_ready = bool(ai and ai.enabled and any(p.key and p.model for p in ai.providers.values()))
    services = [{'name':'Discord Gateway','state':'online' if all(s['online'] for s in shards) else 'limited','latency_ms':latency_ms(bot.latency)},
                {'name':'Nexus AI','state':'configured' if ai_ready else 'unavailable'},
                {'name':'Reproducción musical','state':'configured' if bot.get_cog('Music') else 'unavailable'},
                {'name':'Supabase','state':storage_state}, {'name':'Dashboard web','state':'online'}]
    return {'online': all(s['online'] for s in shards), 'updated':datetime.now(timezone.utc).isoformat(),
            'servers': len(guilds), 'members':sum(g.member_count or 0 for g in guilds),
            'members_complete':all(g.member_count is not None for g in guilds),
            'uptime_seconds':max(0,int(time.monotonic()-started)), 'guilds':public, 'shards':shards, 'services':services}
