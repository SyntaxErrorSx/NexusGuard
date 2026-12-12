"""Official social APIs. Credentials stay in environment, never in guild records."""
import os, re, json, time, asyncio
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET
import aiohttp

PLATFORMS=('youtube','instagram','tiktok','twitch','kick')
LIVE={'twitch','kick'}
NAMES={'youtube':'YouTube','instagram':'Instagram','tiktok':'TikTok','twitch':'Twitch','kick':'Kick'}
COLORS={'youtube':0xFF3030,'instagram':0xD64BA1,'tiktok':0x19C8C7,'twitch':0x9146FF,'kick':0x53FC18}
class ProviderError(Exception): pass

class PublicRateLimit(ProviderError):
    """Public profile rate limit, with a server-provided delay when available."""
    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = 0
        if retry_after is None:
            return
        from email.utils import parsedate_to_datetime
        try:
            value = str(retry_after).strip()
            delay = int(value) if value.isascii() and value.isdecimal() else parsedate_to_datetime(value).timestamp() - time.time()
            self.retry_after = max(0, int(delay) + 1)
        except (ValueError, TypeError, OverflowError, AttributeError, OSError):
            pass


def accounts(platform):
    try: raw=json.loads(os.getenv('NEXUS_'+platform.upper()+'_ACCOUNTS','{}'))
    except (ValueError,TypeError): return {}
    if not isinstance(raw,dict):return {}
    return {k.lower():v for k,v in raw.items() if isinstance(k,str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',k) and isinstance(v,dict) and isinstance(v.get('access_token'),str) and v['access_token'] and (platform!='instagram' or re.fullmatch(r'\d{1,30}',str(v.get('id',''))))}

def available(p):
    if p=='youtube':return True
    if p in ('instagram','tiktok'):return bool(accounts(p))
    return bool(os.getenv(p.upper()+'_CLIENT_ID') and os.getenv(p.upper()+'_CLIENT_SECRET'))

def normalize(p,value):
    if p not in PLATFORMS or not isinstance(value,str) or len(value)>1004:raise ValueError('Plataforma o cuenta inválida.')
    s=value.strip()
    if p in ('youtube','instagram','tiktok') and s.startswith('rss:'):
        from nexus_social_rss import feed_url
        url=feed_url(s[4:])
        if url.startswith('https://www.youtube.com/feeds/') and p!='youtube':raise ValueError('El feed oficial de YouTube requiere la plataforma YouTube.')
        return 'rss:'+url
    if p in ('instagram','tiktok') and s.startswith('public:'):
        raise ValueError('El modo scraping está desactivado. Pega un enlace RSS o conecta OAuth.')
    if s.startswith(('https://','http://')):
        u=urlsplit(s); host=(u.hostname or '').lower().removeprefix('www.'); path=u.path.strip('/').split('/')
        if host not in {'youtube':{'youtube.com'},'instagram':{'instagram.com'},'tiktok':{'tiktok.com'},'twitch':{'twitch.tv'},'kick':{'kick.com'}}[p] or u.username or u.password:raise ValueError('Usa la URL oficial de la plataforma.')
        if p=='youtube' and len(path)==2 and path[0]=='channel':s=path[1]
        elif len(path)==1:s=path[0]
        else:raise ValueError('Usa el enlace al canal, no a un vídeo.')
    if p=='youtube':
        if re.fullmatch(r'UC[A-Za-z0-9_-]{22}',s):return s
        if re.fullmatch(r'@[A-Za-z0-9_.-]{3,100}',s) and os.getenv('YOUTUBE_API_KEY'):return s.lower()
        raise ValueError('YouTube: ID UC de 24 caracteres o URL /channel/UC…; @handle requiere YOUTUBE_API_KEY.')
    s=s.lstrip('@').lower()
    if not re.fullmatch(r'[a-z0-9_.-]{1,80}',s):raise ValueError('Nombre de cuenta inválido.')
    return s

def safe_url(url,p):
    try:
        u=urlsplit(url); h=(u.hostname or '').lower()
        domains={'youtube':('youtube.com','youtu.be'),'tiktok':('tiktok.com',),'instagram':('instagram.com',),'twitch':('twitch.tv',),'kick':('kick.com',)}[p]
        return isinstance(url,str) and len(url)<=1500 and u.scheme=='https' and not u.username and not u.password and any(h==d or h.endswith('.'+d) for d in domains)
    except (TypeError,ValueError,AttributeError):return False

def image_url(value):
    # Discord fetches these CDN URLs; reject malformed URL and credentials.
    try:
        u=urlsplit(value);return value if u.scheme=='https' and u.hostname and not u.username and not u.password and len(value)<1500 else ''
    except (ValueError,TypeError,AttributeError):return ''

def event(p,id,title,description,url,creator,thumbnail='',published=None):
    if not id or not safe_url(url,p):raise ProviderError('Respuesta de plataforma inválida')
    from datetime import datetime
    try:
        stamp=int(published) if isinstance(published,(int,float)) else int(datetime.fromisoformat(published.replace('Z','+00:00')).timestamp()) if isinstance(published,str) else None
        if stamp is not None and not 0<stamp<4102444800:stamp=None
    except (ValueError,OverflowError,OSError):stamp=None
    return dict(published=stamp,id=str(id)[:180],title=str(title or 'Nuevo contenido')[:300],description=str(description or '')[:1800],url=url,creator=str(creator or '')[:100],thumbnail=image_url(thumbnail))

class Sources:
    def __init__(self):self.tokens={};self.handles={};self.token_lock=asyncio.Lock()
    async def request(self,session,method,url,*,xml=False,empty=False,**kw):
        try:
            async with session.request(method,url,allow_redirects=False,**kw) as r:
                if r.status!=200 and not (empty and r.status==204):
                    if r.status==429:raise PublicRateLimit('HTTP 429 · revisa autorización o límites',r.headers.get('Retry-After'))
                    # Meta reports revoked/invalid grants as OAuth error 190, often HTTP 400.
                    if url.startswith('https://graph.facebook.com/') and r.status in (400,401):
                        try:
                            err=json.loads(await r.content.read(16384))
                            if err.get('error',{}).get('code')==190:raise ProviderError('Meta: autorización revocada o vencida · reconecta la cuenta')
                        except (ValueError,TypeError,AttributeError):pass
                    raise ProviderError('HTTP '+str(r.status)+' · revisa autorización o límites')
                raw=bytearray()
                async for chunk in r.content.iter_chunked(16384):
                    raw.extend(chunk)
                    if len(raw)>1000000:raise ProviderError('Respuesta demasiado grande')
                return ET.fromstring(bytes(raw)) if xml else {} if empty and not raw else json.loads(raw)
        except ProviderError:raise
        except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,ET.ParseError):raise ProviderError('Conexión o respuesta no disponible') from None
    async def token(self,session,p):
        async with self.token_lock:
            t=self.tokens.get(p)
            if t and t[1]>time.monotonic():return t[0]
            url={'twitch':'https://id.twitch.tv/oauth2/token','kick':'https://id.kick.com/oauth/token'}[p]
            d=await self.request(session,'POST',url,data={'grant_type':'client_credentials','client_id':os.getenv(p.upper()+'_CLIENT_ID',''),'client_secret':os.getenv(p.upper()+'_CLIENT_SECRET','')})
            if not isinstance(d.get('access_token'),str):raise ProviderError('No se obtuvo autorización de aplicación')
            self.tokens[p]=(d['access_token'],time.monotonic()+max(1,int(d.get('expires_in',3600))-60));return d['access_token']
    async def fetch(self,session,p,account,credential=None):
        if p in ('youtube','instagram','tiktok') and account.startswith('rss:'):
            from nexus_social_rss import fetch_rss
            return await fetch_rss(p,account[4:])
        if p in ('instagram','tiktok') and account.startswith('public:'):
            raise ProviderError('Modo anterior desactivado: edita el aviso y pega el enlace RSS.')
        if not available(p) and credential is None:raise ProviderError('Integración desactivada: faltan credenciales')
        if p=='youtube':
            channel=account
            if account.startswith('@'):
                if account not in self.handles:
                    d=await self.request(session,'GET','https://www.googleapis.com/youtube/v3/channels',params={'part':'id','forHandle':account,'key':os.getenv('YOUTUBE_API_KEY','')})
                    items=d.get('items',[])
                    if not items:raise ProviderError('Canal de YouTube no encontrado')
                    self.handles[account]=items[0]['id']
                channel=self.handles[account]
            ns={'a':'http://www.w3.org/2005/Atom','yt':'http://www.youtube.com/xml/schemas/2015','m':'http://search.yahoo.com/mrss/'}
            root=await self.request(session,'GET','https://www.youtube.com/feeds/videos.xml',params={'channel_id':channel},xml=True,headers={'Cache-Control':'no-cache','Pragma':'no-cache'})
            if root.tag!='{http://www.w3.org/2005/Atom}feed':raise ProviderError('Feed inválido')
            rows=[]
            for x in root.findall('a:entry',ns):
                vid=x.findtext('yt:videoId',namespaces=ns);thumb=x.find('m:group/m:thumbnail',ns)
                if not vid or not re.fullmatch(r'[\w-]{11}',vid):continue
                rows.append(event(p,vid,x.findtext('a:title',namespaces=ns),x.findtext('m:group/m:description',namespaces=ns),'https://www.youtube.com/watch?v='+vid,x.findtext('a:author/a:name',namespaces=ns) or account,(thumb.get('url') if thumb is not None else None) or 'https://i.ytimg.com/vi/'+vid+'/hqdefault.jpg',x.findtext('a:published',namespaces=ns)))
            return rows
        if p in LIVE:
            token=await self.token(session,p);headers={'Authorization':'Bearer '+token}
            if p=='twitch':headers['Client-Id']=os.getenv('TWITCH_CLIENT_ID','');url='https://api.twitch.tv/helix/streams';params={'user_login':account}
            else:url='https://api.kick.com/public/v1/channels';params={'slug':account}
            try:d=await self.request(session,'GET',url,params=params,headers=headers)
            except ProviderError as e:
                if str(e).startswith('HTTP 401'):self.tokens.pop(p,None)
                raise
            if not isinstance(d.get('data'),list):raise ProviderError('Respuesta de directos inválida')
            if p=='twitch':
                return [event(p,x['id'],x.get('title'),x.get('game_name'),'https://www.twitch.tv/'+account,x.get('user_name',account),str(x.get('thumbnail_url','')).replace('{width}','640').replace('{height}','360')) for x in d['data'] if x.get('id') and x.get('type')=='live']
            if not d['data']:raise ProviderError('Canal Kick no encontrado')
            x=d['data'][0];s=x.get('stream')
            if not isinstance(s,dict) or type(s.get('is_live')) is not bool:raise ProviderError('Estado Kick no disponible')
            if not s['is_live']:return []
            start=s.get('start_time')
            if not start or str(start).startswith('0001-'):raise ProviderError('Kick no confirmó el inicio del directo')
            return [event(p,str(x.get('broadcaster_user_id',account))+':'+str(start),x.get('stream_title') or s.get('title'),(x.get('category') or {}).get('name',''),'https://kick.com/'+account,account,s.get('thumbnail',''))]
        a=credential if credential is not None else accounts(p).get(account)
        if not a:raise ProviderError('Cuenta no autorizada por Nexus Studios')
        headers={'Authorization':'Bearer '+a['access_token']}
        if p=='instagram':
            unified=a.get('mode')=='unified'
            version=os.getenv('INSTAGRAM_GRAPH_VERSION','v27.0' if unified else 'v25.0')
            host='graph.facebook.com' if unified else 'graph.instagram.com'
            if not re.fullmatch(r'v\d+\.\d+',version):raise ProviderError('Versión Graph inválida')
            d=await self.request(session,'GET',f"https://{host}/{version}/{a['id']}/media",headers=headers,params={'fields':'id,caption,media_type,permalink,thumbnail_url,timestamp,username','limit':'25'})
            if not isinstance(d.get('data'),list):raise ProviderError('Respuesta Instagram inválida')
            return [event(p,x['id'],'Nuevo vídeo en Instagram',x.get('caption'),x.get('permalink'),x.get('username',account),x.get('thumbnail_url',''),x.get('timestamp')) for x in d['data'] if x.get('media_type')=='VIDEO' and x.get('permalink')]
        d=await self.request(session,'POST','https://open.tiktokapis.com/v2/video/list/',headers=headers,params={'fields':'id,title,video_description,share_url,cover_image_url,create_time'},json={'max_count':20})
        if d.get('error',{}).get('code')!='ok' or not isinstance(d.get('data',{}).get('videos'),list):raise ProviderError('TikTok: revisa token y permiso video.list')
        return [event(p,x['id'],x.get('title'),x.get('video_description'),x.get('share_url'),a.get('label',account),x.get('cover_image_url',''),x.get('create_time')) for x in d['data']['videos'] if x.get('share_url')]
