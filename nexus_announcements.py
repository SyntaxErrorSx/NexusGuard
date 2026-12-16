"""Official announcements and a persistent, rate-aware commerce notification queue."""
import asyncio
import copy
import logging
import re
import time
from datetime import datetime, timezone

LOG = logging.getLogger(__name__)
ORIGIN = 'https://www.nexusforms.lat'
LOG_NAMES = re.compile(r'(^|[^a-z0-9])(logs?|audit(?:oria|oría)?|registros?|modlogs?|bitácora|bitacora)([^a-z0-9]|$)', re.I)
ANNOUNCE = re.compile(r'anunci|avisos|announc|news|novedades|updates|noticias', re.I)
ADMIN = re.compile(r'staff|admin|moderaci|moderation|equipo', re.I)



async def send_text(destination, embed, kind='dashboard'):
    """Send a plain-text announcement while retaining the animated banner attachment."""
    import discord
    from nexus_ui import banner
    title = discord.utils.escape_mentions(embed.title or '')
    body = discord.utils.escape_mentions(embed.description or '')
    parts = [f'**{title}**' if title else '', body]
    for field in getattr(embed, 'fields', ()):
        parts.append(f'**{discord.utils.escape_mentions(field.name)}**\n{discord.utils.escape_mentions(field.value)}')
    if embed.image and embed.image.url and not str(embed.image.url).startswith('attachment://'):
        parts.append(str(embed.image.url))
    content = '\n\n'.join(x for x in parts if x).strip()[:1900]
    opts = {}
    try:
        if not (embed.image and embed.image.url and not str(embed.image.url).startswith('attachment://')):
            opts = banner(embed, kind)
        await destination.send(content=content, allowed_mentions=discord.AllowedMentions.none(), **opts)
        return True
    except discord.HTTPException as exc:
        LOG.warning('Plain-text announcement delivery failed: HTTP %s', exc.status)
        return False
    finally:
        if 'file' in opts: opts['file'].close()

def excluded_channels(cfg, legacy=None, global_log=None):
    ids = set()
    def add(value):
        if isinstance(value, (list, tuple, set)):
            for item in value: add(item)
        elif not isinstance(value, bool) and str(value).isdigit(): ids.add(int(value))
    for k, v in cfg.items():
        if 'log' in k.lower() or 'audit' in k.lower(): add(v)
    add(legacy); add(global_log)
    return ids


def candidates(guild, cfg, configured=None, legacy=None, global_log=None, *, admin=False):
    excluded = excluded_channels(cfg, legacy, global_log)
    if not getattr(guild, 'me', None): return []
    eligible = []
    for ch in getattr(guild, 'text_channels', []):
        name = str(ch.name).lower()
        category = str(getattr(getattr(ch, 'category', None), 'name', ''))
        if ch.id in excluded or LOG_NAMES.search(name) or LOG_NAMES.search(category): continue
        if any(x in name for x in ('ticket', 'transcript', 'comprobante', 'payment', 'pagos', 'soporte', 'support', 'verification', 'verificaci')): continue
        p = ch.permissions_for(guild.me)
        if not (p.view_channel and p.send_messages and p.embed_links): continue
        public = ch.permissions_for(guild.default_role).view_channel
        # A private channel is eligible only if it is named as an announcement,
        # explicitly configured, or named as a staff channel for commercial notices.
        explicit = str(ch.id) == str(configured)
        official = bool(ANNOUNCE.search(name)) or getattr(getattr(ch, 'type', None), 'name', '') == 'news'
        staff = not public and bool(ADMIN.search(name+' '+category))
        system = ch == getattr(guild, 'system_channel', None)
        if admin and staff: priority = 0
        elif explicit: priority = 1
        elif official: priority = 2
        elif public and system: priority = 3
        elif public and re.search(r'general|chat|lobby', name): priority = 4
        elif public: priority = 5
        else: continue
        eligible.append((priority, getattr(ch,'position',0), ch.id, ch))
    return [x[-1] for x in sorted(eligible, key=lambda x:x[:3])]


NOTICE_NAME='avisos-nexus'
_NOTICE_LOCKS={}
_NOTICE_RECENT={}

