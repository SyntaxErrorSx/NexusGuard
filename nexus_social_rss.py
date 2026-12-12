"""RSS/Atom notifications for public YouTube/IG/TikTok feeds. No profile scraping."""
import os,re,ipaddress,socket,asyncio
from urllib.parse import urlsplit,urlunsplit,parse_qs
from xml.etree import ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime
from html.parser import HTMLParser
import aiohttp
from aiohttp.abc import AbstractResolver

RSS_INTERVAL=120
DEFAULT_HOSTS={'rss.app','www.rss.app','rsshub.app'}

def feed_url(value):
    if not isinstance(value,str) or len(value)>1000:raise ValueError('Enlace RSS inválido.')
    try:
        u=urlsplit(value.strip());host=(u.hostname or '').lower();port=u.port
    except ValueError:raise ValueError('Enlace RSS inválido.') from None
    if host in ('youtube.com','www.youtube.com') and u.scheme=='https' and not u.username and not u.password and port in (None,443) and not u.fragment and u.path=='/feeds/videos.xml':
        q=parse_qs(u.query,keep_blank_values=True)
        if set(q)=={'channel_id'} and len(q['channel_id'])==1 and re.fullmatch(r'UC[A-Za-z0-9_-]{22}',q['channel_id'][0]):
            return 'https://www.youtube.com/feeds/videos.xml?channel_id='+q['channel_id'][0]
        raise ValueError('YouTube RSS: usa channel_id=UC… válido.')
    hosts=DEFAULT_HOSTS|{x.strip().lower() for x in os.getenv('NEXUS_RSS_HOSTS','').split(',') if x.strip()}
    if u.scheme!='https' or host not in hosts or u.username or u.password or port not in (None,443) or u.fragment or not u.path or u.path=='/' or u.query:
        raise ValueError('Usa un feed HTTPS público de RSS.app o RSSHub autorizado, sin parámetros ni credenciales.')
    if host in ('rss.app','www.rss.app') and not re.fullmatch(r'/feeds/[A-Za-z0-9_-]+\.xml',u.path):raise ValueError('Copia el enlace XML del feed de RSS.app, no el enlace al perfil o al panel.')
    return urlunsplit(('https',host,u.path,'',''))

class PublicResolver(AbstractResolver):
    async def resolve(self,host,port=0,family=socket.AF_INET):
        records=await asyncio.get_running_loop().getaddrinfo(host,port,type=socket.SOCK_STREAM,family=family)
        result=[]
        for fam,_,proto,_,address in records:
            ip=ipaddress.ip_address(address[0]);ip=getattr(ip,'ipv4_mapped',None) or ip
            if not ip.is_global or ip.is_multicast:raise OSError('Destino RSS no público')
            result.append(dict(hostname=host,host=address[0],port=port,family=fam,proto=proto,flags=socket.AI_NUMERICHOST))
        return result
    async def close(self):pass

def canonical(p,value):
    try:
        u=urlsplit(value);host=(u.hostname or '').lower();port=u.port
    except (TypeError,ValueError):return None
    if u.scheme!='https' or u.username or u.password or port not in (None,443):return None
    if p=='youtube' and host in ('youtube.com','www.youtube.com','m.youtube.com','youtu.be'):
        vid=(parse_qs(u.query).get('v',[''])[0] if u.path=='/watch' and host!='youtu.be' else u.path.strip('/') if host=='youtu.be' else u.path.split('/')[-1] if re.fullmatch(r'/(shorts|live)/[A-Za-z0-9_-]{11}',u.path) else '')
        if re.fullmatch(r'[A-Za-z0-9_-]{11}',vid):return vid,'https://www.youtube.com/watch?v='+vid
    if p=='instagram' and host in ('instagram.com','www.instagram.com'):
        m=re.fullmatch(r'/(reel|reels|p|tv)/([\w-]{5,40})/?',u.path,re.ASCII)
        if m:return m[2],f'https://www.instagram.com/{"reel" if m[1]=="reels" else m[1]}/{m[2]}/'
    if p=='tiktok' and host in ('tiktok.com','www.tiktok.com'):
        m=re.fullmatch(r'/@([A-Za-z0-9_.]{1,40})/video/(\d{8,30})/?',u.path,re.ASCII)
        if m:return m[2],f'https://www.tiktok.com/@{m[1]}/video/{m[2]}'
    return None

class FeedHTML(HTMLParser):
    """Extract plain caption and preview image without requesting external pages."""
    def __init__(self):
        super().__init__(convert_charrefs=True);self.parts=[];self.images=[];self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'):self.skip+=1
        if self.skip:return
        if tag=='img':
            a=dict(attrs);self.images.extend(v for v in (a.get('data-src'),a.get('src')) if v)
        if tag in ('p','br','div','li'):self.parts.append(' ')
    def handle_endtag(self,tag):
        if tag in ('script','style') and self.skip:self.skip-=1
        if tag in ('p','div','li'):self.parts.append(' ')
    def handle_data(self,data):
        if not self.skip:self.parts.append(data)

def html_metadata(value):
    parser=FeedHTML()
    try:parser.feed((value or '')[:40000]);parser.close()
    except (ValueError,AssertionError):return '',[]
    return ' '.join(''.join(parser.parts).split()),parser.images

