"""Guild-scoped upload/live notifications, independent of existing integrations."""
import asyncio, logging, os, time, uuid, re
from datetime import datetime, timezone
from copy import deepcopy
import aiohttp
import discord
from discord import app_commands
from discord.ext import tasks
from nexus_social_rss import RSS_INTERVAL
PUBLIC_INTERVAL=RSS_INTERVAL
PUBLIC_RETRY=300
PUBLIC_RATE_LIMIT_RETRY=300
from nexus_social_sources import Sources, ProviderError, PLATFORMS, NAMES, COLORS, LIVE, available, accounts, normalize
from nexus_storage import atomic_json
from nexus_social_oauth import Vault, configured as oauth_configured, legacy_allowed, PROVIDERS
from nexus_privacy import staff_allowed
from nexus_ui import banner, send_access_denied

KEY='social_notifications'
URL='https://www.nexusforms.lat'
CUSTOM_RANK=2
log=logging.getLogger(__name__)
DEFAULT_STYLE={'title':'','description':'','button':'','color':''}
LIMITS=(1,1,3,5,10)
MAX_MENTION_ROLES=10
MASS_MENTIONS=('','everyone','here')
NORMAL_INTERVALS={p: (60 if p in ('youtube','twitch','kick') else 120) for p in PLATFORMS}
NORMAL_RETRY=300
REFRESH_MIN=30
FOLLOWUP_INTERVAL=30
DELIVERY_RETRY=60

def can_mass_mention(guild,channel,member):
    return member.id==guild.owner_id or bool(getattr(channel.permissions_for(member),'mention_everyone',False))

def validate_mass_mention(guild,channel,member,value):
    if not isinstance(value,str) or value not in MASS_MENTIONS:raise ValueError('Mención masiva inválida.')
    if value and not can_mass_mention(guild,channel,member):raise PermissionError('Necesitas permiso para mencionar a todos en ese canal.')
    return value

def resolve_mass_mention(guild,channel,row):
    value=row.get('mass_mention','')
    return '@'+value if value in ('everyone','here') and getattr(channel.permissions_for(guild.me),'mention_everyone',False) else ''

def rank_for(bot,guild):
    from nexus_premium_features import annual
    if annual(guild.id)=='private_bot':return 4
    from nexus_commerce import guild_rank
    purchased=guild_rank(guild.id)
    if not getattr(bot,'premium',None):return purchased
    s=getattr(bot.premium,'_legacy_snapshot',bot.premium.snapshot)(guild.owner_id)
    return max(purchased,int(s['rank']) if s['active'] and str(guild.id) in s['servers'] else 0)

def validate_style(raw):
    if not isinstance(raw,dict) or set(raw)-set(DEFAULT_STYLE):raise ValueError('Estilo inválido.')
    out={}
    for k,n in [('title',180),('description',1800),('button',60),('color',7)]:
        x=raw.get(k,'')
        if not isinstance(x,str) or len(x)>n:raise ValueError('Texto demasiado largo o inválido.')
        if k=='color' and x and not re.fullmatch(r'#[0-9a-fA-F]{6}',x):raise ValueError('Color inválido.')
        out[k]=x.strip()
    return out

def allowed_channel(guild,channel,member=None,*,require_embed=True):
    if not isinstance(channel,discord.TextChannel) or not guild.me or channel.guild.id!=guild.id:return False
    p=channel.permissions_for(guild.me)
    if not (p.view_channel and p.send_messages) or (require_embed and not p.embed_links):return False
    return not member or channel.permissions_for(member).view_channel

def mention_role_catalog(guild):
    # The default role is @everyone, whose ID equals the guild ID.
    return {str(r.id):r for r in getattr(guild,'roles',[]) if r.id!=guild.id}

def validate_mention_roles(guild,raw):
    if not isinstance(raw,list) or len(raw)>MAX_MENTION_ROLES:
        raise ValueError('Selecciona hasta 10 roles por aviso.')
    catalog=mention_role_catalog(guild)
    if any(not isinstance(x,str) or x not in catalog for x in raw):
        raise ValueError('Rol inválido, eliminado o de otro servidor.')
    return list(dict.fromkeys(raw))