async def ensure_notice_channel(guild):
    import discord
    from nexus_rate_limits import DISCORD_COOLDOWN
    async with _NOTICE_LOCKS.setdefault(guild.id,asyncio.Lock()):
        if not getattr(guild,'me',None):return None
        def matching(c):return re.sub(r'[^a-z0-9]','',c.name.lower())=='avisosnexus'
        existing=[c for c in guild.text_channels if matching(c)]
        recent=_NOTICE_RECENT.get(guild.id)
        if not existing and recent and time.monotonic()-recent[0]<30:return recent[1]
        for c in existing:
            p=c.permissions_for(guild.me)
            if p.view_channel and p.send_messages and p.embed_links and c.permissions_for(guild.default_role).view_channel:return c
        # Do not change permissions of existing private channels or create duplicates.
        if existing or DISCORD_COOLDOWN.remaining() or not guild.me.guild_permissions.manage_channels:return None
        try:
            created=await guild.create_text_channel(NOTICE_NAME,topic='Comunicados oficiales de NexusGuard · Nexus Studios',overwrites={guild.default_role:discord.PermissionOverwrite(view_channel=True,send_messages=False),guild.me:discord.PermissionOverwrite(view_channel=True,send_messages=True,embed_links=True,attach_files=True)},reason='NexusGuard · Canal oficial de avisos')
            _NOTICE_RECENT[guild.id]=(time.monotonic(),created);return created
        except discord.HTTPException as exc:
            LOG.warning('Notice channel unavailable guild=%s HTTP %s',guild.id,exc.status);return None

async def provision_notice_channels(bot,guilds=None):
    for guild in list(bot.guilds if guilds is None else guilds):
        try:await ensure_notice_channel(guild)
        except Exception:LOG.warning('Notice channel initialization failed guild=%s',guild.id,exc_info=True)
        await asyncio.sleep(1.2)


def make_embed(bot, title, body, image=None, guild=None, servers=None):
    import discord
    e = discord.Embed(title=str(title)[:256], description=str(body)[:4096], color=0xB9A47D, timestamp=datetime.now(timezone.utc))
    e.set_author(name='NexusGuard · Comunicados oficiales', icon_url=bot.user.display_avatar.url)
    if guild is not None: e.add_field(name='Comunidad', value=discord.utils.escape_mentions(guild.name)[:100], inline=False)
    if servers:
        names = '\n'.join('• '+discord.utils.escape_mentions(n)[:80] for n in servers[:8])
        if len(servers)>8: names+=f'\nY {len(servers)-8} más.'
        e.add_field(name='Tus servidores', value=names[:1024], inline=False)
    if image and image.startswith('https://'): e.set_image(url=image)
    e.set_footer(text='Nexus Studios · Información oficial')
    return e


class DeliveryDeferred(Exception):
    def __init__(self, delay):
        self.delay = max(1, delay)


class DeliveryRejected(Exception):
    def __init__(self, status, code=0):
        self.status = status
        self.code = code
        super().__init__(f'HTTP {status} / Discord {code}')


async def send(destination, embed, kind=None, *, retry_limits=False):
    import discord
    from nexus_rate_limits import DISCORD_COOLDOWN
    if delay := DISCORD_COOLDOWN.remaining():
        if retry_limits: raise DeliveryDeferred(delay)
        return False
    options={}
    if kind and not embed.image.url:
        from nexus_ui import banner
        guild=getattr(destination,'guild',None)
        # A Discord Member has .guild too, but is a DM recipient, not a channel.
        permissions_for=getattr(destination,'permissions_for',None)
        if guild is None or not callable(permissions_for) or permissions_for(guild.me).attach_files:
            try: options=banner(embed,kind)
            except OSError:
                LOG.warning('Announcement banner unavailable: %s',kind)
                embed.set_image(url=None)
        if kind=='special_offer' and not options and not embed.image.url:
            embed.set_image(url=ORIGIN+'/static/special_offer.gif')
    try:
        await destination.send(embed=embed, allowed_mentions=discord.AllowedMentions.none(), **options)
        return True
    except discord.HTTPException as exc:
        LOG.warning('Official announcement delivery failed: HTTP %s',exc.status)
        if retry_limits and exc.status == 429:
            from nexus_rate_limits import retry_after
            raise DeliveryDeferred(max(DISCORD_COOLDOWN.remaining(), retry_after(exc.response))) from None
        if retry_limits: raise DeliveryRejected(exc.status, getattr(exc, 'code', 0)) from None
        return False
    finally:
        if 'file' in options: options['file'].close()