def item_preview(item,media,a,html_images):
    from nexus_social_sources import image_url
    candidates=[x.get('url') for x in item.findall('.//'+media+'thumbnail')]
    for x in item.findall('.//'+media+'content')+item.findall('enclosure')+item.findall(a+'link'):
        mime=(x.get('type') or '').lower();url=x.get('url') or x.get('href')
        if x.get('medium')=='image' or mime.startswith('image/') or (not mime and url and re.search(r'\.(?:jpe?g|png|webp|gif)(?:[?#]|$)',url,re.I)):
            candidates.append(url)
    candidates.extend(html_images)
    return next((safe for v in candidates if (safe:=image_url(v))), '')

def parse_feed(raw,p):
    from nexus_social_sources import event,ProviderError
    if len(raw)>1_000_000:raise ProviderError('Feed demasiado grande.')
    try:xml=raw.decode('utf-8-sig')
    except UnicodeDecodeError:raise ProviderError('El feed debe usar XML UTF-8.') from None
    if '<!DOCTYPE' in xml.upper() or '<!ENTITY' in xml.upper():raise ProviderError('XML RSS no permitido.')
    try:root=ET.fromstring(xml)
    except ET.ParseError:raise ProviderError('El enlace no devuelve un RSS/Atom XML válido.') from None
    a='{http://www.w3.org/2005/Atom}';dc='{http://purl.org/dc/elements/1.1/}';media='{http://search.yahoo.com/mrss/}'
    if root.tag=='rss':
        channel=root.find('channel')
        if channel is None:raise ProviderError('RSS sin canal.')
        items=channel.findall('item');creator=channel.findtext('title') or 'Creador'
    elif root.tag==a+'feed':items=root.findall(a+'entry');creator=root.findtext(a+'title') or 'Creador'
    else:raise ProviderError('El enlace no devuelve un feed RSS 2.0 o Atom.')
    out=[];seen=set()
    for item in items[:100]:
        link=item.findtext('link') or next((x.get('href','') for x in item.findall(a+'link') if x.get('rel','alternate')=='alternate'),'')
        v=canonical(p,link.strip())
        if not v:
            v=canonical(p,(item.findtext('guid') or item.findtext(a+'id') or '').strip())
        if not v and p=='youtube':
            vid=item.findtext('{http://www.youtube.com/xml/schemas/2015}videoId') or ''
            if re.fullmatch(r'[A-Za-z0-9_-]{11}',vid):v=canonical(p,'https://www.youtube.com/watch?v='+vid)
        if not v:continue
        ident,url=v
        if ident in seen:continue
        seen.add(ident)
        title,_=html_metadata(item.findtext('title') or item.findtext(a+'title') or 'Nueva publicación')
        author=item.findtext(dc+'creator') or item.findtext(a+'author/'+a+'name') or creator
        date=item.findtext('pubDate') or item.findtext(a+'published') or item.findtext(a+'updated') or item.findtext(dc+'date')
        if date:
            try:date=int(parsedate_to_datetime(date).timestamp())
            except (ValueError,TypeError,OverflowError):pass
        descriptions=[item.findtext('.//'+media+'description'),item.findtext('description'),item.findtext('{http://purl.org/rss/1.0/modules/content/}encoded'),item.findtext(a+'summary'),item.findtext(a+'content')]
        caption='';images=[]
        for value in descriptions:
            plain,pictures=html_metadata(value);images.extend(pictures)
            if plain and not caption:caption=plain
        thumb=item_preview(item,media,a,images)
        if p=='youtube' and not thumb:thumb='https://i.ytimg.com/vi/'+ident+'/hqdefault.jpg'
        if p=='tiktok' and not (item.findtext(dc+'creator') or item.findtext(a+'author/'+a+'name')):author=urlsplit(url).path.split('/')[1]
        out.append(event(p,ident,title,caption,url,author,thumb,date))
    if items and not out:raise ProviderError('El feed no contiene enlaces directos válidos de '+{'instagram':'Instagram','tiktok':'TikTok','youtube':'YouTube'}[p]+'.')
    if out and all(x['published'] is not None for x in out):out.sort(key=lambda x:x['published'],reverse=True)
    return out

async def fetch_rss(p,url):
    from nexus_social_sources import ProviderError,PublicRateLimit
    try:url=feed_url(url)
    except ValueError as e:raise ProviderError(str(e)) from None
    try:
        connector=aiohttp.TCPConnector(resolver=PublicResolver(),use_dns_cache=False)
        async with aiohttp.ClientSession(connector=connector,timeout=aiohttp.ClientTimeout(total=12),headers={'User-Agent':'NexusGuard-RSS/1.0','Accept':'application/rss+xml, application/atom+xml, application/xml, text/xml','Cache-Control':'no-cache','Pragma':'no-cache'}) as session:
            async with session.get(url,allow_redirects=False) as r:
                if r.status==429:raise PublicRateLimit('HTTP 429 · proveedor RSS',r.headers.get('Retry-After'))
                if r.status!=200:raise ProviderError(f'RSS HTTP {r.status} · revisa el enlace o la suscripción del proveedor')
                raw=bytearray()
                async for chunk in r.content.iter_chunked(16384):
                    raw.extend(chunk)
                    if len(raw)>1_000_000:raise ProviderError('Feed demasiado grande.')
                return parse_feed(bytes(raw),p)
    except (aiohttp.ClientError,asyncio.TimeoutError,OSError):raise ProviderError('No se pudo consultar el proveedor RSS.') from None
