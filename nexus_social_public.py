"""Best-effort public profile metadata. No login, API key, cookies or bypass."""
import re, json, html, asyncio
from html.parser import HTMLParser
from nexus_social_sources import event, ProviderError, PublicRateLimit

class ProfileLinks(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self, tag, attrs):
        if tag=='a':self.links.append(dict(attrs).get('href',''))

def parse_public(platform,handle,body):
    # Only accept post links actually present on the requested profile page.
    # Do not interpret recommendations or arbitrary external links as uploads.
    parser=ProfileLinks();parser.feed(body);links=parser.links
    if platform=='tiktok':
        pat=re.compile(r'^(?:https://www\.tiktok\.com)?/@'+re.escape(handle)+r'/video/(\d{10,25})(?:[/?#].*)?$',re.I)
        links+=re.findall(r'https://www\.tiktok\.com/@[\w.]+/video/\d{10,25}',body)
        # Public embedded hydration data, if present; verify the creator for each item.
        for raw in re.findall(r'<script[^>]+id=["\'](?:__UNIVERSAL_DATA_FOR_REHYDRATION__|SIGI_STATE)["\'][^>]*>(.*?)</script>',body,re.S):
            try: stack=[json.loads(raw)]
            except ValueError:continue
            examined=0
            while stack and examined<20000:
                item=stack.pop();examined+=1
                if isinstance(item,dict):
                    author=item.get('author');owner=author.get('uniqueId') if isinstance(author,dict) else author
                    ident=str(item.get('id',''))
                    if isinstance(owner,str) and owner.casefold()==handle.casefold() and re.fullmatch(r'\d{10,25}',ident) and isinstance(item.get('video'),dict):links.append('/@'+handle+'/video/'+ident)
                    stack.extend(reversed([v for v in item.values() if isinstance(v,(dict,list))]))
                elif isinstance(item,list):stack.extend(reversed(item[:1000]))
    else:
        # Require profile ownership metadata and restrict to the profile's explicit post anchors.
        if not re.search(r'(?i)(?:"username"\s*:\s*"'+re.escape(handle)+r'"|<meta[^>]+content="[^"<>]*\(@'+re.escape(handle)+r'\))',body):
            raise ProviderError('Instagram no confirmó el perfil público · usa OAuth')
        pat=re.compile(r'^(?:https://www\.instagram\.com)?/reel/([A-Za-z0-9_-]{5,32})(?:[/?#].*)?$')
    found={}
    for link in links:
        m=pat.fullmatch(html.unescape(link))
        if not m:continue
        ident=m.group(1)
        url='https://www.tiktok.com/@'+handle+'/video/'+ident if platform=='tiktok' else 'https://www.instagram.com/reel/'+ident+'/'
        found.setdefault(ident,event(platform,ident,'Nuevo vídeo público','',url,handle))
        if len(found)>=25:break
    if not found:raise ProviderError('Sin vídeos públicos verificables · perfil vacío, acceso restringido o formato cambiado; usa OAuth')
    return list(found.values())

async def fetch_public_http(session,platform,handle):
    if not re.fullmatch(r'[a-z0-9_.]{1,30}',handle) or handle in ('.','..'):raise ProviderError('Perfil inválido')
    url=('https://www.tiktok.com/@' if platform=='tiktok' else 'https://www.instagram.com/')+handle+'/'
    try:
        async with session.get(url,allow_redirects=False,headers={'User-Agent':'NexusGuard-Social/1.0','Accept':'text/html'},timeout=12) as r:
            if r.status==429:raise PublicRateLimit('Perfil público: HTTP 429 · límite de consultas públicas',r.headers.get('Retry-After'))
            if r.status!=200:raise ProviderError(f'Perfil público: HTTP {r.status} · usa OAuth si está bloqueado')
            data=bytearray()
            async for chunk in r.content.iter_chunked(65536):
                data.extend(chunk)
                if len(data)>4_000_000:raise ProviderError('Perfil público: respuesta demasiado grande')
        return parse_public(platform,handle,data.decode('utf-8',errors='replace'))
    except ProviderError:raise
    except (OSError,asyncio.TimeoutError,ValueError):raise ProviderError('Perfil público no disponible · reintento posterior') from None


async def fetch_public(session, platform, handle):
    # Existing public: rules migrate automatically; OAuth is untouched.
    from nexus_social_browser import fetch_browser
    import os
    if os.getenv('NEXUS_SOCIAL_PUBLIC_MODE', 'browser').strip().lower() == 'http':
        return await fetch_public_http(session, platform, handle)
    return await fetch_browser(platform, handle)