async def broadcast(bot, title, body, image, get_cfg, get_announcement, get_legacy, global_log=None, *, owners=False, message_format='embed'):
    from nexus_rate_limits import DISCORD_COOLDOWN
    ok=failed=0
    if owners:
        targets={}
        for g in bot.guilds:
            if g.owner_id:
                rec=targets.setdefault(g.owner_id,[None,[]]); rec[0]=rec[0] or g.owner; rec[1].append(g.name)
        for ident,(user,names) in targets.items():
            if DISCORD_COOLDOWN.remaining(): failed+=1; continue
            try:
                user=user or bot.get_user(ident) or await bot.fetch_user(ident)
                from nexus_event_studio import decorate
                e=make_embed(bot,title,body,image,servers=names);decorate(e,bot,None,'official_news')
                sent=await (send_text(user,e,'dashboard') if message_format=='text' else send(user,e,'v14_messages'))
            except Exception: sent=False; LOG.warning('Owner announcement unavailable')
            ok+=int(sent); failed+=int(not sent); await asyncio.sleep(.65)
    else:
        for g in bot.guilds:
            sent=False
            try:
                if not DISCORD_COOLDOWN.remaining():
                    try:preferred=await ensure_notice_channel(g)
                    except Exception:
                        preferred=None;LOG.warning('Notice channel provisioning failed guild=%s',g.id,exc_info=True)
                    options=candidates(g,get_cfg(g.id),get_announcement(g.id),get_legacy(g.id),global_log)
                    options=[c for c in options if re.sub(r'[^a-z0-9]','',c.name.lower())!='avisosnexus' or c.permissions_for(g.default_role).view_channel]
                    if preferred and preferred.id not in excluded_channels(get_cfg(g.id),get_legacy(g.id),global_log):options=[preferred]+[c for c in options if c.id!=preferred.id]
                    for ch in options[:3]:
                        from nexus_event_studio import decorate
                        e=make_embed(bot,title,body,image,guild=g);decorate(e,bot,g,'official_news')
                        delivered=await (send_text(ch,e,'dashboard') if message_format=='text' else send(ch,e,'v14_messages'))
                        if delivered: sent=True; break
                        if DISCORD_COOLDOWN.remaining(): break
            except Exception: LOG.warning('Server announcement unavailable',exc_info=True)
            ok+=int(sent); failed+=int(not sent); await asyncio.sleep(.65)
    return ok,failed


def observe(d, products, campaign, now=None, extra_changes=()):
    """Update baseline and enqueue only actual price reductions, no initial spam."""
    now=time.time() if now is None else now
    current={k:p['total'] for k,p in products.items() if p.get('enabled',True)}
    previous=d.get('notice_prices')
    d['notice_prices']=current
    if previous is None: return False
    changes=[{'key':k,'name':products[k]['name'],'old':previous[k],'new':v} for k,v in current.items() if k in previous and v<previous[k]]
    # New named campaigns may have the same effective prices as a prior sale.
    seen={p['key'] for p in changes}
    changes.extend(p for p in extra_changes if p['key'] not in seen)
    return enqueue(d, campaign, changes, now)


def enqueue(d, campaign, changes, now):
    if not changes: return False
    import secrets
    d.setdefault('price_notices',[]).append({'id':secrets.token_hex(10),'title':campaign.get('title') or 'Nuevos precios en Nexus Store','created':now,'end':campaign.get('end'),'campaign_start':campaign.get('start'),'changes':changes,'attempted':[]})
    d['price_notices']=d['price_notices'][-20:]
    return True


def campaign_changes(products, campaign):
    if not campaign or not campaign.get('discount',0): return []
    return [{'key':k,'name':p['name'],'old':p['cents'],'new':p['total']}
            for k,p in products.items() if p.get('enabled',True)
            and (not campaign.get('items') or k in campaign['items'])
            and campaign['discount'] >= p.get('discount',0)
            and p['total'] < p['cents']]


def observe_ledger(d, now=None):
    import nexus_commerce as c
    now=time.time() if now is None else now
    products=c.catalog(d,now); campaign=c.active_campaign(d,now)
    signature=[campaign.get('title'),campaign.get('start')] if campaign else None
    changed='notice_campaign' in d and d['notice_campaign']!=signature
    d['notice_campaign']=signature
    return observe(d,products,campaign,now,campaign_changes(products,campaign) if changed else ())