def resolve_mention_roles(guild,channel,row):
    raw=row.get('role_ids',[])
    if not isinstance(raw,list):return []
    catalog=mention_role_catalog(guild)
    p=channel.permissions_for(guild.me)
    result=[]
    for rid in raw[:MAX_MENTION_ROLES]:
        role=catalog.get(rid) if isinstance(rid,str) else None
        if role is not None and (role.mentionable or getattr(p,'mention_everyone',False)) and role not in result:
            result.append(role)
    return result

def new_events(row,events):
    seen=set(row.get('seen',[]))
    return [x for x in reversed(events) if x['id'] not in seen] if row.get('initialized') else []

def remember(row,ids):
    row['seen']=list(dict.fromkeys([*ids,*row.get('seen',[])]))[:120]
    row['initialized']=True

def render_text(value,e,p,limit):
    mapping={'creator':e['creator'],'title':e['title'],'description':e['description'],'url':e['url'],'platform':NAMES[p]}
    # Literal replacement, no eval/format traversal, no mentions.
    return re.sub(r'\{(creator|title|description|url|platform)\}',lambda m:mapping[m.group(1)],value)[:limit]

def create_notice(p,e,style,lang='es'):
    en=lang=='en'; live=p in LIVE; name=NAMES[p]
    defaults_title=(f'{name} · Live now' if live else f'New video on {name}') if en else (f'{name} · En directo' if live else f'Nuevo vídeo en {name}')
    defaults_desc=(f"**{e['creator']}** is live!" if live else f"**{e['creator']}** posted a new video.") if en else (f"**{e['creator']}** acaba de iniciar directo." if live else f"**{e['creator']}** ha publicado un nuevo vídeo.")
    title=render_text(style.get('title') or defaults_title,e,p,256)
    description=render_text(style.get('description') or defaults_desc+'\n\n**{title}**'+('\n{description}' if e.get('description') and e['description']!=e['title'] else ''),e,p,4096)
    color=int(style['color'][1:],16) if style.get('color') else COLORS[p]
    embed=discord.Embed(title=title,description=description or defaults_desc,color=color,url=e['url'],timestamp=datetime.fromtimestamp(e['published'],timezone.utc) if e.get('published') else datetime.now(timezone.utc))
    embed.set_author(name=(str(e.get('creator') or name)[:100])+' · '+name)
    if e.get('published'):embed.add_field(name='Published' if en else 'Publicado',value=f"<t:{e['published']}:F> · <t:{e['published']}:R>",inline=False)
    if e.get('thumbnail'):embed.set_image(url=e['thumbnail'])
    embed.set_footer(text='Nexus Studios © · '+name)
    view=discord.ui.View(timeout=None)
    label=render_text(style.get('button') or (('Watch live' if live else 'Watch video') if en else ('Ver directo' if live else 'Ver vídeo')),e,p,80)
    view.add_item(discord.ui.Button(label=label or name,url=e['url']))
    return embed,view