def announce_campaign(d, now=None, *, retry_unknown_dms=False):
    """Explicit owner action: announce an active sale once per saved configuration."""
    import nexus_commerce as c
    now=time.time() if now is None else now
    campaign=c.active_campaign(d,now)
    changes=campaign_changes(c.catalog(d,now),campaign)
    if not changes: raise ValueError('No hay una promoción activa con precios rebajados.')
    signature=[campaign['title'],campaign['start'],campaign['end'],changes]
    current={p['key']:p['new'] for p in changes}
    def matches(event):
        return (event.get('title')==campaign['title'] and event.get('end')==campaign['end'] and
                event.get('campaign_start')==campaign['start'] and bool(event.get('changes')) and
                all(current.get(p['key'])==p['new'] for p in event['changes']))
    pending=next((e for e in d.get('price_notices',[]) if matches(e)),None)
    if pending:
        # Already queued: the owner can wake the worker without duplicating it.
        return False
    last=d.get('last_price_notice') or {}
    prior=last.get('event') or {}
    same=matches(prior) and last.get('status')=='finished'
    if same and (last.get('failed',0) or retry_unknown_dms):
        retry=copy.deepcopy(prior)
        # Explicit retry of rejected destinations only; do not resend successful
        # or ambiguous deliveries (e.g. process stopped just after sending).
        failed={k for k,v in retry.get('outcomes',{}).items() if v!='sent' and v!='unknown'}
        # Earlier builds could fail before sending to a Member and store 'unknown'.
        # Only explicit operator confirmation may replay unconfirmed DMs.
        if retry_unknown_dms:
            failed.update(k for k in retry.get('attempted',[]) if k.startswith('u:') and retry.get('outcomes',{}).get(k,'unknown')=='unknown')
        if failed:
            retry['attempted']=[k for k in retry['attempted'] if k not in failed]
            retry['outcomes']={k:v for k,v in retry.get('outcomes',{}).items() if k not in failed}
            retry['retry_at']={};retry['created']=now
            retry['only_targets']=sorted(failed)
            d.setdefault('price_notices',[]).append(retry)
            return True
    if same:
        raise ValueError('La promoción ya fue procesada; no hay destinos rechazados para reintentar.')
    if d.get('manual_notice_campaign')==signature:
        # Older V15.2.7 did not retain per-target details. Only a fully failed
        # confirmed batch can safely be retried automatically here.
        if not (last.get('title')==campaign['title'] and last.get('failed',0)>0 and last.get('sent')==0 and last.get('unknown')==0 and not prior):
            raise ValueError('Ya solicitaste un aviso para esta promoción. No hay destinos fallidos identificados para reintentar.')
    enqueue(d,campaign,changes,now)
    d['manual_notice_campaign']=signature
    return True


def offer_embed(bot, event, changes):
    import discord
    title=event['title']
    body='Los precios de estos productos han bajado. Consulta las ofertas vigentes en nuestra tienda oficial.'
    e=make_embed(bot,title,body)
    for p in changes[:23]:
        e.add_field(name=discord.utils.escape_mentions(p['name'])[:100],value=f"~~{p['old']/100:.2f} US$~~ → **{p['new']/100:.2f} US$**",inline=True)
    e.add_field(name='Explorar ofertas',value=f'[Premium]({ORIGIN}/premium) · [Tienda]({ORIGIN}/tienda)',inline=False)
    if event.get('end'): e.add_field(name='Campaña hasta',value=f"<t:{int(event['end'])}:F> · <t:{int(event['end'])}:R>",inline=False)
    return e


async def process_promotion_queue(bot, get_cfg, get_announcement, get_legacy, global_log=None):
    import nexus_commerce as c
    from nexus_rate_limits import DISCORD_COOLDOWN
    d=c.load()
    old=(d.get('notice_prices'),d.get('notice_campaign'),'notice_campaign' in d)
    observe_ledger(d)
    if old!=(d['notice_prices'],d['notice_campaign'],True): c.save(d)
    for event in list(d.get('price_notices',[])):
        if DISCORD_COOLDOWN.remaining(): break
        now=time.time()
        latest=c.catalog(); changes=[p for p in event['changes'] if latest.get(p['key'],{}).get('enabled',True) and latest.get(p['key'],{}).get('total')==p['new']]
        if event.get('end'):
            active=c.active_campaign(c.load(),now)
            if event['end']<=now or active.get('title')!=event['title'] or (event.get('campaign_start') is not None and event['campaign_start']!=active.get('start')): changes=[]
        # Active campaigns remain deliverable until their configured end, even after downtime.
        if not event.get('end') and now-event['created']>86400: changes=[]
        targets={}
        for g in bot.guilds:
            targets['g:'+str(g.id)]=g
            if g.owner_id: targets.setdefault('u:'+str(g.owner_id),g)
        if 'only_targets' in event:
            targets={k:g for k,g in targets.items() if k in event['only_targets']}
        if changes:
            for key,g in targets.items():
                if DISCORD_COOLDOWN.remaining(): break
                live=c.load(); row=next((x for x in live.get('price_notices',[]) if x['id']==event['id']),None)
                if not row or key in row['attempted'] or row.get('retry_at',{}).get(key,0)>time.time(): continue
                # Do not replay an ambiguous send after process failure. Explicit 429
                # rejections are safe to retry because Discord rejected the request.
                row['attempted'].append(key); c.save(live)
                sent=False
                outcome='failed'
                try:
                    if key.startswith('g:'):
                        cfg=get_cfg(g.id); configured=get_announcement(g.id); legacy=get_legacy(g.id)
                        # Prefer the configured announcement channel / community channels.
                        channels=candidates(g,cfg,configured,legacy,global_log)
                        if not channels:
                            channels=candidates(g,cfg,configured,legacy,global_log,admin=True)
                        channels=channels[:3]
                        if not channels: outcome='no_channel'
                        for ch in channels:
                            try:
                                from nexus_event_studio import decorate
                                e=offer_embed(bot,event,changes);decorate(e,bot,g,'official_offer')
                                if await send(ch,e,'special_offer',retry_limits=True):
                                    sent=True; break
                            except DeliveryRejected as exc:
                                outcome=f'HTTP {exc.status} / Discord {exc.code}'
                                if exc.status>=500: outcome='unknown'; break  # ambiguous server error; do not replay automatically
                                continue
                    else:
                        user=g.owner or bot.get_user(g.owner_id) or await bot.fetch_user(g.owner_id)
                        from nexus_event_studio import decorate
                        e=offer_embed(bot,event,changes);decorate(e,bot,None,'official_offer')
                        sent=await send(user,e,'special_offer',retry_limits=True)
                except DeliveryDeferred as exc:
                    live=c.load(); row=next((x for x in live.get('price_notices',[]) if x['id']==event['id']),None)
                    if row:
                        row['attempted'].remove(key)
                        row.setdefault('retry_at',{})[key]=time.time()+exc.delay
                        c.save(live)
                    LOG.warning('Promotion %s deferred by Discord for %.0fs',event['id'],exc.delay)
                    continue
                except Exception as exc:
                    # Owner lookup can also get an explicit rate limit.
                    if getattr(exc,'status',None)==429:
                        from nexus_rate_limits import retry_after
                        delay=max(DISCORD_COOLDOWN.remaining(),retry_after(getattr(exc,'response',None)))
                        live=c.load(); row=next((x for x in live.get('price_notices',[]) if x['id']==event['id']),None)
                        if row:
                            row['attempted'].remove(key); row.setdefault('retry_at',{})[key]=time.time()+delay; c.save(live)
                        LOG.warning('Promotion %s deferred during owner lookup',event['id'])
                        continue
                    status=getattr(exc,'status',None)
                    if status is not None and status<500: outcome=f'HTTP {status} / Discord {getattr(exc,"code",0)}'
                    else: outcome='unknown'
                    LOG.warning('Promotion delivery unavailable: %s (%s)',type(exc).__name__,outcome)
                live=c.load(); row=next((x for x in live.get('price_notices',[]) if x['id']==event['id']),None)
                if row:
                    row.setdefault('outcomes',{})[key]='sent' if sent else outcome
                    c.save(live)
                LOG.info('Promotion %s delivery %s: %s',event['id'],key,'sent' if sent else outcome)
                if not sent: LOG.warning('Promotion %s not delivered to %s',event['id'],key)
                await asyncio.sleep(.8)
        live=c.load(); row=next((x for x in live.get('price_notices',[]) if x['id']==event['id']),None)
        if row and (not changes or ((targets or 'only_targets' in row) and all(k in row['attempted'] for k in targets))):
            live['last_price_notice']={'title':row['title'],'event':copy.deepcopy(row),'finished':time.time(),'status':'finished' if changes else 'expired_or_superseded','sent':sum(v=='sent' for v in row.get('outcomes',{}).values()),'failed':sum(v not in ('sent','unknown') for v in row.get('outcomes',{}).values()),'unknown':sum(row.get('outcomes',{}).get(k,'unknown')=='unknown' for k in row['attempted']), 'reasons':dict(row.get('outcomes',{}))}
            live['price_notices']=[x for x in live.get('price_notices',[]) if x['id']!=event['id']]; c.save(live)