class Social:
    def __init__(self,bot,get_cfg,all_cfg,filename,invalidate):
        self.bot=bot;self.get_cfg=get_cfg;self.all_cfg=all_cfg;self.filename=filename;self.invalidate=invalidate;self.sources=Sources();self.errors={};self.last={};self.cursor=0;self.vault=Vault();self.connections={};self.vault_errors={};self.public_due={};self.public_cursor=0;self.public_blocked={};self.public_strikes={};self.public_poll_lock=asyncio.Lock();self.normal_due={};self.normal_blocked={};self.normal_strikes={};self.platform_cursors={};self.requested=set();self.inflight=set();self.last_started={};self.failed_due={};self.scope_locks={}
    def rows(self,gid):return self.get_cfg(gid).setdefault(KEY,[])
    def save(self,guild):
        atomic_json(self.filename,{str(k):v for k,v in self.all_cfg().items()});self.invalidate(guild.id)
    async def load_connections(self,guild):
        try:
            self.connections[guild.id]=await self.vault.list(guild.id)
            self.vault_errors.pop(guild.id,None)
        except ProviderError as e:
            self.connections[guild.id]=[];self.vault_errors[guild.id]=str(e)
    def social_accounts(self,gid,p):
        legacy=list(sorted(accounts(p))) if legacy_allowed(gid) else []
        return legacy+[r['id'] for r in self.connections.get(gid,[]) if r['platform']==p and r['ready'] and r['renewable']]
    def platform_info(self,gid,p):
        if p not in PROVIDERS:return {'available':available(p),'accounts':[],'handle':bool(os.getenv('YOUTUBE_API_KEY')) if p=='youtube' else False,'public':p=='youtube','public_interval':PUBLIC_INTERVAL}
        acc=self.social_accounts(gid,p)
        return {'available':bool(acc),'oauth':oauth_configured(p),'accounts':acc,'handle':False,'public':True,'public_mode':'rss','public_interval':PUBLIC_INTERVAL}
    async def oauth_action(self,guild,member,payload):
        if not (member.id==guild.owner_id or getattr(getattr(member,'guild_permissions',None),'administrator',False)):raise PermissionError('Solo el propietario o administradores de este servidor pueden conectar cuentas.')
        if not isinstance(payload,dict):raise ValueError('Solicitud inválida.')
        op=payload.get('action')
        try:
            if op=='authorize':
                p=payload.get('platform')
                if not oauth_configured(p):raise ValueError('OAuth no configurado por Nexus Studios.')
                await self.vault.list(guild.id) # require storage before redirect
                return {'ok':True}
            if op=='connect':
                await self.vault.connect(guild.id,member.id,payload['platform'],payload['code'],LIMITS[rank_for(self.bot,guild)])
                await self.load_connections(guild);return {'ok':True}
            if op=='disconnect':
                revoked=await self.vault.disconnect(guild.id,member.id,guild.owner_id,payload.get('id'))
                rows=self.rows(guild.id)
                for i,row in enumerate(rows):
                    if row['account']==payload.get('id'):rows[i]=deepcopy(row)
                await self.load_connections(guild);return dict(self.snapshot(guild,member),revoked=revoked)
            raise ValueError('Acción OAuth inválida.')
        except ProviderError as e:raise ValueError(str(e)) from None
    def rss_scope(self, key):
        from urllib.parse import urlsplit
        host=urlsplit(key[1][4:]).hostname or key[0]
        return 'rss.app' if host=='www.rss.app' else host
    def public_pause_status(self, platform, account=None):
        scope=self.rss_scope((platform,account)) if account and account.startswith('rss:') else platform
        remaining = self.public_blocked.get(scope, 0) - time.monotonic()
        if remaining > 0:
            minutes = max(1, int((remaining + 59) // 60))
            return f'HTTP 429 · {NAMES[platform]}: consultas RSS en pausa · reintento en aprox. {minutes} min · revisa proveedor RSS'
        return None
    def source_key(self,gid,row):
        p,a=row['platform'],row['account']
        return (p,a,gid) if p in PROVIDERS and not a.startswith(('public:','rss:')) else (p,a)
    def due_for(self,key):
        rss=key[1].startswith('rss:')
        due=(self.public_due if rss else self.normal_due).get(key,0)
        if key in self.requested:
            earliest=max(self.last_started.get(key,float('-inf'))+REFRESH_MIN,self.failed_due.get(key,0))
            due=min(due,max(0,earliest))
        blocked=(self.public_blocked.get(self.rss_scope(key),0) if rss else self.normal_blocked.get(key[0],0))
        return max(due,blocked,self.failed_due.get(key,0))
    def request_check(self,gid,row):
        if not row['account'].startswith('public:'):
            self.requested.add(self.source_key(gid,row))
    def next_check(self,gid,row):
        p,a=row['platform'],row['account']
        if a.startswith('public:'):return None
        key=self.source_key(gid,row);due=self.due_for(key)
        return int(time.time()+max(0,due-time.monotonic())) if due else None
    def normal_pause_status(self,p):
        remaining=self.normal_blocked.get(p,0)-time.monotonic()
        return f'HTTP 429 · {NAMES[p]}: consultas en pausa · reintento en aprox. {max(1,int((remaining+59)//60))} min' if remaining>0 else None
    def snapshot(self,guild,member):
        rank=rank_for(self.bot,guild)
        rows=[]
        for r in self.rows(guild.id):
            rows.append({k:deepcopy(r[k]) for k in ('id','platform','account','channel','style','language','role_ids','mass_mention','format') if k in r}|{'status':('Modo anterior pausado: edita y pega el enlace RSS.' if r['account'].startswith('public:') else 'Cuenta desconectada o no autorizada / Account not connected' if r['platform'] in PROVIDERS and not r['account'].startswith(('public:','rss:')) and r['account'] not in self.social_accounts(guild.id,r['platform']) else (self.public_pause_status(r['platform'],r['account']) if r['account'].startswith(('public:','rss:')) else self.normal_pause_status(r['platform'])) or self.errors.get((guild.id,r['id'])) or ('Esperando consulta / Awaiting check' if not r.get('initialized') else 'Seguimiento activo / Tracking')),'next_check':self.next_check(guild.id,r),'last_check':self.last.get((guild.id,r['id'])),'last_detected':r.get('last_detected'),'last_sent':r.get('last_sent'),'manual_pending':bool(r.get('manual_pending')),'refresh_pending':self.source_key(guild.id,r) in self.requested,'checking':self.source_key(guild.id,r) in self.inflight,'last_success':r.get('last_success')})
        return {'rank':rank,'custom':rank>=CUSTOM_RANK,'limit':LIMITS[rank],'items':rows,'roles':[{'id':rid,'name':r.name,'mentionable':r.mentionable} for rid,r in reversed(list(mention_role_catalog(guild).items()))],'max_mention_roles':MAX_MENTION_ROLES,'channels':[{'id':str(c.id),'name':c.name,'can_embed':bool(c.permissions_for(guild.me).embed_links),'can_mention_all_roles':bool(getattr(c.permissions_for(guild.me),'mention_everyone',False)), 'can_configure_mass_mention':can_mass_mention(guild,c,member)} for c in guild.text_channels if allowed_channel(guild,c,member)],'platforms':{p:self.platform_info(guild.id,p) for p in PLATFORMS},'connections':[{k:v for k,v in r.items() if k!='owner'}|{'disconnect':str(member.id) in (str(guild.owner_id),str(r['owner']))} for r in self.connections.get(guild.id,[])], 'oauth_error':self.vault_errors.get(guild.id,'')}
    def manage(self,guild,member,payload):
        if not staff_allowed(member,guild):raise PermissionError('Solo administradores del servidor.')
        if not isinstance(payload,dict):raise ValueError('Solicitud inválida.')
        op=payload.get('action')
        if op in ('list','status'):return self.snapshot(guild,member)
        if op=='refresh':
            if set(payload)-{'action','id'}:raise ValueError('Solicitud inválida.')
            rows=[r for r in self.rows(guild.id) if not payload.get('id') or r['id']==payload['id']]
            if payload.get('id') and not rows:raise ValueError('Aviso no encontrado.')
            for row in rows:self.request_check(guild.id,row)
            return self.snapshot(guild,member)
        rows=self.rows(guild.id);original=deepcopy(rows)
        check_row=None
        if op=='delete':
            rid=payload.get('id');rows[:]=[r for r in rows if r['id']!=rid]
            self.errors.pop((guild.id,rid),None);self.last.pop((guild.id,rid),None)
        elif op=='send_latest':
            row=next((r for r in rows if r['id']==payload.get('id')),None)
            if not row:raise ValueError('Aviso no encontrado.')
            channel=guild.get_channel(int(row['channel']))
            if not allowed_channel(guild,channel,member,require_embed=row.get('format','embed')!='text'):raise PermissionError('Canal no disponible.')
            validate_mass_mention(guild,channel,member,row.get('mass_mention',''))
            if row['account'].startswith('public:'):raise ValueError('Actualiza el enlace RSS primero.')
            # Coalesce repeated clicks and prevent repeated manual pings.
            if not row.get('manual_pending') and time.time()-row.get('last_manual_sent',0)<60:raise ValueError('Espera un minuto antes de repetir el envío manual.')
            row['manual_pending']=True;check_row=row
        elif op=='save':
            if set(payload)-{'action','id','platform','account','channel','style','language','role_ids','mass_mention','format'}:raise ValueError('Solicitud inválida.')
            p=payload.get('platform');account=normalize(p,payload.get('account'))
            if p in PROVIDERS:
                if not account.startswith('rss:') and account not in self.social_accounts(guild.id,p):raise ValueError('Conecta una cuenta autorizada de este servidor.')
            elif not available(p):raise ValueError('Plataforma desactivada: faltan credenciales.')
            channel=payload.get('channel')
            if not isinstance(channel,str) or not re.fullmatch(r'[0-9]{15,22}',channel) or not allowed_channel(guild,guild.get_channel(int(channel)),member,require_embed=payload.get('format','embed')!='text'):raise ValueError('Canal inválido o el bot no tiene permisos.')
            style=validate_style(payload.get('style',{}));rank=rank_for(self.bot,guild)
            message_format=payload.get('format','embed')
            if message_format not in ('embed','text'):raise ValueError('Formato de aviso inválido.')
            if message_format=='text' and rank<CUSTOM_RANK:raise PermissionError('El formato de texto está disponible desde Nexus Sovereign. Vincula tu plan al servidor.')
            if any(style.values()) and rank<CUSTOM_RANK:raise PermissionError('Personalización disponible desde Nexus Sovereign. Vincula tu plan al servidor.')
            language=payload.get('language','es')
            if language not in ('es','en'):raise ValueError('Idioma inválido.')
            rid=payload.get('id');old=next((r for r in rows if r['id']==rid),None)
            if rid and old is None:raise ValueError('Regla no encontrada.')
            if any(r['platform']==p and r['account']==account and r is not old for r in rows):raise ValueError('Esta cuenta ya tiene un aviso configurado.')
            if sum(r['platform']==p and r is not old for r in rows)>=LIMITS[rank]:raise ValueError('Límite de cuentas para este plan alcanzado.')
            role_ids=validate_mention_roles(guild,payload['role_ids']) if 'role_ids' in payload else (old.get('role_ids',[])[:] if old else [])
            mass=validate_mass_mention(guild,guild.get_channel(int(channel)),member,payload.get('mass_mention',old.get('mass_mention','') if old else ''))
            same=old and old['platform']==p and old['account']==account
            new={'id':old['id'] if old else uuid.uuid4().hex,'platform':p,'account':account,'channel':channel,'style':style,'language':language,'format':message_format,'role_ids':role_ids,'mass_mention':mass,'initialized':bool(same and old.get('initialized')),'seen':old.get('seen',[])[:] if same else [],'created_at':old.get('created_at',0) if same else int(time.time())}
            if same:
                for field in ('last_detected','last_sent','manual_pending','last_manual_sent','last_success'):
                    if field in old:new[field]=deepcopy(old[field])
            if old:rows[rows.index(old)]=new
            else:rows.append(new)
            check_row=new
        else:raise ValueError('Acción inválida.')
        try:self.save(guild)
        except Exception:
            rows[:]=original;raise RuntimeError('No se pudo guardar') from None
        if check_row is not None:self.request_check(guild.id,check_row)
        return self.snapshot(guild,member)
    async def publish(self,guild,row,event):
        channel=guild.get_channel(int(row['channel']))
        if not allowed_channel(guild,channel,require_embed=row.get('format','embed')!='text'):raise ProviderError('Canal sin permisos de ver, enviar o insertar enlaces')
        style=row['style'] if rank_for(self.bot,guild)>=CUSTOM_RANK else DEFAULT_STYLE
        e,v=create_notice(row['platform'],event,style,row.get('language','es'))
        kind=row['platform']+'_live' if row['platform'] in LIVE else 'social_video'
        opts={}
        if os.getenv('NEXUS_ANIMATED_BANNERS','1')=='1' and channel.permissions_for(guild.me).attach_files:
            try:
                if event.get('thumbnail'):
                    # Keep the platform thumbnail in the embed and attach the animated Nexus GIF separately.
                    from pathlib import Path
                    from nexus_ui import ASSETS
                    gif=ASSETS/(kind+'.gif')
                    if gif.is_file():opts={'file':discord.File(gif,filename=gif.name)}
                else:opts=banner(e,kind)
            except (OSError,ValueError):
                log.warning('Social banner unavailable: %s',kind)
        try:
            try:
                from nexus_embed_studio import event_style
                event_style(e,self.bot,guild,'evento social')
            except Exception:log.warning('Social style unavailable: guild %s',guild.id,exc_info=True)
            roles=resolve_mention_roles(guild,channel,row)
            mass=resolve_mass_mention(guild,channel,row)
            mentions=discord.AllowedMentions(everyone=bool(mass),users=False,roles=roles or False,replied_user=False) if roles or mass else discord.AllowedMentions.none()
            content=' '.join(([mass] if mass else [])+[f'<@&{r.id}>' for r in roles]) or None
            if row.get('format')=='text':
                plain='\n\n'.join(x for x in (e.title or '',discord.utils.remove_markdown(e.description or ''),e.url or '') if x)[:1900]
                await channel.send(content=' '.join(([mass] if mass else [])+[f'<@&{r.id}>' for r in roles])+'\n'+plain if content else plain,view=v,allowed_mentions=mentions,**opts)
            else:
                await channel.send(content=content,embed=e,view=v,allowed_mentions=mentions,**opts)
        finally:
            if opts.get('file'):opts['file'].close()
    async def poll(self,mode=None):
        # Fair batches, share identical platform/account queries across servers.
        groups={}
        for guild in self.bot.guilds:
            if not self.get_cfg(guild.id).get(KEY):continue
            limit=LIMITS[rank_for(self.bot,guild)];counts={}
            for row in self.rows(guild.id):
                p=row['platform'];counts[p]=counts.get(p,0)+1;key=(guild.id,row['id'])
                if row['account'].startswith('public:'):
                    self.errors[key]='Modo anterior pausado: edita y pega el enlace RSS.';continue
                if counts[p]>limit:self.errors[key]='Pausado: límite del plan / Paused: plan limit';continue
                if p in PROVIDERS and not row['account'].startswith(('oauth-','public:','rss:')) and not legacy_allowed(guild.id):
                    self.errors[key]='Conecta la cuenta mediante OAuth / Connect account using OAuth';continue
                groups.setdefault((p,row['account'],guild.id) if p in PROVIDERS and not row['account'].startswith(('public:','rss:')) else (p,row['account']),[]).append((guild,row))
        now=time.monotonic();self.public_due={k:v for k,v in self.public_due.items() if k in groups}
        self.normal_due={k:v for k,v in self.normal_due.items() if k in groups}
        self.requested.intersection_update(groups)
        self.last_started={k:v for k,v in self.last_started.items() if k in groups}
        self.failed_due={k:v for k,v in self.failed_due.items() if k in groups}
        keys=[k for k in groups if k not in self.inflight and self.due_for(k)<=now and ((k[1].startswith('rss:') and mode in (None,'public')) or (not k[1].startswith('rss:') and (mode in (None,'normal') or mode==k[0])))]
        if not keys:return
        # RSS queries use a separate schedule. Keep their own fair batch, independent of API queries.
        normal=[k for k in keys if not k[1].startswith(('public:','rss:'))]
        public=[k for k in keys if k[1].startswith(('public:','rss:'))]
        batch=[]
        if normal:
            start=self.platform_cursors.get(mode,0)%len(normal);normal_batch=(normal[start:]+normal[:start])[:40];self.platform_cursors[mode]=(start+len(normal_batch))%len(normal);batch.extend(normal_batch)
        if public:
            start=self.public_cursor%len(public);public_batch=(public[start:]+public[:start])[:10];self.public_cursor=(start+len(public_batch))%len(public);batch.extend(public_batch)
        sem=asyncio.Semaphore(5)
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12),headers={'User-Agent':'NexusGuard-Social/1.0'}) as session:
            async def run_one(key):
                if key[1].startswith(('public:','rss:')):
                    # Check again inside the lock: another profile in this batch may
                    # have just received a 429. Never queue additional public requests
                    # to that platform until its shared cooldown expires.
                    platform=key[0];scope=self.rss_scope(key)
                    async with self.scope_locks.setdefault(scope,asyncio.Lock()):
                        if self.public_blocked.get(scope,0)>time.monotonic():
                            return
                        self.requested.discard(key);self.last_started[key]=time.monotonic()
                        try:
                            events=await self.sources.fetch(session,*key[:2])
                        except ProviderError as ex:
                            events=None;error=str(ex)
                            if 'HTTP 429' in error:
                                strikes=min(7,self.public_strikes.get(scope,0)+1)
                                self.public_strikes[scope]=strikes
                                delay=max(min(86400,PUBLIC_RATE_LIMIT_RETRY*2**(strikes-1)),getattr(ex,'retry_after',0))
                                self.public_blocked[scope]=time.monotonic()+delay
                                log.warning('Social public rate limit: %s; cooldown %s seconds',platform,delay)
                        except Exception:
                            events=None;error='Respuesta no compatible / Unexpected response';log.warning('Social provider failure: %s',platform)
                        if events is not None:
                            self.public_strikes.pop(scope,None)
                            self.public_blocked.pop(scope,None)
                        self.public_due[key]=max(time.monotonic()+(PUBLIC_INTERVAL if events is not None else PUBLIC_RETRY),self.public_blocked.get(scope,0))
                else:
                    async with sem:
                        platform=key[0]
                        if self.normal_blocked.get(platform,0)>time.monotonic():return
                        self.requested.discard(key);self.last_started[key]=time.monotonic()
                        try:
                            if len(key)==3 and key[1].startswith('oauth-'):
                                credential=await self.vault.credentials(session,key[2],key[0],key[1])
                                try:events=await self.sources.fetch(session,key[0],key[1],credential=credential)
                                except ProviderError as ex:
                                    if str(ex).startswith('Meta: autorización revocada'):
                                        await self.vault.invalidate(session,key[2],key[1],credential['access_token'])
                                    raise
                            else:events=await self.sources.fetch(session,*key[:2])
                        except ProviderError as ex:
                            events=None;error=str(ex)
                            if 'HTTP 429' in error:
                                strikes=min(7,self.normal_strikes.get(platform,0)+1)
                                self.normal_strikes[platform]=strikes
                                delay=max(min(86400,NORMAL_RETRY*2**(strikes-1)),getattr(ex,'retry_after',0))
                                self.normal_blocked[platform]=max(self.normal_blocked.get(platform,0),time.monotonic()+delay)
                        except Exception:events=None;error='Respuesta no compatible / Unexpected response';log.warning('Social provider failure: %s',key[0])
                        if events is not None and self.normal_blocked.get(platform,0)<=time.monotonic():
                            self.normal_strikes.pop(platform,None)
                            self.normal_blocked.pop(platform,None)
                        self.normal_due[key]=max(time.monotonic()+(NORMAL_INTERVALS[platform] if events is not None else NORMAL_RETRY),self.normal_blocked.get(platform,0))
                due_map=self.public_due if key[1].startswith('rss:') else self.normal_due
                if events is None:self.failed_due[key]=due_map[key]
                else:self.failed_due.pop(key,None)
                found_new=False;delivery_failed=False
                # All provider events with dates can be ordered independently of pinned/feed order.
                if events and all(e.get('published') is not None for e in events):events=sorted(events,key=lambda e:e['published'],reverse=True)
                for guild,row in groups[key]:
                    k=(guild.id,row['id']);self.last[k]=int(time.time())
                    if not any(r is row for r in self.rows(guild.id)):continue
                    if events is None:self.errors[k]=error;continue
                    try:
                        # Record the newest observed item separately from successful delivery.
                        latest=events[0] if events else None
                        detected={f:latest.get(f) for f in ('id','title','url','published','thumbnail')} if latest else None
                        old_detected=row.get('last_detected') or {}
                        row['last_success']=int(time.time())
                        if row.get('last_detected')!=detected:
                            row['last_detected']=detected;self.save(guild)
                        manual=bool(row.get('manual_pending'))
                        if not row.get('initialized'):
                            # A new upload after the rule was saved must not be swallowed by the initial baseline.
                            created=row.get('created_at',0)
                            pending=[x for x in reversed(events) if created and x.get('published') and x['published']>created]
                            pending_ids={x['id'] for x in pending}
                            remember(row,[x['id'] for x in events if x['id'] not in pending_ids]);self.save(guild)
                        else:pending=new_events(row,events)
                        if pending and any(x['id']!=old_detected.get('id') for x in pending):found_new=True
                        # A manual request sends the latest item once, even if it was in the baseline.
                        if manual and latest and not any(x['id']==latest['id'] for x in pending):pending.append(latest)
                        for event in pending:
                            if not any(r is row for r in self.rows(guild.id)):break
                            await self.publish(guild,row,event)
                            current=next((r for r in self.rows(guild.id) if r['id']==row['id'] and r['account']==row['account'] and r['platform']==row['platform']),None)
                            if current is None:break
                            remember(current,[event['id']]);current['last_sent']=int(time.time())
                            if manual and latest and event['id']==latest['id']:
                                current['manual_pending']=False;current['last_manual_sent']=int(time.time())
                            self.save(guild)
                        if manual and not latest:
                            row['manual_pending']=False;self.save(guild)
                            self.errors[k]='No hay publicación o directo disponible para enviar.'
                        else:self.errors.pop(k,None)
                    except ProviderError as ex:delivery_failed=True;self.errors[k]=str(ex)
                    except discord.HTTPException as ex:delivery_failed=True;self.errors[k]=f'Discord rechazó el aviso (HTTP {getattr(ex,"status","?")}, código {getattr(ex,"code","?")})'
                    except Exception:delivery_failed=True;self.errors[k]='No se pudo guardar o enviar / Save or delivery failed';log.warning('Social delivery failure: guild %s',guild.id)
                if events is not None and (found_new or delivery_failed):
                    due_map[key]=min(due_map[key],time.monotonic()+(FOLLOWUP_INTERVAL if found_new and not delivery_failed else DELIVERY_RETRY))
            async def run(key):
                # Different monitors and refresh requests must never fetch/deliver a source concurrently.
                if key in self.inflight:return
                self.inflight.add(key)
                try:await run_one(key)
                finally:self.inflight.discard(key)
            await asyncio.gather(*(run(k) for k in batch))