def ensure_promotion_worker(bot):
    """Start/restart the single worker on the bot's asyncio loop."""
    if bot is None: return None
    task=getattr(bot,'nexus_promotion_task',None)
    if task is not None and not task.done(): return task
    args=getattr(bot,'nexus_promotion_args',None)
    if args is None or bot.is_closed(): return None
    loop=asyncio.get_running_loop()
    bot.nexus_promotion_health={'state':'starting','last_check':time.time()}
    task=loop.create_task(promotion_worker(bot,*args),name='nexus-promotion-monitor')
    bot.nexus_promotion_task=task
    def finished(done):
        if done.cancelled(): return
        exc=done.exception()
        if exc is not None:
            LOG.error('Promotion monitor terminated',exc_info=(type(exc),exc,exc.__traceback__))
            if getattr(bot,'nexus_promotion_task',None) is done:
                bot.nexus_promotion_health={'state':'stopped','error':type(exc).__name__,'last_check':time.time()}
    task.add_done_callback(finished)
    return task


def wake_worker(bot):
    if bot is not None:
        ensure_promotion_worker(bot)
        event=getattr(bot,'nexus_promotion_wake',None)
        if isinstance(event,asyncio.Event): event.set()


async def promotion_worker(bot, get_cfg, get_announcement, get_legacy, global_log=None):
    from nexus_rate_limits import DISCORD_COOLDOWN
    wake=asyncio.Event();bot.nexus_promotion_wake=wake
    LOG.warning('Promotion monitor started')
    while not bot.is_closed():
        wake.clear()
        bot.nexus_promotion_health={'last_check':time.time(),'state':'waiting'}
        try:
            if bot.is_ready() and getattr(bot,'nexus_promotion_ready',getattr(bot,'nexus_initialized',False)) and not DISCORD_COOLDOWN.remaining():
                bot.nexus_promotion_health['state']='running'
                await process_promotion_queue(bot,get_cfg,get_announcement,get_legacy,global_log)
                bot.nexus_promotion_health['state']='idle'
            elif DISCORD_COOLDOWN.remaining():bot.nexus_promotion_health['state']='cooldown'
            elif bot.is_ready():bot.nexus_promotion_health['state']='waiting_init'
        except asyncio.CancelledError: raise
        except Exception as exc:
            bot.nexus_promotion_health.update(state='error',error=type(exc).__name__)
            LOG.exception('Promotion monitor failed')
        try: await asyncio.wait_for(wake.wait(),timeout=30)
        except asyncio.TimeoutError: pass


def notice_summary(d, bot=None):
    from nexus_rate_limits import DISCORD_COOLDOWN
    rows=d.get('price_notices',[])
    last=copy.deepcopy(d.get('last_price_notice'))
    if last: last.pop('event',None)
    task=getattr(bot,'nexus_promotion_task',None)
    health=dict(getattr(bot,'nexus_promotion_health',{}) or {})
    if bot is not None and (task is None or task.done()):health['state']='stopped'
    outcomes=[r.get('outcomes',{}) for r in rows] if rows else [(last or {}).get('reasons',{})]
    dm_sent=sum(k.startswith('u:') and v=='sent' for o in outcomes for k,v in o.items())
    guild_sent=sum(k.startswith('g:') and v=='sent' for o in outcomes for k,v in o.items())
    dm_blocked=sum(k.startswith('u:') and v=='HTTP 403 / Discord 50007' for o in outcomes for k,v in o.items())
    return {'dm_sent':dm_sent,'guild_sent':guild_sent,'dm_blocked':dm_blocked,'queued':len(rows),'sent':sum(v=='sent' for r in rows for v in r.get('outcomes',{}).values()),'failed':sum(v not in ('sent','unknown') for r in rows for v in r.get('outcomes',{}).values()),'deferred':sum(t>time.time() for r in rows for t in r.get('retry_at',{}).values()),'cooldown':int(DISCORD_COOLDOWN.remaining()),'last':last,'worker':health,'guilds':len(getattr(bot,'guilds',[]) or [])}