def install(bot,service):
    bot.social=service;group=bot.tree.get_command('bot')
    async def redirect(i,live):
        if not staff_allowed(i.user,i.guild):return await send_access_denied(i,'Solo administradores y propietarios del servidor.')
        en=str(i.locale).startswith('en');kind='live_dashboard' if live else 'social_dashboard';section='Live Center' if live else 'Social Center'
        e=discord.Embed(title='✦ '+section,description=('Set up creator notifications exclusively in the web dashboard.' if en else 'Configura tus cuentas, canales de avisos y diseños exclusivamente desde el dashboard web.'),color=0xD4AF37)
        e.set_author(name='NEXUSGUARD / '+section.upper());e.set_footer(text='Nexus Studios © · Control Center')
        v=discord.ui.View(timeout=None);v.add_item(discord.ui.Button(label='Open dashboard' if en else 'Abrir dashboard',url=f'{URL}/server/{i.guild.id}#social-center'))
        opts=banner(e,kind) if os.getenv('NEXUS_ANIMATED_BANNERS','1')=='1' and allowed_channel(i.guild,i.channel) else {}
        try:await i.response.send_message(embed=e,view=v,ephemeral=True,allowed_mentions=discord.AllowedMentions.none(),**opts)
        finally:
            if opts.get('file'):opts['file'].close()
    @group.command(name='social',description='Configura notificaciones de YouTube, Instagram y TikTok en la web')
    async def social(i:discord.Interaction):await redirect(i,False)
    @group.command(name='directos',description='Configura notificaciones de Twitch y Kick en la web')
    async def directos(i:discord.Interaction):await redirect(i,True)
    def make_monitor(platform):
        @tasks.loop(seconds=5)
        async def monitor():
            if bot.is_ready() and getattr(bot,'nexus_initialized',False):
                try:await service.poll(platform)
                except Exception:log.warning('Social monitor: %s cycle failed',platform,exc_info=False)
        return monitor
    monitors={p:make_monitor(p) for p in PLATFORMS}
    @tasks.loop(seconds=5)
    async def public_monitor():
        if bot.is_ready() and getattr(bot,'nexus_initialized',False):
            try:await service.poll('public')
            except Exception:log.warning('Social public monitor: cycle failed',exc_info=False)
    async def ready():
        for monitor in monitors.values():
            if not monitor.is_running():monitor.start()
        if not public_monitor.is_running():public_monitor.start()
    bot.add_listener(ready,'on_ready');bot.social_monitor=monitors['youtube'];bot.social_monitors=monitors;bot.social_public_monitor=public_monitor
    return service
